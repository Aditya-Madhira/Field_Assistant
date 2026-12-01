"""Which LLM the agent uses, read from .env. Kept free of heavy imports so the UIs can show it instantly."""
import os

# provider -> (env var with the model name, default model)
MODEL_ENV = {"anthropic": ("ANTHROPIC_MODEL", "claude-opus-5-5"),
             "foundry": ("ANTHROPIC_FOUNDRY_MODEL", "claude-opus-5-5"),
             "ollama": ("OLLAMA_MODEL", "gemma4:31b")}


def provider_name():
    return os.environ.get("LLM_PROVIDER", "anthropic").strip().lower()


def model_name(provider=None):
    env, default = MODEL_ENV.get(provider or provider_name(), ("", ""))
    return os.environ.get(env) or default


def llm_label():
    return f"{provider_name()} · {model_name()}"
