# 🎧 AI Support Agent

**An AI customer-support agent platform — ticket triage, TF-IDF
knowledge-base retrieval, grounded suggested replies, sentiment analysis,
SLA tracking, escalation rules, agent routing and duplicate detection —
in pure Python, with zero dependencies.**

Retrieval is a from-scratch
TF-IDF engine you can audit, suggested replies always cite their source
article (or honestly hand off to a human), SLA and escalation decisions
report every rule that fired, and the whole platform runs anywhere
Python 3.10+ runs — no API keys, no vector database, no `pip install`.

> **Honest positioning:** this is a complete, production-shaped reference
> platform, not a hosted helpdesk and not an LLM wrapper. The "AI" is
> deterministic and explainable by design — IR math, lexicons and rules
> you can inspect and test — with clean seams where an LLM provider can
> be plugged in. Demo data is fictional and labelled.

---

## The problem

Support queues fail in predictable ways: urgent tickets wait behind
password resets, agents retype answers that already exist in the help
centre, SLAs breach silently, and one outage becomes 200 duplicate
tickets. AI Support Agent closes that loop — **ingest → triage →
retrieve → draft → route/escalate → measure** — as a transparent,
self-hostable engine a developer can read end-to-end in an afternoon.

## Features

| Area | What it does |
|---|---|
| 🏷️ Ticket triage | Automatic category detection (billing / technical / account / shipping / general) and priority assignment from urgency language, customer tier and sentiment — with reasons |
| 🔎 Knowledge-base retrieval | From-scratch TF-IDF index (log-scaled TF, smoothed IDF, cosine similarity), stopword handling, category filters, ranked hits with scores |
| ✍️ Suggested replies | Drafts grounded in the top retrieved article, **citing the source**, personalised greeting, empathy opener for angry customers; low-confidence cases flag `needs_human` instead of inventing an answer |
| 🤖 Auto-deflection | Safe auto-answer decision: only high-confidence, article-backed replies for non-urgent, non-enterprise tickets; every blocker is listed |
| 😊 Sentiment analysis | Lexicon scoring (−1…1) with negation handling ("not good" flips polarity) and matched-word audit trail |
| ⏱️ SLA tracking | Per-priority first-response/resolution policies, tier multipliers (enterprise = half window), breach + at-risk detection, compliance reporting |
| 🚨 Escalation rules | Ordered rules engine (urgent → on-call, SLA breach/at-risk, severe sentiment, enterprise impact, repeat contact, ticket age) — level, queue and every fired reason |
| 🧭 Agent routing | Skill-based assignment with capacity-aware load balancing; urgent work can use the last slot, normal work preserves headroom |
| 👯 Duplicate detection | TF-IDF similarity over ticket text to surface near-duplicates (e.g. outage storms) for merging |
| 📊 Analytics | Category/priority/status/tier mix, sentiment distribution, avg first-response & resolution hours, weighted agent workload, SLA compliance |
| 🌐 REST API + demo UI | Stdlib `http.server`, optional `X-API-Key` auth, search + pagination, OpenAPI document at `/api/openapi.json`, live dashboard at `/` |
| 💾 Persistence | SQLite store (thread-safe) with JSON import/export round-trip |
| 🖥️ CLI | `demo`, `triage`, `search`, `serve`, `import`, `export` |

## Architecture

```mermaid
flowchart LR
    IN[Ticket ingest<br/>API / CLI / JSON] --> TRI[triage<br/>category · priority · sentiment]
    TRI --> KB[(TF-IDF knowledge base)]
    KB --> REP[suggested reply<br/>cited · confidence]
    REP --> DEF{deflection<br/>safe to auto-answer?}
    TRI --> SLA[SLA engine<br/>deadlines · breach · at-risk]
    SLA --> ESC[escalation rules<br/>level · queue · reasons]
    TRI --> ROUTE[routing<br/>skills · capacity]
    TRI --> DUP[duplicate detection<br/>TF-IDF similarity]
    DEF & ESC & ROUTE --> AN[analytics<br/>workload · compliance]
    AN --> STORE[(SQLite / JSON)]
    STORE --> API[REST API + demo UI + CLI]
```

