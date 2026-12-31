"""REST API + web demo UI, built on the stdlib ``http.server``.

Routes
------
GET  /                          demo dashboard (HTML)
GET  /health                    liveness probe
GET  /api/tickets               list tickets (optional ?status=&category=)
POST /api/tickets               ingest + auto-triage a ticket -> 201
GET  /api/tickets/{id}          one ticket with SLA + escalation decision
POST /api/tickets/{id}/reply    suggested reply grounded in the KB
POST /api/tickets/{id}/status   {"status": "resolved"}
POST /api/triage                triage ad-hoc text (not stored)
GET  /api/kb/search?q=...       TF-IDF knowledge-base search
POST /api/kb/articles           add a knowledge-base article
GET  /api/analytics             queue / agent analytics + SLA compliance
"""
from __future__ import annotations

import hmac
import json
import logging
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .analytics import dashboard
from .config import Config
from .demo_data import demo_articles, demo_tickets
from .errors import SupportAgentError, ValidationError
from .duplicates import deflection_decision, find_similar
from .escalation import apply_escalation, evaluate_escalation
from .routing import Agent, assign_ticket, queue_load
from .models import STATUSES, Article, Ticket
from .replies import suggest_reply
from .sla import sla_status
from .store import Store
from .triage import triage_text, triage_ticket

logger = logging.getLogger("ai_support_agent.api")
MAX_BODY_BYTES = 1_000_000
_SERVER_MANAGED = {"id", "created_at", "first_response_at", "resolved_at",
                   "history", "assignee", "status", "category", "priority"}

