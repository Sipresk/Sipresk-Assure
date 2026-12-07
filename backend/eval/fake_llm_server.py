"""A stand-in OpenAI-compatible server for a dry run of the remote LLM path (no GPU needed).

It answers with the platform's offline rules, so results equal the mock run. Use it to check the
HTTP path, privacy guard, retries and voting before pointing the platform at a real model:

  python -m eval.fake_llm_server --port 8009 &
  AIGOV_LLM_MODE=remote AIGOV_LLM_PRESET=custom AIGOV_LLM_BASE_URL=http://localhost:8009/v1 AIGOV_LLM_MODEL=fake python -m eval.run_eval
"""
from __future__ import annotations

import argparse
import json

import uvicorn
from fastapi import FastAPI

from app.config import Settings
from app.llm import LLMGateway
from app.privacy import PrivacyGuard

app = FastAPI()
_rules = LLMGateway(PrivacyGuard("x" * 32, "fake"), Settings(llm_mode="mock"))


@app.get("/v1/models")
def models():
    return {"data": [{"id": "fake"}]}


@app.post("/v1/chat/completions")
def chat(body: dict):
    system, user = body["messages"][0]["content"], body["messages"][1]["content"]
    task = "judge_evidence" if "evidence shows" in system else "extract_requirement"
    return {"choices": [{"message": {"content": json.dumps(_rules._mock(task, user))}}]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8009)
    uvicorn.run(app, host="127.0.0.1", port=ap.parse_args().port, log_level="warning")