Clean package layout — domain logic is framework-free and independently
testable; API and CLI are thin adapters:

```
ai_support_agent/
├── models.py       Ticket, Article (validated dataclasses)
├── triage.py       Category + priority assignment with reasons
├── sentiment.py    Lexicon sentiment with negation handling
├── knowledge.py    From-scratch TF-IDF retrieval engine
├── replies.py      KB-grounded suggested replies with citations
├── duplicates.py   Similar-ticket detection + deflection decision
├── sla.py          SLA policies, deadlines, compliance
├── escalation.py   Escalation rules engine
├── routing.py      Skill/capacity agent routing + queue load
├── analytics.py    Queue and agent analytics
├── store.py        SQLite persistence + JSON import/export
├── api.py          REST API + demo dashboard (stdlib http.server)
├── cli.py          Command-line interface
├── config.py       Env-based config + logging
└── errors.py       Typed errors mapped to HTTP status codes
tests/              77 tests (unittest, zero installs)
examples/           Runnable demo + labelled fictional sample data
```

## Quickstart

```bash
git clone https://github.com/arun23133/ai-support-agent.git && cd ai-support-agent

# 1. End-to-end demo on fictional data (no install needed)
python3 -m ai_support_agent demo

# 2. Triage a ticket from the command line
python3 -m ai_support_agent triage "Charged twice" "I need a refund for this invoice" --tier pro

# 3. Search the knowledge base (TF-IDF)
python3 -m ai_support_agent search "charged twice refund"

# 4. Start the REST API + demo dashboard
python3 -m ai_support_agent serve          # http://127.0.0.1:8766
```

Real output from the demo (fictional customers):

```
AI Support Agent — demo run (fictional data)

[high  ] Charged twice for my subscription
         category=billing queue=billing-support sentiment=negative (-0.25)
[urgent] URGENT: production API is down
         category=technical queue=technical-support sentiment=negative (-0.25)
         escalation level 2 -> on-call-lead
[high  ] Locked out of my account
         category=account queue=account-support sentiment=neutral (0.0)
[normal] Where is my package?
         category=shipping queue=shipping-support sentiment=neutral (0.0)
```

Docker:

```bash
docker build -t ai-support-agent .
docker run -p 8766:8766 ai-support-agent
```

## API reference

Base URL `http://127.0.0.1:8766`. Set `SUPPORT_AGENT_API_KEY` to require
an `X-API-Key` header on `/api/*`. Machine-readable spec:
`GET /api/openapi.json`.

| Method | Route | Description |
|---|---|---|
| GET | `/` | Demo dashboard |
| GET | `/health` | Liveness probe |
| GET | `/api/tickets?q=&status=&category=&limit=&offset=` | Search/list tickets with SLA + escalation |
| POST | `/api/tickets` | Ingest + auto-triage (+ auto-escalate) → `201` |
| GET | `/api/tickets/{id}` | One ticket with SLA + escalation decision |
| POST | `/api/tickets/{id}/reply` | KB-grounded suggested reply with citations |
| POST | `/api/tickets/{id}/route` | Skill/capacity routing given an agent roster |
| POST | `/api/tickets/{id}/status` | Update status (stamps response/resolution times) |
| GET | `/api/tickets/{id}/similar` | Similar / duplicate tickets |
| GET | `/api/tickets/{id}/deflection` | Safe auto-answer decision + blockers |
| POST | `/api/triage` | Triage ad-hoc text (not stored) |
| GET | `/api/kb/search?q=&top_k=&category=` | TF-IDF knowledge-base search |
| POST | `/api/kb/articles` | Add a knowledge-base article |
| GET | `/api/analytics` | Queue analytics + SLA compliance |

