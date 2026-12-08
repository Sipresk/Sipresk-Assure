#!/usr/bin/env bash
# Start one model from backend/llm-models.yaml with vLLM, on its own port.
#   scripts/serve-model.sh            # the default (8b)
#   scripts/serve-model.sh qwen14b
#   scripts/serve-model.sh list       # show the choices
# Runs in the foreground; add & to keep it in the background. Llama models need HF_TOKEN.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
KEY=${1:-default}
read_preset() {
  python3 - "$ROOT/backend/llm-models.yaml" "$1" <<'PY'
import sys, yaml
d = yaml.safe_load(open(sys.argv[1]))
k = d["default"] if sys.argv[2] == "default" else sys.argv[2]
if sys.argv[2] == "list":
    for key, m in d["models"].items():
        where = "hosted API" if m.get("hosted") else f"port {m['port']}  gpus {m['gpus']}"
        print(f"{key:10} {m['model']:42} {where}{'  (default)' if key == d['default'] else ''}  {m['note']}")
    sys.exit(0)
m = d["models"].get(k)
if not m:
    sys.exit(f"Unknown model {k}. Choices: {', '.join(d['models'])}")
if m.get("hosted"):
    sys.exit(f"{k} is a hosted API; nothing to serve. Set {m['api_key_env']} and pick it in the web app.")
print(k, m["model"], m["port"], m["gpus"], m.get("vllm_args", ""), sep="|")
PY
}
if [ "$KEY" = list ]; then read_preset list; exit 0; fi
LINE=$(read_preset "$KEY") || exit 1
IFS='|' read -r KEY MODEL PORT GPUS ARGS <<<"$LINE"
TP=${TP:-$GPUS}
echo "Serving $KEY ($MODEL) on port $PORT with $TP GPU(s)"
# shellcheck disable=SC2086
exec vllm serve "$MODEL" --port "$PORT" --tensor-parallel-size "$TP" $ARGS
