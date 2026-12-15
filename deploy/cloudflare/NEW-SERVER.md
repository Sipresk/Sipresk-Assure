# Deploy Sipresk Assure to a new server

Hand this file to the session on the new machine. It builds the site from scratch and ends with
the same configuration the current demo runs: the hosted Groq model, and the read-only auditor
demo gate.

Target: branch `V1.1` of `https://github.com/Sipresk/Sipresk-Assure.git`.

The web app and the API run in **one** process: `app.serve:site` serves the built web app at `/`
and the API at `/api`. There is no separate frontend server and no nginx in this path.

## What you need on the machine

- Python 3.11 or newer, Node 20 or newer, git
- `sudo`
- The Groq API key and the demo password. **Neither is in the repository.** Ask the owner for
  both before you start; you cannot finish step 2 without them.

## 1. Build it

Paths below assume `/opt/sipresk-assure`. Change them together if you use another directory.

```bash
sudo mkdir -p /opt/sipresk-assure && sudo chown "$USER" /opt/sipresk-assure
git clone -b V1.1 https://github.com/Sipresk/Sipresk-Assure.git /opt/sipresk-assure
cd /opt/sipresk-assure

python3 -m venv .venv
.venv/bin/pip install -e backend

cd web && npm ci && npm run build && cd ..      # writes web/dist
mkdir -p data
cd backend && AIGOV_DATABASE_URL=sqlite:////opt/sipresk-assure/data/assure.db \
  ../.venv/bin/python -m app.seed --reset && cd ..
```

`npm run build` runs `tsc -b` first, so a type error stops the build. It must end with
`✓ built in …`; if it does not, stop and report the error rather than starting the service.

## 2. Settings file

The model settings and the demo password live **outside** the repository, in a root-only file, so
the key is never committed. Create `/etc/sipresk-assure/llm.env` with these nine settings:

| Setting | Value |
|---|---|
| `AIGOV_LLM_MODE` | `remote` |
| `AIGOV_LLM_PRESET` | `custom` |
| `AIGOV_LLM_BASE_URL` | the Groq OpenAI-compatible endpoint, `https://api.groq.com/openai/v1` |
| `AIGOV_LLM_MODEL` | `openai/gpt-oss-20b` |
| `AIGOV_LLM_MAX_CLASSIFICATION` | `UNCLASSIFIED` |
| `AIGOV_LLM_API_KEY` | the Groq key from the owner (begins `gsk_`) |
| `AIGOV_DEMO_WRITE_PASSWORD` | the demo password from the owner |
| `AIGOV_DEMO_CONTACT_EMAIL` | `info@sipresk.ca` |
| `AIGOV_DATABASE_URL` | set in the service unit instead, in step 3 |

Write it as `KEY=value` lines, one per line, no quotes and no spaces around `=` — systemd reads
this file literally. Then `sudo chmod 600 /etc/sipresk-assure/llm.env`.

Do not echo the key or the password back in your reply, and do not commit this file.

`AIGOV_LLM_MAX_CLASSIFICATION=UNCLASSIFIED` is deliberate: Groq is a hosted API outside Canada, so
the app must not offer to send PROTECTED data to it. Leave it as `UNCLASSIFIED` unless the owner
says the endpoint has been assessed for more.

## 3. Service

The unit in the repository is a **template**. Copy it once, then edit it for this machine; after
that never copy it again (see "Updating" below).

```bash
sudo cp /opt/sipresk-assure/deploy/cloudflare/assure-web.service /etc/systemd/system/
```

Now edit `/etc/systemd/system/assure-web.service` so its `[Service]` section reads:

```ini
[Service]
User=<the user that owns /opt/sipresk-assure>
WorkingDirectory=/opt/sipresk-assure/backend
EnvironmentFile=/etc/sipresk-assure/llm.env
Environment=AIGOV_DATABASE_URL=sqlite:////opt/sipresk-assure/data/assure.db
ExecStart=/opt/sipresk-assure/.venv/bin/uvicorn app.serve:site --host 127.0.0.1 --port 8000 --workers 1
Restart=always
```

Two changes from the template matter: **add the `EnvironmentFile` line**, and **delete the
`Environment=AIGOV_LLM_MODE=mock` line**. Leaving either wrong brings the site up on the mock
model with no demo gate. The template's `User=assure` is a placeholder.

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now assure-web
```

## 4. Check it before exposing it

```bash
curl -s localhost:8000/api/health
```

Expect, allowing for key order:

```json
{"status":"ok","llm_mode":"remote","auth_mode":"dev","residency":"ca-central",
 "demo_gate":true,"demo_readonly_role":"auditor","demo_contact":"info@sipresk.ca"}
```

`llm_mode` of `mock` or `demo_gate` of `false` means step 3 is wrong — fix the unit, do not go on.

Then check the gate itself, substituting the real password. The first must succeed, the second
must be refused:

```bash
curl -s -o /dev/null -w '%{http_code} auditor\n' localhost:8000/api/me -H 'X-User: auditor'
curl -s -o /dev/null -w '%{http_code} owner-no-password\n' localhost:8000/api/me -H 'X-User: owner'
curl -s -o /dev/null -w '%{http_code} owner-with-password\n' localhost:8000/api/me \
  -H 'X-User: owner' -H "X-Demo-Password: $PW"
```

Expect `200 auditor`, `401 owner-no-password`, `200 owner-with-password`. And confirm the model
is named correctly:

```bash
curl -s 'localhost:8000/api/llm?check=true' | python3 -m json.tool
```

The `custom` entry should name Groq as the vendor, with `reachable: true`. The other presets
reporting `reachable: false` is correct on a machine with no local vLLM server and no OpenAI or
Anthropic key — each row explains its own reason.

## 5. Put it on the internet

Only once step 4 passes. The app listens on `127.0.0.1` on purpose, so pick one:

- **Cloudflare Tunnel** (what the current demo uses): see `README.md` in this directory, step 3.
  Point the public hostname at `HTTP localhost:8000`. No inbound ports are opened.
- **A reverse proxy** you already run: proxy to `127.0.0.1:8000` and terminate TLS there.

If this server is meant to answer for `assure.sipresk.ca`, the existing Cloudflare tunnel must be
**moved, not duplicated** — two tunnels on one hostname split traffic between the machines, and
visitors get one or the other at random. Confirm with the owner which hostname this server should
answer for before creating any DNS record.

## Updating later

```bash
cd /opt/sipresk-assure
git pull --ff-only origin V1.1
(cd web && npm ci && npm run build) && .venv/bin/pip install -e backend
sudo systemctl restart assure-web
```

**Never** copy `deploy/cloudflare/assure-web.service` over `/etc/systemd/system/` again. The
installed unit carries this machine's user and its `EnvironmentFile`; overwriting it drops the
model settings and the demo password, and the site returns on the mock model. This has already
happened once on the production VM.

To be able to go back, take a backup before each update and use `rollback.sh` — see the
"Going back to a previous version" and "Update to a new version" sections of `README.md`.

## Notes

- `auth_mode` is `dev`: the browser states its own role in an `X-User` header. That is why the
  demo password is checked on the server in `get_user`, not only in the web app. It stops casual
  editing of a public demo; it is **not** sign-in. For real access control put Cloudflare Access
  in front of the hostname.
- `data/assure.db` is seeded demo data. It is safe to re-seed with `python -m app.seed --reset`,
  which discards everything entered through the site.
- Tests: `.venv/bin/pip install pytest httpx` then `cd backend && ../.venv/bin/python -m pytest`.
  Expect 52 passing (39 existing plus 13 for the demo gate); it takes a few minutes.