```bash
curl -X POST localhost:8766/api/tickets -H 'Content-Type: application/json' -d '{
  "subject": "URGENT: production API is down",
  "body": "Integration failing with timeout errors, losing money",
  "customer_email": "ops@example.com", "customer_tier": "enterprise"}'
# → 201, auto-triaged urgent/technical and escalated to on-call
```

Errors are consistent JSON: `{"error": "..."}` with `401/404/409/422`
statuses from the typed error hierarchy.

## Library usage

```python
from ai_support_agent import KnowledgeBase, Ticket, suggest_reply, triage_ticket
from ai_support_agent.demo_data import demo_articles

ticket = Ticket(subject="Charged twice", body="Refund my duplicate invoice",
                customer_email="user@example.com", customer_name="Jamie Lee")
triage_ticket(ticket)                       # category=billing, priority=high
reply = suggest_reply(ticket, KnowledgeBase(demo_articles()))
print(reply.confidence, reply.cited_article_ids)   # grounded + cited
print(reply.body)
```

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `SUPPORT_AGENT_HOST` / `SUPPORT_AGENT_PORT` | `127.0.0.1` / `8766` | API bind |
| `SUPPORT_AGENT_DB` | `ai_support_agent.db` | SQLite path |
| `SUPPORT_AGENT_API_KEY` | *(unset = open, local dev)* | Require `X-API-Key` |
| `SUPPORT_AGENT_LOG_LEVEL` | `INFO` | Logging verbosity |

CLI flags (`--host/--port/--db`) override the environment; the API key is
read from the environment only. If a key is set, the demo dashboard prompts
for it once and keeps it in `sessionStorage`. Request bodies are capped at
1 MB.

## Testing

```bash
python3 -m unittest discover -s tests -v   # 77 tests, all passing
```

Coverage spans triage categories/priorities, sentiment negation, TF-IDF
ranking and filters, reply grounding/citation and human handoff, SLA
deadlines/breach/at-risk/compliance, escalation rules, routing capacity
guardrails, duplicate detection, deflection safety, store round-trips
and live HTTP API behaviour. CI runs the suite plus a demo smoke test on
Python 3.10–3.12 (GitHub Actions).

## Design principles

1. **Grounded or silent** — suggested replies cite a real article or hand
   off to a human; the system never fabricates an answer.
2. **Explainable decisions** — triage, SLA, escalation, routing and
   deflection all return their reasons.
3. **Zero dependencies** — stdlib only; clone and run, audit everything.
4. **Humans keep the hard cases** — urgent and enterprise tickets are
   never auto-answered, and agent capacity is never exceeded.
5. **Honest demo data** — fictional customers, `.example` emails, no
   invented metrics or users anywhere in this repo.

## Limitations (honest)

- No helpdesk/email integration and no LLM calls: suggested replies are
  drafts grounded in your articles, for a human (or a guarded
  auto-deflection rule) to send.
- Triage/sentiment are keyword/lexicon heuristics; TF-IDF tokenisation is
  ASCII-oriented, so non-English tickets retrieve poorly.
- SLA windows are elapsed hours, not business-hours calendars.
- Single shared API key, no per-user auth/tenancy. Put a reverse proxy with
  TLS in front before exposing it beyond localhost.
- SQLite store suits a single process; it is not a multi-writer database.

## Roadmap

- [ ] LLM provider seam for reply drafting (bring-your-own key), keeping
      KB grounding and citation requirements
- [ ] Helpdesk sync adapters (Zendesk / Freshdesk / Intercom)
- [ ] CSAT collection + per-agent quality analytics
- [ ] Business-hours SLA calendars and holiday schedules
- [ ] Multi-workspace tenancy + role-based API keys

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Zero-dependency rule applies.

## License

[MIT](LICENSE) © 2026 Arun Patil