DEMO_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Support Agent — Demo</title>
<style>
 body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:880px;padding:0 1rem;
      background:#0f172a;color:#e2e8f0} h1{font-size:1.6rem} .card{background:#1e293b;
      border-radius:12px;padding:1rem 1.25rem;margin:1rem 0} table{width:100%;
      border-collapse:collapse} td,th{padding:.45rem .5rem;border-bottom:1px solid #334155;
      text-align:left} .urgent{color:#f87171;font-weight:700} .high{color:#fbbf24;
      font-weight:700} button{background:#0284c7;color:#fff;border:0;border-radius:8px;
      padding:.55rem 1rem;cursor:pointer} input{width:70%;border-radius:8px;padding:.55rem}
 pre{white-space:pre-wrap} .muted{color:#94a3b8;font-size:.9rem}
</style></head><body>
<h1>🎧 AI Support Agent <span class="muted">demo dashboard (fictional data)</span></h1>
<div class="card"><h2>Queue analytics</h2><div id="analytics">Loading…</div></div>
<div class="card"><h2>Tickets (auto-triaged)</h2><div id="tickets">Loading…</div></div>
<div class="card"><h2>Search the knowledge base</h2>
<input id="q" value="charged twice refund"> <button onclick="search()">Search</button>
<pre id="result"></pre></div>
<script>
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,opts={}){
  const key=sessionStorage.getItem('supportApiKey');
  opts.headers={...(opts.headers||{}),...(key?{'X-API-Key':key}:{})};
  let r=await fetch(path,opts);
  if(r.status===401){const entered=prompt('API key required');if(entered){sessionStorage.setItem('supportApiKey',entered);return api(path,opts);}}
  return r;
}
async function load(){
  const a=await (await api('/api/analytics')).json();
  document.getElementById('analytics').textContent=
    `${a.total_tickets} tickets · ${a.open_tickets} open · `+
    `categories ${JSON.stringify(a.by_category)} · `+
    `SLA resolution compliance ${a.sla.resolution_compliance}`;
  const tickets=await (await api('/api/tickets')).json();
  document.getElementById('tickets').innerHTML='<table><tr><th>Subject</th><th>Category</th>'+
   '<th>Priority</th><th>Status</th><th>SLA due</th></tr>'+tickets.map(t=>
   `<tr><td>${esc(t.subject)}</td><td>${esc(t.category)}</td>`+
   `<td class="${esc(t.priority)}">${esc(t.priority)}</td><td>${esc(t.status)}</td>`+
   `<td>${esc(t.sla.resolution_due.slice(0,16).replace('T',' '))}</td></tr>`).join('')+'</table>';
}
async function search(){
  const q=encodeURIComponent(document.getElementById('q').value);
  const hits=await (await api('/api/kb/search?q='+q)).json();
  document.getElementById('result').textContent=
    hits.map(h=>`${h.score}  ${h.article.title}`).join('\\n')||'No matches';
}
load();
</script></body></html>"""


def _ticket_view(ticket: Ticket) -> dict:
    view = ticket.to_dict()
    view["sla"] = sla_status(ticket).to_dict()
    view["escalation"] = evaluate_escalation(ticket).to_dict()
    return view


OPENAPI = {"openapi": "3.0.0", "info": {"title": "AI Support Agent API", "version": "1.0.0"},
 "paths": {"/api/tickets": {"get": {"summary": "List/search tickets (?q=&status=&category=&limit=&offset=)"},
           "post": {"summary": "Ingest + auto-triage a ticket"}},
  "/api/tickets/{id}/reply": {"post": {"summary": "KB-grounded suggested reply"}},
  "/api/tickets/{id}/route": {"post": {"summary": "Skill/capacity agent routing"}},
  "/api/tickets/{id}/similar": {"get": {"summary": "Similar/duplicate tickets"}},
  "/api/tickets/{id}/deflection": {"get": {"summary": "Safe auto-answer decision"}},
  "/api/triage": {"post": {"summary": "Triage ad-hoc text"}},
  "/api/kb/search": {"get": {"summary": "TF-IDF knowledge-base search"}},
  "/api/analytics": {"get": {"summary": "Queue analytics + SLA compliance"}},
  "/api/tickets/{id}": {"get": {"summary": "One ticket with SLA + escalation"}},
  "/api/tickets/{id}/status": {"post": {"summary": "Update ticket status"}},
  "/api/kb/articles": {"post": {"summary": "Add a knowledge-base article"}},
  "/health": {"get": {"summary": "Liveness probe"}}}}


def make_handler(store: Store, api_key: str = ""):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            logger.info("%s - %s", self.address_string(), fmt % args)

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def _body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError as exc:
                raise ValidationError("invalid Content-Length header") from exc
            if length < 0 or length > MAX_BODY_BYTES:
                raise ValidationError(f"request body must be at most {MAX_BODY_BYTES} bytes")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw or b"{}")
            except json.JSONDecodeError as exc:
                raise ValidationError(f"request body is not valid JSON: {exc}") from exc
            if not isinstance(data, dict):
                raise ValidationError("request body must be a JSON object")
            return data

        def _authorised(self, path: str) -> bool:
            return (not api_key or not path.startswith("/api/")
                    or hmac.compare_digest(self.headers.get("X-API-Key") or "", api_key))

        def do_GET(self):  # noqa: N802
            try:
                if not self._authorised(urlparse(self.path).path):
                    return self._json(401, {"error": "missing or invalid X-API-Key"})
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if parsed.path == "/":
                    self._send(200, DEMO_HTML.encode(), "text/html; charset=utf-8")
                elif parsed.path == "/api/openapi.json":
                    self._json(200, OPENAPI)
                elif parsed.path == "/health":
                    self._json(200, {"status": "ok", "service": "ai-support-agent"})
                elif parsed.path == "/api/tickets":
                    tickets = store.list_tickets(query.get("status", [None])[0],
                                                 query.get("category", [None])[0])
                    query_text = query.get("q", [""])[0].lower()
                    if query_text:
                        tickets = [t for t in tickets if query_text in
                                   f"{t.subject} {t.body} {t.customer_email}".lower()]
                    offset = max(int(query.get("offset", ["0"])[0]), 0)
                    limit = min(max(int(query.get("limit", ["100"])[0]), 1), 500)
                    self._json(200, [_ticket_view(t) for t in tickets[offset:offset + limit]])
                elif parsed.path.startswith("/api/tickets/") and parsed.path.endswith("/similar"):
                    ticket = store.get_ticket(parsed.path.split("/")[-2])
                    self._json(200, [h.to_dict() for h in
                                     find_similar(ticket, store.list_tickets())])
                elif parsed.path.startswith("/api/tickets/") and parsed.path.endswith("/deflection"):
                    ticket = store.get_ticket(parsed.path.split("/")[-2])
                    self._json(200, deflection_decision(ticket, store.knowledge_base()))
                elif parsed.path.startswith("/api/tickets/"):
                    self._json(200, _ticket_view(
                        store.get_ticket(parsed.path.split("/")[-1])))
                elif parsed.path == "/api/kb/search":
                    hits = store.knowledge_base().search(
                        query.get("q", [""])[0],
                        top_k=int(query.get("top_k", ["3"])[0]),
                        category=query.get("category", [None])[0])
                    self._json(200, [h.to_dict() for h in hits])
                elif parsed.path == "/api/analytics":
                    self._json(200, dashboard(store.list_tickets()))
                else:
                    self._json(404, {"error": f"no route for GET {parsed.path}"})
            except (SupportAgentError, ValueError, TypeError) as exc:
                status = exc.status if isinstance(exc, SupportAgentError) else 422
                self._json(status, {"error": str(exc)})
            except Exception:
                logger.exception("unhandled API error")
                self._json(500, {"error": "internal server error"})

        def do_POST(self):  # noqa: N802
            try:
                if not self._authorised(urlparse(self.path).path):
                    return self._json(401, {"error": "missing or invalid X-API-Key"})
                path = urlparse(self.path).path
                body = self._body()
                if path == "/api/tickets":
                    managed = _SERVER_MANAGED & set(body)
                    if managed:
                        raise ValidationError(
                            f"server-managed fields cannot be set: {sorted(managed)}")
                    ticket = Ticket.from_dict(body)
                    triage = triage_ticket(ticket)
                    apply_escalation(ticket, evaluate_escalation(ticket))
                    store.add_ticket(ticket)
                    view = _ticket_view(ticket)
                    view["triage"] = triage.to_dict()
                    self._json(201, view)
                elif path.startswith("/api/tickets/") and path.endswith("/route"):
                    ticket = store.get_ticket(path.split("/")[-2])
                    raw_agents = body.get("agents") or []
                    if not isinstance(raw_agents, list) or not all(
                            isinstance(a, dict) for a in raw_agents):
                        raise ValidationError("'agents' must be a list of objects")
                    agents = []
                    for a in raw_agents:
                        unknown = set(a) - {"name", "skills", "capacity",
                                            "open_tickets", "tiers"}
                        if unknown:
                            raise ValidationError(f"unknown agent fields: {sorted(unknown)}")
                        agents.append(Agent(**a))
                    decision = assign_ticket(ticket, agents)
                    if decision.assignee:
                        store.update_ticket(ticket)
                    result = decision.to_dict()
                    result["queue_load"] = queue_load(store.list_tickets())
                    self._json(200, result)
                elif path.startswith("/api/tickets/") and path.endswith("/reply"):
                    ticket = store.get_ticket(path.split("/")[-2])
                    reply = suggest_reply(ticket, store.knowledge_base(),
                                          body.get("agent_name", "Support Team"))
                    self._json(200, reply.to_dict())
                elif path.startswith("/api/tickets/") and path.endswith("/status"):
                    ticket = store.get_ticket(path.split("/")[-2])
                    new_status = body.get("status", "")
                    if new_status not in STATUSES:
                        raise ValidationError(f"status must be one of {STATUSES}")
                    allowed = {"open": {"pending", "escalated", "resolved", "closed"},
                               "pending": {"open", "escalated", "resolved", "closed"},
                               "escalated": {"open", "pending", "resolved", "closed"},
                               "resolved": {"open", "closed"},
                               "closed": {"open"}}
                    if new_status != ticket.status \
                            and new_status not in allowed.get(ticket.status, set()):
                        raise ValidationError(
                            f"cannot move ticket from {ticket.status} to {new_status}")
                    ticket.status = new_status
                    now = datetime.now(timezone.utc).isoformat()
                    if new_status in ("resolved", "closed"):
                        ticket.resolved_at = ticket.resolved_at or now
                    elif new_status == "open":
                        ticket.resolved_at = ""  # reopened
                    if new_status != "open" and not ticket.first_response_at:
                        ticket.first_response_at = now
                    ticket.record("status_changed", new_status)
                    self._json(200, _ticket_view(store.update_ticket(ticket)))
                elif path == "/api/triage":
                    result = triage_text(body.get("subject", ""), body.get("body", ""),
                                         body.get("customer_tier", "free"))
                    self._json(200, result.to_dict())
                elif path == "/api/kb/articles":
                    if "id" in body:
                        raise ValidationError("server-managed field cannot be set: ['id']")
                    self._json(201, store.add_article(Article.from_dict(body)).to_dict())
                else:
                    self._json(404, {"error": f"no route for POST {path}"})
            except SupportAgentError as exc:
                self._json(exc.status, {"error": str(exc)})
            except (ValueError, TypeError) as exc:
                self._json(422, {"error": str(exc)})
            except Exception:
                logger.exception("unhandled API error")
                self._json(500, {"error": "internal server error"})

    return Handler


def create_server(config: Config | None = None, store: Store | None = None,
                  seed_demo: bool = False) -> ThreadingHTTPServer:
    config = config or Config.from_env()
    store = store or Store(config.database_path)
    if seed_demo and not store.list_tickets():
        for article in demo_articles():
            store.add_article(article)
        for ticket in demo_tickets():
            triage_ticket(ticket)
            apply_escalation(ticket, evaluate_escalation(ticket))
            store.add_ticket(ticket)
    return ThreadingHTTPServer((config.host, config.port), make_handler(store, config.api_key))


def serve(config: Config | None = None, seed_demo: bool = True) -> None:  # pragma: no cover
    config = config or Config.from_env()
    server = create_server(config, seed_demo=seed_demo)
    logger.info("AI Support Agent listening on http://%s:%s", config.host, config.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
