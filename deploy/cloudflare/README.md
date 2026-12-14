# Host the demo at https://assure.sipresk.ca with Cloudflare (free)

The app runs on one always-on Linux machine (a lab server or a small VM). A free Cloudflare Tunnel
connects it to `assure.sipresk.ca`, with HTTPS, and no open ports. The web app and the API run in one
process (`app.serve:site`): the web app at `/`, the API at `/api`.

Needs: the `sipresk.ca` domain on a Cloudflare account (its nameservers point to Cloudflare), and
Python 3.11+, Node 20+ and git on the machine.

## 1. Install the app

```bash
sudo useradd -m -d /opt/sipresk-assure assure        # or use your own user
sudo -iu assure
git clone https://github.com/farhoudjk/ai-governance-platform.git /opt/sipresk-assure
cd /opt/sipresk-assure
python3 -m venv .venv && .venv/bin/pip install -e backend
cd web && npm ci && npm run build && cd ..            # makes web/dist
mkdir -p data
cd backend && AIGOV_DATABASE_URL=sqlite:////opt/sipresk-assure/data/assure.db ../.venv/bin/python -m app.seed --reset
```

Check it: `../.venv/bin/uvicorn app.serve:site --port 8000`, then open http://localhost:8000.

## 2. Run it as a service

```bash
sudo cp /opt/sipresk-assure/deploy/cloudflare/assure-web.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now assure-web
curl -s localhost:8000/api/me -H "X-User: admin"    # should print the admin user
```

## 3. Connect the tunnel

In the Cloudflare dashboard: **Zero Trust → Networks → Tunnels → Create a tunnel → Cloudflared**,
name it `sipresk-assure`, and run the install command it shows on the machine (it installs
`cloudflared` as a service). Then add a **Public hostname**:

| Subdomain | Domain | Service |
|---|---|---|
| `assure` | `sipresk.ca` | `HTTP` `localhost:8000` |

Cloudflare creates the DNS record. Open https://assure.sipresk.ca.

## 4. Optional

- Clean data every night: `crontab -e` and add `0 3 * * * /opt/sipresk-assure/deploy/cloudflare/reset-demo.sh`.
- Limit who can see it: **Zero Trust → Access → Applications → Add**, for `assure.sipresk.ca`, and allow
  the evaluators' email addresses (one-time code by email).
- Real model: set `AIGOV_LLM_MODE` and the model settings in the service file (see the main README).

## Going back to a previous version

Every deployment first saves the built site, the database, the environment file and the service
unit into `/opt/sipresk-assure/backups`, named by a timestamp.

```bash
cd /opt/sipresk-assure/deploy/cloudflare
./rollback.sh --list           # the versions you can return to
./rollback.sh                  # the most recent one
./rollback.sh 20261214-222327  # a specific one
```

A rollback saves the current state first, so it can itself be undone; the script prints the
command. Keep the backups directory out of the repository and off any public share: it holds
the demo database and the environment file.

## Update to a new version

```bash
cd /opt/sipresk-assure
STAMP=$(date +%Y%m%d-%H%M%S)                      # save the version now live
mkdir -p backups && git rev-parse HEAD > backups/$STAMP.commit
tar czf backups/$STAMP-dist.tgz -C web dist
cp data/assure.db backups/$STAMP-assure.db
sudo cp /etc/sipresk-assure/llm.env backups/$STAMP-llm.env
sudo cp /etc/systemd/system/assure-web.service backups/$STAMP-assure-web.service
echo $STAMP > backups/LATEST

git stash push deploy/cloudflare/assure-web.service   # this machine sets its own User=
git pull --ff-only origin V1.1 && git stash pop
(cd web && npm ci && npm run build) && .venv/bin/pip install -e backend
sudo systemctl restart assure-web
```

Do not copy `deploy/cloudflare/assure-web.service` over `/etc/systemd/system/` during an update.
The installed unit is edited for this machine (its user, and `EnvironmentFile`); overwriting it
drops the model settings and the demo password, and the site comes back on the mock model.

### The public demo's read-only mode

`/etc/sipresk-assure/llm.env` also carries:

```
AIGOV_DEMO_WRITE_PASSWORD=...        # empty or absent: every role is open, as before
AIGOV_DEMO_CONTACT_EMAIL=info@sipresk.ca
```

With a password set, the site opens as the auditor, who can read everything and change nothing.
Any other role needs the password, checked on every request in `get_user` — not only in the web
app, because in `dev` auth mode the browser chooses the role it claims. It keeps visitors from
editing a public demo; it is not a replacement for real sign-in. Use Cloudflare Access for that.
