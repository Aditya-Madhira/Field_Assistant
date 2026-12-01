# Mobile version

"Mobile-friendly" here means a **phone-first web app** (installable as a PWA), not a native
iOS/Android app. It runs in the phone's browser, uses the phone camera and microphone, and talks
to a small Python API that wraps the same agent as the Streamlit demo.

```
mobile/
  api.py          REST API (FastAPI) around the agent: runs, questions, approve/reject, transcribe
  serve.py        starts the server; makes a self-signed HTTPS certificate for phone testing
  static/         the phone app: index.html, app.js, styles.css, sw.js (offline shell), manifest
  certs/          generated certificate (gitignored)
```

## Run it

From the project root, with the venv:

```powershell
.venv\Scripts\python mobile\serve.py
```

It prints a **Phone URL** like `https://192.168.x.x:8443`.

1. Connect the phone to the **same Wi-Fi** as the PC.
2. Open the Phone URL in Chrome (Android) or Safari (iPhone).
3. You'll see a certificate warning because the certificate is self-signed. Tap **Advanced → Proceed**
   (Safari: **Show Details → visit this website**). You only do this once.
4. If the page doesn't load, Windows Firewall is probably blocking port 8443. Allow Python on
   **private networks** when Windows asks, or allow the port once from an admin PowerShell:
   `netsh advfirewall firewall add rule name="FieldAssist 8443" dir=in action=allow protocol=TCP localport=8443`

For desktop testing without HTTPS, run `.venv\Scripts\python mobile\serve.py --http`, then open `http://localhost:8000`.

## Why HTTPS

Browsers only allow live microphone access (`getUserMedia`) on secure pages. The photo button uses
`<input type="file" accept="image/*" capture="environment">`, which opens the phone's own camera app
and works on HTTP as well. Voice falls back to the phone's recorder app when the page isn't secure.

## What to test on the phone

| Check | How |
|---|---|
| Camera | Tap **Take photo**. The rear camera opens. The photo appears and is shrunk to ≤1600 px before upload. |
| Voice | Tap **Record voice**, speak, then tap **Stop**. The Whisper transcript appears and you can edit it. |
| Clarifying question | Send a forklift photo + "it's leaking". The agent pauses with a question; answer by typing or 🎙️. |
| Cited draft | Tap a citation chip. The manual section or voice note opens in a bottom sheet. |
| Approval | **Approve & submit** asks you to confirm, then shows the new WO id. Nothing is submitted before that. |
| Offline | Turn on airplane mode and send. The report is saved on the phone and sent once you're back online. |

## Live updates (streaming)

The phone follows each run over `GET /api/runs/{id}/stream`, a Server-Sent Events stream of the agent's live events
(LLM output, tool calls with timings, the work-order draft as it is written, questions). It reconnects from the last
event id if the connection drops, and falls back to polling `GET /api/runs/{id}` if streaming is not possible.
`GET /api/metrics` returns the observability summary; `GET /api/health` includes the MCP service-platform status.

## Notes (demo limits)

- Sign-in is a technician picker, not a password. The API still checks that each run belongs to the
  technician who started it, and approval is recorded under that technician. A real deployment
  would use SSO tokens.
- Runs are kept in server memory for an hour.
- "Submit" calls `create_work_order` on the MCP service-platform server, whose mock backend writes to
  `data/submitted_work_orders.json` (a stand-in for the real CMMS).
