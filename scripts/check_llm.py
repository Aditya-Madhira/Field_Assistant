"""Check that your LLM settings in .env work, before running the app.

    python scripts/check_llm.py
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
from llm_config import llm_label, model_name, provider_name  # noqa: E402

p = provider_name()
print(f"LLM: {llm_label()}")
if p == "ollama":
    from ollama import Client
    key = os.environ.get("OLLAMA_API_KEY")
    c = Client(host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
               headers={"Authorization": f"Bearer {key}"} if key else None)
    print("OK:", c.chat(model=model_name(), messages=[{"role": "user", "content": "Reply with exactly: OK"}]).message.content)
    sys.exit(0)

import anthropic  # noqa: E402

try:
    if p == "foundry":
        client = anthropic.AnthropicFoundry(api_key=os.environ["ANTHROPIC_FOUNDRY_API_KEY"],
                                            resource=os.environ["ANTHROPIC_FOUNDRY_RESOURCE"])
    else:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    r = client.messages.create(model=model_name(), max_tokens=64, output_config={"effort": "low"},
                               messages=[{"role": "user", "content": "Reply with exactly: OK"}])
    text = "".join(b.text for b in r.content if b.type == "text")
    print(f"OK model={r.model} reply={text!r} tokens in/out={r.usage.input_tokens}/{r.usage.output_tokens}")
except KeyError as e:
    sys.exit(f"Missing setting {e} in .env (copy .env.example to .env)")
except anthropic.AuthenticationError as e:
    sys.exit(f"AUTH FAILED (401): the API key is wrong: {e.message}")
except anthropic.NotFoundError as e:
    sys.exit(f"NOT FOUND (404): model or resource name is wrong: {e.message}")
except anthropic.APIStatusError as e:
    sys.exit(f"API error {e.status_code}: {e.message}")
except anthropic.APIConnectionError as e:
    sys.exit(f"Connection error: {e}")
