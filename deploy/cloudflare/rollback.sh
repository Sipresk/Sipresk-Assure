#!/usr/bin/env bash
# Put the website back to a saved version.
#
#   ./rollback.sh            # the most recent backup
#   ./rollback.sh 20261214-222327
#   ./rollback.sh --list
#
# Each deployment writes <stamp>.commit, <stamp>-dist.tgz, <stamp>-assure.db,
# <stamp>-llm.env and <stamp>-assure-web.service into /opt/sipresk-assure/backups.
set -euo pipefail

APP=/opt/sipresk-assure
B=$APP/backups

[ "${1:-}" = "--list" ] && { ls -1 "$B"/*.commit 2>/dev/null | xargs -rn1 basename | sed 's/\.commit$//'; exit 0; }

STAMP=${1:-$(cat "$B/LATEST" 2>/dev/null || true)}
[ -n "$STAMP" ] || { echo "No backup to roll back to. Try --list."; exit 1; }
[ -f "$B/$STAMP.commit" ] || { echo "No backup $STAMP. Try --list."; exit 1; }

COMMIT=$(cat "$B/$STAMP.commit")
echo "Rolling back to $STAMP (commit ${COMMIT:0:8})"
read -rp "This replaces the live site and its database. Continue? [y/N] " a
[ "$a" = "y" ] || { echo "Stopped; nothing changed."; exit 1; }

# Save what is live now, so a rollback can itself be undone.
NOW=$(date +%Y%m%d-%H%M%S)-before-rollback
tar czf "$B/$NOW-dist.tgz" -C "$APP/web" dist
cp "$APP/data/assure.db" "$B/$NOW-assure.db"
git -C "$APP" rev-parse HEAD > "$B/$NOW.commit"
echo "Current state saved as $NOW"

git -C "$APP" stash push -m "before rollback $NOW" >/dev/null 2>&1 || true
git -C "$APP" checkout -q "$COMMIT"

rm -rf "$APP/web/dist"
tar xzf "$B/$STAMP-dist.tgz" -C "$APP/web"
cp "$B/$STAMP-assure.db" "$APP/data/assure.db"
sudo cp "$B/$STAMP-llm.env" /etc/sipresk-assure/llm.env
sudo cp "$B/$STAMP-assure-web.service" /etc/systemd/system/assure-web.service
sudo systemctl daemon-reload
sudo systemctl restart assure-web
sleep 5
echo
curl -s --max-time 10 http://127.0.0.1:8000/api/health || echo "The site did not answer; check: journalctl -u assure-web -n 40"
echo
echo "Back on $STAMP. To undo this rollback: ./rollback.sh $NOW"
