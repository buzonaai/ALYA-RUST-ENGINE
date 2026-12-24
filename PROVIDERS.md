# Provider system (alya_providers)

## What it does
- Talks to Groq, OpenAI, and any OpenAI-compatible server (for example Ollama at http://127.0.0.1:11434/v1,
  LM Studio, OpenRouter, vLLM) through one adapter.
- Keys are stored in Windows Credential Manager (ctypes, no extra package). providers.json never holds a key.
  The settings loader refuses any file that contains a key field.
- Manual mode: each task uses the provider you route it to; fallback only to providers you list.
- Automatic mode: only providers marked allow_auto; free providers first; paid providers never chosen automatically
  unless allow_auto AND allow_paid are both set.
- Paid providers need: allow_paid = true, prices per 1,000 tokens, and a monthly limit. Without all three,
  they are not called. A request whose worst-case cost would pass the limit is not sent.
- Usage is recorded from the provider's own token counts. If a streamed answer ends without usage counts,
  that call is "unmeasured", and paid use is blocked until you acknowledge it.
- Failures: authentication errors stop that provider until you save a new key; rate limits pause the provider
  for the Retry-After time (default 60 seconds); other retryable errors pause it for 30 seconds.
- Streaming: if a provider fails before sending anything, the next allowed provider is tried. If it fails after
  sending text, the error is raised and no second provider is started (so you never get two answers).
- Tool calls: only released when their arguments are complete JSON. Broken arguments raise an error and run nothing.

## Commands (run on your PC from the project folder)
    python -m alya_providers status            list providers, key state (set / NOT SET), spend this month
    python -m alya_providers key set groq      paste the key (hidden) -> Windows Credential Manager
    python -m alya_providers key clear groq    remove it
    python -m alya_providers migrate           copy GROQ_API_KEY / OPENAI_API_KEY from the environment, once
    python -m alya_providers test groq         one real request (a few tokens). Paid providers need allowance
    python -m alya_providers models groq       list the models the provider offers

## providers.json (in %APPDATA%\Alya; optional, defaults are used when missing)
    {
      "schema": 1,
      "mode": "manual",
      "default_chat": "groq",
      "task_routes": {},
      "fallback_order": ["qwen-local"],
      "providers": [
        {"name": "groq", "kind": "groq", "base_url": "https://api.groq.com/openai/v1",
         "model": "openai/gpt-oss-20b", "credential": "groq", "enabled": true},
        {"name": "openai", "kind": "openai", "base_url": "https://api.openai.com/v1",
         "model": "gpt-4o-mini", "credential": "openai", "enabled": false, "paid": true,
         "allow_paid": false, "price_in_per_1k": 0.15, "price_out_per_1k": 0.60,
         "monthly_limit_usd": 2.00, "max_tokens_param": "max_completion_tokens", "stream_usage": true},
        {"name": "qwen-local", "kind": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1",
         "model": "qwen2.5:1.5b", "credential": "", "requires_key": false, "enabled": false, "timeout_s": 60}
      ]
    }

Prices and model names are examples. Set your own after checking the provider's price list, and check the
model name with `python -m alya_providers models NAME`.

## Verification status (honest)
- OpenAI request fields (max_completion_tokens, stream_options.include_usage, final usage chunk): checked against
  OpenAI's current API reference on 19 December 2026.
- Groq base URL and model names: checked against Groq's model documentation on 17 December 2026.
- NOT live-tested in this build (no network in the build sandbox). Run `test groq` on your PC before relying on it.
- The OpenAI model name "gpt-4o-mini" and the Ollama /v1 endpoint are NOT verified in this build.
- Windows Credential Manager code is NOT yet run on Windows. The tests that do so are skipped here.
- Alya's own chat, speech and vision paths still call Groq directly. They are NOT yet connected to this package.
