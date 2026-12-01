# Supplier Desk

Two Napster video agents that share one **org memory**, so what suppliers say reaches the CFO, and what the CFO
decides reaches the supplier, but only when someone releases it.

- **Asha Rao** (supplier-facing) talks to suppliers on a web portal in English, Hindi, Kannada or Tamil, explains
  rejected invoices, takes corrected PO numbers and resubmits on the spot.
- **Dev Menon** (CFO-facing) briefs the CFO, leading with what needs a decision, connects deadlines to what suppliers
  told Asha, and acts on decisions (payment priority, notes).
- The **AP team** gets a page, not an avatar: the org memory feed, release controls and a live tool-call log.

The buyer, **Kaveri Motors Pvt Ltd**, is a fictional auto-parts maker in Bengaluru. Built for the Napster API Ignite
Hackathon.

## The rule: information flows up freely, and down only when released

| Layer | UI label | Who can read it |
|---|---|---|
| `external` | Shared with supplier | Asha (only for the verified supplier), AP team, CFO |
| `internal` | Finance team | AP team, CFO |
| `exec` | CFO only | CFO |

Enforced on the server (`app/memory.py`, `app/tools.py`), whatever the model asks for:

1. Asha's writes are always `internal` and always about the verified supplier.
2. Exception: a successful `resubmit_invoice` makes the server write a factual `external` status line.
3. The CFO can write any layer. `set_payment_priority` writes `external` if `tell_supplier`, else `exec`.
4. The AP team adds `internal` notes and releases `internal` entries to `external`; it can't touch `exec` (HTTP 403).
5. Org-wide entries (subject `org`) can never be released to a supplier.
6. Asha never sees `author` or `visibility`, so suppliers never learn who wrote what internally.

**Roles don't depend on the conversation.** Each agent's tools are registered at a different secret URL path
(`/fn/{secret_role_key}/{tool}`), and the server maps the key to a role. A supplier can't argue their way into the
CFO's tools, because the model never controls the URL. For portal calls, the backend also attaches the verified
`session_id` to the Napster connection (`externalClientProfile`); Napster forwards it in every tool call's `metadata`,
and it takes precedence over any session id the model types.

## Demo walkthrough

1. **`/portal`**: sign in as `SUP-014`, phone ending `2038`. Ask Asha (in Hindi) why INV-4471 was rejected; say it's
   your second call and you need the money for wages on the 5th.
2. **`/team`**: Asha's note appears, labelled *Finance team*.
3. **`/cfo`**: Dev leads with Shree Ganesh Fabricators: 6 days to the MSME deadline, rejected on a PO typo, called
   twice, wages due. Say "Prioritize them and let them know."
4. **`/portal`**, new call: Asha opens with the CFO's decision and asks for the corrected PO. Say `PO-88213`; the
   stamp flips from Rejected to Scheduled, paid the next weekday. Ask what the CFO said: she shares only the released
   decision.

Use **Reset demo data** on `/team` between runs. All seed dates are relative to today, and the data reseeds
automatically on the first start of each day.

## Run locally

Requires Python 3.12. Commands assume macOS or Linux.

### 1. Without Napster (no account needed)

```bash
git clone https://github.com/shaik-m-huzaifa/supplier-desk-napster.git
cd supplier-desk-napster
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 8000
```

Open <http://localhost:8000>. The portal, CFO briefing and AP team pages all work with seed data; the video panels
show "Agent not connected". Run the tests with `.venv/bin/python -m pytest -q`.

