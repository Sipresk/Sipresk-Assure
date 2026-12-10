#!/usr/bin/env bash
# Optional: reload clean demo data (run nightly from cron so visitors' changes do not pile up).
#   0 3 * * * /opt/sipresk-assure/deploy/cloudflare/reset-demo.sh
set -euo pipefail
cd /opt/sipresk-assure/backend
export AIGOV_DATABASE_URL=sqlite:////opt/sipresk-assure/data/assure.db
sudo systemctl stop assure-web
/opt/sipresk-assure/.venv/bin/python -m app.seed --reset
sudo systemctl start assure-web
