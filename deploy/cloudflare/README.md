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

## Update to a new version

```bash
cd /opt/sipresk-assure && git pull && (cd web && npm ci && npm run build) && .venv/bin/pip install -e backend
sudo systemctl restart assure-web
```
