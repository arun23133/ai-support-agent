import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_support_agent.analytics import dashboard
from ai_support_agent.api import create_server
from ai_support_agent.config import Config
from ai_support_agent.demo_data import demo_articles, demo_tickets
from ai_support_agent.errors import NotFoundError
from ai_support_agent.escalation import apply_escalation, evaluate_escalation
from ai_support_agent.models import Ticket
from ai_support_agent.sla import compliance_report, sla_deadlines, sla_status
from ai_support_agent.store import Store
from ai_support_agent.triage import triage_ticket

NOW = datetime(2027, 1, 4, 12, 0, tzinfo=timezone.utc)


def make_ticket(**overrides):
    data = {"subject": "Help", "body": "Something happened",
            "customer_email": "user@example.com",
            "created_at": NOW.isoformat()}
    data.update(overrides)
    return Ticket(**data)


class TestSLA(unittest.TestCase):
    def test_urgent_deadlines_are_tightest(self):
        urgent_first, urgent_resolution = sla_deadlines(make_ticket(priority="urgent"))
        low_first, low_resolution = sla_deadlines(make_ticket(priority="low"))
        self.assertLess(urgent_first, low_first)
        self.assertEqual((urgent_resolution - NOW), timedelta(hours=4))

    def test_enterprise_tier_halves_sla_window(self):
        _, free = sla_deadlines(make_ticket(priority="high"))
        _, enterprise = sla_deadlines(
            make_ticket(priority="high", customer_tier="enterprise"))
        self.assertEqual(enterprise - NOW, (free - NOW) / 2)

    def test_breach_detection(self):
        ticket = make_ticket(priority="urgent")
        status = sla_status(ticket, now=NOW + timedelta(hours=5))
        self.assertTrue(status.resolution_breached)
        self.assertTrue(status.first_response_breached)

    def test_at_risk_near_deadline(self):
        ticket = make_ticket(priority="high")  # 24h resolution window
        status = sla_status(ticket, now=NOW + timedelta(hours=20))
        self.assertTrue(status.at_risk)
        self.assertFalse(status.resolution_breached)

    def test_compliance_report(self):
        ok = make_ticket(priority="normal")
        late = make_ticket(priority="urgent", customer_email="late@example.com")
        report = compliance_report([ok, late], now=NOW + timedelta(hours=5))
        self.assertEqual(report["tickets"], 2)
        self.assertIn(late.id, report["breached"])
        self.assertEqual(report["resolution_compliance"], 0.5)

    def test_empty_compliance_is_perfect(self):
        self.assertEqual(compliance_report([])["resolution_compliance"], 1.0)


class TestEscalation(unittest.TestCase):
    def test_urgent_goes_to_on_call(self):
        decision = evaluate_escalation(make_ticket(priority="urgent"), now=NOW)
        self.assertEqual((decision.level, decision.queue), (2, "on-call-lead"))

    def test_normal_fresh_ticket_not_escalated(self):
        decision = evaluate_escalation(make_ticket(), now=NOW)
        self.assertFalse(decision.escalate)

    def test_sla_breach_escalates(self):
        ticket = make_ticket(priority="high")
        decision = evaluate_escalation(ticket, now=NOW + timedelta(hours=30))
        self.assertEqual(decision.level, 2)
        self.assertTrue(any("SLA" in r for r in decision.reasons))

    def test_repeat_contact_escalates(self):
        decision = evaluate_escalation(make_ticket(), now=NOW,
                                       repeat_contact_count=3)
        self.assertEqual(decision.level, 1)

    def test_resolved_ticket_never_escalates(self):
        decision = evaluate_escalation(
            make_ticket(priority="urgent", status="resolved"), now=NOW)
        self.assertFalse(decision.escalate)

    def test_apply_escalation_updates_ticket(self):
        ticket = make_ticket(priority="urgent")
        apply_escalation(ticket, evaluate_escalation(ticket, now=NOW))
        self.assertEqual(ticket.status, "escalated")
        self.assertEqual(ticket.assignee, "on-call-lead")


class TestStoreAnalytics(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        for article in demo_articles():
            self.store.add_article(article)

    def tearDown(self):
        self.store.close()

    def test_ticket_crud_and_filters(self):
        ticket = make_ticket(category="billing")
        self.store.add_ticket(ticket)
        self.assertEqual(self.store.get_ticket(ticket.id).id, ticket.id)
        self.assertEqual(len(self.store.list_tickets(category="billing")), 1)
        self.assertEqual(len(self.store.list_tickets(category="technical")), 0)
        self.store.delete_ticket(ticket.id)
        with self.assertRaises(NotFoundError):
            self.store.get_ticket(ticket.id)

    def test_knowledge_base_from_store(self):
        hits = self.store.knowledge_base().search("refund duplicate charge")
        self.assertTrue(hits)

    def test_json_round_trip(self):
        self.store.add_ticket(make_ticket())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.json"
            self.store.export_json(path)
            other = Store(":memory:")
            counts = other.import_json(path)
            self.assertEqual(counts["tickets"], 1)
            self.assertEqual(counts["articles"], 4)
            other.close()

    def test_dashboard_values(self):
        tickets = demo_tickets()
        for ticket in tickets:
            triage_ticket(ticket)
        result = dashboard(tickets)
        self.assertEqual(result["total_tickets"], 4)
        self.assertEqual(result["by_category"]["billing"], 1)
        self.assertEqual(result["by_priority"]["urgent"], 1)
        self.assertIn("sla", result)


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = Store(":memory:")
        cls.server = create_server(Config(host="127.0.0.1", port=0),
                                   store=cls.store, seed_demo=True)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.store.close()

    def request(self, path, payload=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        if payload is None:
            try:
                with urllib.request.urlopen(url, timeout=5) as response:
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_health(self):
        status, body = self.request("/health")
        self.assertEqual((status, body["status"]), (200, "ok"))

    def test_seeded_tickets_are_triaged(self):
        status, body = self.request("/api/tickets")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body), 4)
        self.assertTrue(any(t["priority"] == "urgent" for t in body))
        self.assertIn("sla", body[0])

    def test_create_ticket_auto_triages_and_escalates(self):
        status, body = self.request("/api/tickets", {
            "subject": "URGENT outage", "body": "Production is down, urgent help",
            "customer_email": "ops@example.com", "customer_tier": "enterprise"})
        self.assertEqual(status, 201)
        self.assertEqual(body["priority"], "urgent")
        self.assertEqual(body["status"], "escalated")

    def test_suggested_reply_endpoint(self):
        _, tickets = self.request("/api/tickets?category=billing")
        status, body = self.request(f"/api/tickets/{tickets[0]['id']}/reply", {})
        self.assertEqual(status, 200)
        self.assertIn("refund", body["body"].lower())

    def test_kb_search_endpoint(self):
        status, body = self.request("/api/kb/search?q=password+reset+login")
        self.assertEqual(status, 200)
        self.assertTrue(body)
        self.assertEqual(body[0]["article"]["category"], "account")

    def test_invalid_ticket_422_and_unknown_route_404(self):
        status, _ = self.request("/api/tickets", {"subject": "x", "body": "y",
                                                  "customer_email": "bad"})
        self.assertEqual(status, 422)
        status, _ = self.request("/api/nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
