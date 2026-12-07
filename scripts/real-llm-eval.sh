#!/usr/bin/env bash
# Run the TRL 5 evaluation with a real open-weight model on your own GPUs (for example a cluster in
# Canada, so no data leaves the country). Needs: vllm, the backend installed (pip install -e backend).
#
#   MODEL=Qwen/Qwen2.5-14B-Instruct TP=2 scripts/real-llm-eval.sh
#
# Llama models are gated on Hugging Face: accept the licence there and export HF_TOKEN first.
# A full run makes about 300 model calls (repeated questions are cached), so it takes minutes.
#
# It runs the evaluation twice:
#   level  - the clause text states the Appendix C level read by the parser (tests the pipeline)
#   table  - the model gets the Appendix C row and must work out the level (tests the model)
# Reports: backend/eval/report-<model>-<mode>.md and .json
set -euo pipefail
MODEL=${MODEL:-meta-llama/Llama-3.1-8B-Instruct}
PORT=${PORT:-8001}
TP=${TP:-1}
SAMPLES=${SAMPLES:-3}
ROOT=$(cd "$(dirname "$0")/.." && pwd)

if ! curl -sf "http://localhost:$PORT/v1/models" >/dev/null; then
  echo "Starting vLLM with $MODEL on port $PORT (tensor parallel $TP)"
  vllm serve "$MODEL" --port "$PORT" --tensor-parallel-size "$TP" --max-model-len 8192 >"$ROOT/vllm.log" 2>&1 &
  VLLM_PID=$!
  trap 'kill $VLLM_PID 2>/dev/null || true' EXIT
  for _ in $(seq 1 180); do curl -sf "http://localhost:$PORT/v1/models" >/dev/null && break; sleep 5; done
fi
curl -sf "http://localhost:$PORT/v1/models" >/dev/null || { echo "vLLM did not start; see vllm.log"; exit 1; }

cd "$ROOT/backend"
echo "== Quick check (7 questions)"
AIGOV_LLM_MODE=remote AIGOV_LLM_BASE_URL="http://localhost:$PORT/v1" AIGOV_LLM_MODEL="$MODEL" \
  python -m eval.check_llm || echo "Quick check found problems; the full run continues so you can see where."
for mode in level table; do
  echo "== Appendix C as $mode"
  AIGOV_LLM_MODE=remote AIGOV_LLM_BASE_URL="http://localhost:$PORT/v1" AIGOV_LLM_MODEL="$MODEL" \
  AIGOV_LLM_SAMPLES="$SAMPLES" AIGOV_DADM_APPENDIX="$mode" python -m eval.run_eval || true
done
ls -1 eval/report-*.md
