#!/usr/bin/env bash
# Run the TRL 5 evaluation with real models on your own GPUs (keep the data in Canada).
#
#   scripts/real-llm-eval.sh                 # default model (8b)
#   scripts/real-llm-eval.sh qwen14b         # another model from backend/llm-models.yaml
#   scripts/real-llm-eval.sh 8b qwen14b      # several, one after the other, for a side-by-side
#   scripts/serve-model.sh list              # see the choices
#
# For each model: start vLLM if it is not already running, run a 7-question quick check, then the
# evaluation twice (Appendix C level stated / Appendix C table only). Reports go to
# backend/eval/report-<model>-<mode>.md and .json. About 300 model calls per run.
# Llama models are gated on Hugging Face: accept the licence there and export HF_TOKEN first.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
KEYS=("$@"); [ ${#KEYS[@]} -eq 0 ] && KEYS=(default)
SAMPLES=${SAMPLES:-3}

for KEY in "${KEYS[@]}"; do
  IFS='|' read -r KEY MODEL PORT GPUS _ <<<"$(python3 - "$ROOT/backend/llm-models.yaml" "$KEY" <<'PY'
import sys, yaml
d = yaml.safe_load(open(sys.argv[1])); k = d["default"] if sys.argv[2] == "default" else sys.argv[2]
m = d["models"].get(k) or sys.exit(f"Unknown model {k}. Choices: {', '.join(d['models'])}")
print(k, m["model"], "hosted" if m.get("hosted") else m["port"], m.get("gpus"), "", sep="|")
PY
)"
  URL="http://localhost:$PORT/v1"
  STARTED=""
  if [ "$PORT" = hosted ]; then echo "== $KEY is a hosted API; make sure its API key is set"; elif ! curl -sf "$URL/models" >/dev/null; then
    echo "== Starting $KEY ($MODEL)"
    "$ROOT/scripts/serve-model.sh" "$KEY" >"$ROOT/vllm-$KEY.log" 2>&1 &
    STARTED=$!
    for _ in $(seq 1 240); do curl -sf "$URL/models" >/dev/null && break; sleep 5; done
  fi
  if [ "$PORT" != hosted ] && ! curl -sf "$URL/models" >/dev/null; then echo "$KEY did not start; see vllm-$KEY.log"; [ -n "$STARTED" ] && kill "$STARTED"; continue; fi

  cd "$ROOT/backend"
  echo "== $KEY: quick check"
  AIGOV_LLM_MODE=remote AIGOV_LLM_PRESET="$KEY" python -m eval.check_llm || echo "Quick check found problems; continuing."
  for mode in level table; do
    echo "== $KEY: evaluation, Appendix C as $mode"
    AIGOV_LLM_MODE=remote AIGOV_LLM_PRESET="$KEY" AIGOV_LLM_SAMPLES="$SAMPLES" AIGOV_DADM_APPENDIX="$mode" \
      python -m eval.run_eval || true
  done
  [ -n "$STARTED" ] && kill "$STARTED" 2>/dev/null || true   # free the GPUs for the next model
  cd "$ROOT"
done
python3 - "$ROOT/backend/eval" <<'PY'
import glob, json, sys
rows = []
for f in sorted(glob.glob(f"{sys.argv[1]}/report-*.json")):
    r = json.load(open(f)); l = r.get("llm", {})
    rows.append(f"| {l.get('model')} | {l.get('appendix_mode')} | {r.get('rule_to_control_agreement', 0):.2f} | "
                f"{r.get('impact_recall', 0):.2f} | {r.get('planted_gaps_detected', 0):.2f} | {r.get('high_conf_correct', 0):.2f} | "
                f"{'yes' if r.get('all_targets_met') else 'no'} |")
if rows:
    out = ["| Model | Appendix C | Rule agreement | Impact recall | Gaps found | High-confidence correct | All targets |",
           "|---|---|---|---|---|---|---|"] + rows
    open(f"{sys.argv[1]}/model-comparison.md", "w").write("# Model comparison\n\n" + "\n".join(out) + "\n")
    print("\n".join(out))
PY
