"""Regression tests from the QA audit (agency sign-off pass)."""
import json, os, threading, unittest, urllib.request, urllib.error
from unittest import mock
from ai_support_agent import Article, KnowledgeBase, Ticket, ValidationError
from ai_support_agent.api import DEMO_HTML, create_server
from ai_support_agent.config import Config
from ai_support_agent.duplicates import deflection_decision
from ai_support_agent.replies import suggest_reply
from ai_support_agent.routing import Agent
from ai_support_agent.sla import sla_status
from ai_support_agent.store import Store
from ai_support_agent.demo_data import demo_articles

def ticket(**kw):
    base = dict(subject="Charged twice", body="refund please",
                customer_email="a@b.example")
    base.update(kw); return Ticket(**base)

class ModelTests(unittest.TestCase):
    def test_non_string_subject(self):
        with self.assertRaises(ValidationError): ticket(subject=123)
    def test_article_unknown_field(self):
        with self.assertRaises(ValidationError):
            Article.from_dict({"title": "t", "body": "b", "zzz": 1})
    def test_tags_string_rejected(self):
        with self.assertRaises(ValidationError):
            Article(title="t", body="b", tags="refund")
    def test_naive_timestamps_sla_no_crash(self):
        t = ticket(created_at="2026-01-01T09:00:00",
                   first_response_at="2026-01-01T10:00:00")
        self.assertFalse(sla_status(t).first_response_breached)
    def test_reply_cites_only_quoted_article(self):
        reply = suggest_reply(ticket(), KnowledgeBase(demo_articles()))
        self.assertLessEqual(len(reply.cited_article_ids), 1)
    def test_whitespace_customer_name(self):
        reply = suggest_reply(ticket(customer_name="   "),
                              KnowledgeBase(demo_articles()))
        self.assertTrue(reply.body.startswith("Hi there,"))
    def test_deflection_closed_ticket_blocked(self):
        result = deflection_decision(ticket(status="closed"),
                                     KnowledgeBase(demo_articles()))
        self.assertFalse(result["auto_resolvable"])
    def test_agent_validation(self):
        with self.assertRaises(ValidationError): Agent("a", skills="billing")
        with self.assertRaises(ValidationError): Agent("a", tiers=("vip",))
        with self.assertRaises(ValidationError): Agent("a", capacity=True)
    def test_kb_search_validation(self):
        kb = KnowledgeBase(demo_articles())
        with self.assertRaises(ValidationError): kb.search("refund", top_k=0)
        with self.assertRaises(ValidationError): kb.search("refund", category="nope")

class ConfigTests(unittest.TestCase):
    def test_env_api_key(self):
        with mock.patch.dict(os.environ, {"SUPPORT_AGENT_API_KEY": "s3cret"}):
            self.assertEqual(Config.from_env().api_key, "s3cret")
    def test_invalid_log_level(self):
        with self.assertRaises(ValueError): Config(log_level="LOUD")

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.server = create_server(Config(port=0, api_key="key123"), store=Store())
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
    def tearDown(self): self.server.shutdown(); self.server.server_close()
    def req(self, path, method="GET", body=None, key="key123"):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
            method=method, headers={"Content-Type": "application/json", "X-API-Key": key})
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")
    def test_auth_and_server_managed(self):
        self.assertEqual(self.req("/api/tickets", key="no")[0], 401)
        status, _ = self.req("/api/tickets", "POST",
            {"subject": "s", "body": "b", "customer_email": "a@b.example",
             "status": "resolved"})
        self.assertEqual(status, 422)
    def test_bad_agent_payload_422_not_drop(self):
        _, created = self.req("/api/tickets", "POST",
            {"subject": "s", "body": "b", "customer_email": "a@b.example"})
        status, _ = self.req(f"/api/tickets/{created['id']}/route", "POST",
                             {"agents": ["nope"]})
        self.assertEqual(status, 422)
    def test_status_reopen_clears_resolved(self):
        _, created = self.req("/api/tickets", "POST",
            {"subject": "s", "body": "b", "customer_email": "a@b.example"})
        tid = created["id"]
        _, resolved = self.req(f"/api/tickets/{tid}/status", "POST", {"status": "resolved"})
        self.assertTrue(resolved["resolved_at"])
        _, reopened = self.req(f"/api/tickets/{tid}/status", "POST", {"status": "open"})
        self.assertEqual(reopened["resolved_at"], "")
    def test_dashboard_escapes_html(self):
        self.assertIn("esc(t.subject)", DEMO_HTML)

if __name__ == "__main__":
    unittest.main()
