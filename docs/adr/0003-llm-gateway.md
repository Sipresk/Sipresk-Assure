# 0003 One LLM gateway, OpenAI-compatible, with an offline mock

**Decision.** All model calls go through `app/llm/gateway.py`, which speaks the OpenAI chat API.

**Why.** Works with vLLM and most self-hosted servers, so an open-weight model can run on GPUs in
Canada. One place to enforce the privacy guard, record model and prompt versions, and compute
confidence from agreement across several runs. The mock lets tests and demos run without GPUs.
