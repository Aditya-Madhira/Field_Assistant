"""A pausable, streamable agent run, shared by the Streamlit app and the mobile API.

The agent runs in a background thread. When it calls ask_technician the thread
blocks until the technician answers, then carries on from the same point (the
agent is not restarted, so it keeps its context).

Every step is also recorded as a live event (LLM text deltas, tool calls and results,
questions, the end of the run) in an append-only list. UIs follow it with
events_after(seq, timeout): the Streamlit app renders it live, the mobile API streams it
to the phone as Server-Sent Events.
"""
import queue
import threading
import time
import uuid

import telemetry
from agent import FieldServiceAgent

ANSWER_TIMEOUT_S = 900


class AgentRun:
    def __init__(self, retriever, text=None, transcript=None, photos=None, run_id=None, source="app"):
        self.run_id, self.source = run_id or uuid.uuid4().hex[:12], source
        self._inputs = (text, transcript, photos)
        self.answers = queue.Queue()
        self.wake = threading.Event()        # set when a question is waiting or the run finished
        self.question, self.trace, self.error = None, None, None
        self.steps, self.qa = [], []
        self.events = []                     # [{"seq", "t", "type", ...}], append-only
        self._cond = threading.Condition()
        self.started = time.time()
        self.finished = False
        agent = FieldServiceAgent(retriever, ask_fn=self._ask, verbose=True, on_event=self._event)
        agent.log = lambda *a: self.steps.append(" ".join(map(str, a)).strip().removeprefix("-> "))
        self.thread = threading.Thread(target=self._run, args=(agent, text, transcript, photos), daemon=True)
        self.thread.start()

    # ------------------------------------------------------------------ live events
    def _event(self, type_, **data):
        with self._cond:
            self.events.append({"seq": len(self.events), "t": round(time.time() - self.started, 3), "type": type_, **data})
            self._cond.notify_all()

    def events_after(self, seq, timeout=None):
        """Events with seq >= seq. Blocks up to timeout seconds until there is at least one (or the run ended)."""
        with self._cond:
            if len(self.events) <= seq and timeout:
                self._cond.wait_for(lambda: len(self.events) > seq, timeout)
            return self.events[seq:]

    # ------------------------------------------------------------------ run
    def _ask(self, q):
        self.question = q
        self._event("question", question=q)
        self.wake.set()
        try:
            a = self.answers.get(timeout=ANSWER_TIMEOUT_S)
        except queue.Empty:
            a = "No answer from the technician; proceed with what you have and set confidence low."
        self.qa.append({"question": q, "answer": a})
        self._event("answer", answer=a)
        return a

    def _run(self, agent, text, transcript, photos):
        import torch
        torch.set_grad_enabled(False)  # grad mode is per thread; the models only run inference
        try:
            self.trace = agent.run(text=text, transcript=transcript, photos=photos)
        except Exception as e:  # LLM/provider errors
            self.error = str(e)
        self.question = None
        t, v, p = self._inputs
        telemetry.record_run(run_id=self.run_id, source=self.source, text=t, transcript=v, photos=p,
                             events=self.events, trace=self.trace, error=self.error)
        self.finished = True  # before the "end" event, so a client reacting to it already sees done
        self._event("end", status="error" if self.error and not self.trace else "done", error=self.error)
        self.wake.set()

    @property
    def done(self):
        return self.finished or not self.thread.is_alive()

    @property
    def status(self):
        if self.done:
            return "error" if self.error and not self.trace else "done"
        return "question" if self.question else "working"

    def answer(self, a):
        if not self.question:
            raise ValueError("the agent is not waiting for an answer")
        self.question = None
        self.wake.clear()
        self.answers.put(a)