(With [uv](https://docs.astral.sh/uv/): `uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python -r requirements-dev.txt`.)

### 2. With live Napster agents, from your laptop

Napster calls the agents' tools from its cloud, so it needs a public https URL that reaches your machine. A tunnel
such as [ngrok](https://ngrok.com/download) is enough for local testing.

1. Create `.env` and add your Napster API key:
   ```bash
   cp .env.example .env
   python3 -c "import secrets; [print(k + '=' + secrets.token_urlsafe(24)) for k in ('FN_KEY_SUPPLIER', 'FN_KEY_CFO', 'ADMIN_KEY')]"
   ```
   Use the three generated values to fill the blank lines of the same names in `.env`, and set `NAPSTER_API_KEY`.
2. Start the app with your settings, and a tunnel in a second terminal:
   ```bash
   .venv/bin/uvicorn app.main:app --port 8000 --env-file .env
   ```
   ```bash
   ngrok http 8000
   ```
3. Put the `https://….ngrok-free.app` address ngrok prints into `PUBLIC_URL` in `.env`, then register the tools and
   agents (pick two companion ids from `stock` and set `SUPPLIER_COMPANION_ID` and `CFO_COMPANION_ID` first):
   ```bash
   .venv/bin/python scripts/setup_napster.py check
   .venv/bin/python scripts/setup_napster.py stock
   .venv/bin/python scripts/setup_napster.py setup
   ```
4. Copy the printed `SUPPLIER_AGENT_ID` and `CFO_AGENT_ID` into `.env` and restart uvicorn (step 2).
5. Open <http://localhost:8000> in Chrome and allow the microphone when an agent starts.

A free ngrok address changes every time ngrok restarts. When it does, update `PUBLIC_URL` and run
`setup_napster.py setup` again; it re-points the existing tools and agents instead of creating new ones.
`/api/debug/calls?key=<ADMIN_KEY>` shows the last 25 raw tool calls from Napster.

## Setup order (Napster)

1. **Deploy the backend** (Render: *New → Blueprint* on this repo uses `render.yaml` and `Dockerfile`; health check
   `/api/health`). Set `NAPSTER_API_KEY` and `PUBLIC_URL`; `FN_KEY_*` and `ADMIN_KEY` are generated.
2. **Register with Napster** from your machine, with the same env values in `.env`:
   ```bash
   .venv/bin/python scripts/setup_napster.py check                  # which base URL accepts the key
   .venv/bin/python scripts/setup_napster.py stock --search ""      # pick stock companions, or set *_PHOTO_URL
   .venv/bin/python scripts/setup_napster.py setup                  # tools, companions, agents (safe to re-run)
   ```
   The script reads every tool schema from `app/tools.py` and puts the persona text from `app/personas.py` into the
   agent's `providerSettings.instructions` (plus the companion `description` when it creates one).
3. **Set the printed `SUPPLIER_AGENT_ID` and `CFO_AGENT_ID`** on the deployment and redeploy.

| Variable | Purpose |
|---|---|
| `NAPSTER_API_KEY` | Server-side only; never sent to the browser |
| `NAPSTER_BASE_URL` | Default `https://napster-api.napster.com` (verified); the hackathon guide also mentions `https://companion-api.napster.com` |
| `PUBLIC_URL` | Deployed https URL; tool URLs are built from it |
| `FN_KEY_SUPPLIER`, `FN_KEY_CFO` | Secret path keys that identify each agent's role |
| `SUPPLIER_AGENT_ID`, `CFO_AGENT_ID` | From the setup script |
| `SUPPLIER_PHOTO_URL`, `CFO_PHOTO_URL` | Optional avatar photos |
| `SUPPLIER_COMPANION_ID`, `CFO_COMPANION_ID`, `*_VOICE_ID` | Optional, setup script only |
| `ADMIN_KEY` | Unlocks `/api/debug/calls?key=…` (last 25 raw tool payloads) |

## Unknowns from the brief, and how they're handled

1. **Tool-call payload shape.** Napster's docs show an `https` explicit call as a POST with `arguments` plus
   `metadata`. The extractor (`app/args.py`) also accepts `args`, `parameters`, `params`, `input`, nested `data`,
   OpenAI-style `function`, JSON strings and bare fields. Check the real format at `/api/debug/calls?key=ADMIN_KEY`.
   Tools always answer HTTP 200 with `{"ok": true, "result": …}` or `{"ok": false, "error": "…"}`, well under
   Napster's 5-second tool timeout.
2. **Agent instructions.** Agents take `providerSettings.instructions`, which overrides the companion's prompt. Stock
   companions work as-is because the persona lives on the agent.
3. **Napster per-person memory.** The backend sets `externalClientId` to the supplier id, but org memory never depends on
   it: Asha calls `recall` at the start of every conversation.
4. **Voices.** Defaults are `coral` (Asha) and `ash` (Dev). No `language` is set on the agent, so it can switch
   between English, Hindi, Kannada and Tamil mid-call. Test Hindi early.
5. **Function names are unique per Napster account.** Dev's memory tools are registered as `dev_recall` and
   `dev_remember` (same endpoints, `/fn/{key}/recall` and `/remember`). The setup script matches functions by name, so
   re-running it after `PUBLIC_URL` changes re-points them instead of duplicating.

## Simplifications

- The 45-day MSME payment deadline is counted from the invoice date (the MSMED Act counts from acceptance).
- "Conversations" in the CFO briefing are supplier sessions (portal sign-ins and voice verifications) in the last 7 days.
- Authentication is the supplier code plus last-4-digits check; the CFO and AP team pages are open for the demo.
- SQLite in a temp directory: data resets when the container restarts.

## File layout

```
app/
  main.py         FastAPI app: /fn tools endpoint, page APIs, Napster token, static pages
  tools.py        Tool registry: JSON schema + handler for every Asha and Dev tool
  memory.py       Org memory layers and the write/release rules
  args.py         Tool-call argument extractor (any envelope) + trusted session from metadata
  db.py           SQLite schema and seed data (dates relative to today)
  personas.py     Asha and Dev persona instructions
  formatting.py   ₹ Indian digit grouping, amounts in words, payment-run dates
  config.py       Environment settings, role key mapping
static/           index, portal, cfo, team pages; shared styles.css and common.js
scripts/setup_napster.py   Registers tools, companions and agents
tests/test_rules.py        Visibility rules, tool permissions, extractor, pages
Dockerfile, render.yaml, .env.example
```
