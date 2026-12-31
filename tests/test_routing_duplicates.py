import unittest

from ai_support_agent.demo_data import demo_articles
from ai_support_agent.duplicates import deflection_decision, find_similar
from ai_support_agent.errors import ValidationError
from ai_support_agent.knowledge import KnowledgeBase
from ai_support_agent.models import Ticket
from ai_support_agent.routing import Agent, assign_ticket, queue_load, route_ticket


def ticket(**overrides):
    data = {"subject": "Refund", "body": "charged twice invoice refund",
            "customer_email": "u@example.com", "category": "billing"}
    data.update(overrides)
    return Ticket(**data)


class TestRouting(unittest.TestCase):
    def test_routes_to_specialist_with_lowest_load(self):
        agents = [Agent("Busy Bea", ("billing",), capacity=10, open_tickets=8),
                  Agent("Free Fred", ("billing",), capacity=10, open_tickets=1),
                  Agent("Tech Tara", ("technical",), capacity=10, open_tickets=0)]
        decision = route_ticket(ticket(), agents)
        self.assertEqual(decision.assignee, "Free Fred")

    def test_capacity_is_never_exceeded(self):
        agents = [Agent("Full Fran", ("billing",), capacity=5, open_tickets=5)]
        self.assertIsNone(route_ticket(ticket(priority="urgent"), agents).assignee)

    def test_generalist_fallback(self):
        agents = [Agent("Gen Gina", ("general",), capacity=10)]
        decision = route_ticket(ticket(category="shipping"), agents)
        self.assertEqual(decision.assignee, "Gen Gina")

    def test_assign_updates_ticket_and_load(self):
        agents = [Agent("Free Fred", ("billing",), capacity=10)]
        item = ticket()
        assign_ticket(item, agents)
        self.assertEqual(item.assignee, "Free Fred")
        self.assertEqual(agents[0].open_tickets, 1)
        self.assertEqual(queue_load([item])["Free Fred"]["open"], 1)

    def test_invalid_agent_rejected(self):
        with self.assertRaises(ValidationError):
            Agent("X", ("wizardry",))


class TestDuplicatesAndDeflection(unittest.TestCase):
    def test_similar_tickets_detected(self):
        first = ticket()
        duplicate = ticket(customer_email="v@example.com",
                           subject="Refund duplicate charge",
                           body="charged twice on invoice, refund please")
        unrelated = ticket(subject="Password", body="forgot password login reset",
                           category="account")
        similar = find_similar(first, [first, duplicate, unrelated])
        self.assertEqual([s.ticket_id for s in similar], [duplicate.id])

    def test_deflection_allows_confident_billing_answer(self):
        decision = deflection_decision(ticket(), KnowledgeBase(demo_articles()))
        self.assertTrue(decision["auto_resolvable"])
        self.assertIn("refund", decision["suggested_reply"].lower())

    def test_deflection_blocks_urgent_and_enterprise(self):
        kb = KnowledgeBase(demo_articles())
        urgent = deflection_decision(ticket(priority="urgent"), kb)
        enterprise = deflection_decision(ticket(customer_tier="enterprise"), kb)
        self.assertFalse(urgent["auto_resolvable"])
        self.assertFalse(enterprise["auto_resolvable"])


if __name__ == "__main__":
    unittest.main()
