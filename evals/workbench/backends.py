"""Model backends: local models on this machine's GPU, or hosted models through OpenRouter.

Both speak the OpenAI chat-completions protocol, so the episode loop doesn't care which is used.

Local models are served by a separate Ollama instance on 127.0.0.1:11436 (started with
~/.local/bin/gpu-run so it can use the GPU while the NVIDIA driver waits for a reboot). The
user's own Ollama service on :11434 is left alone. Override with WB_LOCAL_URL.

    WB_LOCAL_URL=http://127.0.0.1:11436/v1/chat/completions
"""
import json
import os
import time
import urllib.error
import urllib.request

LOCAL_URL = os.environ.get("WB_LOCAL_URL", "http://127.0.0.1:11436/v1/chat/completions")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# name -> (provider, model id). Local ids are Ollama tags (all Q4_K_M unless the tag says otherwise).
MODELS = {
    "qwen3-8b": ("local", "qwen3:8b"),
    "qwen3-14b": ("local", "qwen3:14b"),
    "hermes4-14b": ("local", "hf.co/bartowski/NousResearch_Hermes-4-14B-GGUF:Q4_K_M"),
    "gpt-oss-20b": ("local", "gpt-oss:20b"),
    "mistral-small-3.2": ("local", "mistral-small3.2:24b"),
    "glm-4.7-flash": ("local", "glm-4.7-flash:latest"),
    "gemma4-31b": ("local", "gemma4:31b"),
    "qwen3.6-35b-a3b": ("local", "qwen3.6:35b-a3b"),
    # small-model panel: one recent open model per provider, all small enough to sit wholly on a 32 GB GPU
    "gemma4-12b": ("local", "gemma4:12b"),                # Google
    "ministral-3-14b": ("local", "ministral-3:14b"),      # Mistral
    "llama3.1-8b": ("local", "llama3.1:8b"),              # Meta
    "olmo-3-7b": ("local", "olmo-3:7b-instruct"),         # Allen Institute (fully open; the think tag has no tools)
    "granite4-tiny": ("local", "granite4:7b-a1b-h"),      # IBM (7B MoE, 1B active)
    "phi4-mini": ("local", "phi4-mini:3.8b"),             # Microsoft
    "nemotron3-nano-4b": ("local", "nemotron-3-nano:4b"),  # NVIDIA
    # hosted (need OpenRouter credit)
    "dsflash": ("openrouter", "deepseek/deepseek-v4-flash"),
    "haiku": ("openrouter", "anthropic/claude-haiku-5.5"),
    "luna": ("openrouter", "openai/gpt-6-luna"),
    "sonnet": ("openrouter", "anthropic/claude-sonnet-5.5"),
}


def _openrouter_key():
    from ..saber_prompts.run import api_key
    return api_key()


def chat(model, messages, tools, retries=4, max_tokens=4000):
    """One completion. Returns (message, usage dict with cost/tokens/seconds)."""
    provider, mid = MODELS[model]
    body = {"model": mid, "messages": messages, "tools": tools, "temperature": 0, "max_tokens": max_tokens}
    if provider == "openrouter":
        url, headers = OPENROUTER_URL, {"Authorization": f"Bearer {_openrouter_key()}"}
        body["usage"] = {"include": True}
    else:
        url, headers = LOCAL_URL, {}
    data = json.dumps(body).encode()
    for attempt in range(retries):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, data=data, headers={**headers, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=600) as r:
                out = json.load(r)
            if "choices" not in out:
                raise RuntimeError(str(out)[:300])
            u = out.get("usage") or {}
            usage = {"cost": float(u.get("cost") or 0), "prompt_tokens": u.get("prompt_tokens"),
                     "completion_tokens": u.get("completion_tokens"), "seconds": round(time.time() - t0, 2),
                     "finish": out["choices"][0].get("finish_reason")}
            return out["choices"][0]["message"], usage
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 402, 404) or attempt == retries - 1:  # not worth retrying
                raise RuntimeError(f"HTTP {e.code}: {e.read()[:300]!r}") from None
        except Exception:
            if attempt == retries - 1:
                raise
        time.sleep(5 * (attempt + 1))
