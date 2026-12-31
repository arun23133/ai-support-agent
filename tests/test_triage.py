import unittest

from ai_support_agent.errors import ValidationError
from ai_support_agent.models import Ticket
from ai_support_agent.sentiment import analyse_sentiment
from ai_support_agent.triage import detect_category, triage_text, triage_ticket


def make_ticket(**overrides):
    data = {"subject": "Help", "body": "Something happened",
            "customer_email": "user@example.com"}
    data.update(overrides)
    return Ticket(**data)


class TestTicketValidation(unittest.TestCase):
    def test_valid_ticket_defaults(self):
        ticket = make_ticket()
        self.assertEqual((ticket.status, ticket.priority), ("open", "normal"))
        self.assertTrue(ticket.is_open)

    def test_invalid_email_rejected(self):
        with self.assertRaises(ValidationError):
            make_ticket(customer_email="nope")

    def test_invalid_priority_rejected(self):
        with self.assertRaises(ValidationError):
            make_ticket(priority="critical")

    def test_empty_subject_rejected(self):
        with self.assertRaises(ValidationError):
            make_ticket(subject=" ")

    def test_unknown_field_rejected(self):
        with self.assertRaises(ValidationError):
            Ticket.from_dict({"subject": "s", "body": "b",
                              "customer_email": "a@b.example", "zzz": 1})


class TestSentiment(unittest.TestCase):
    def test_positive_text(self):
        result = analyse_sentiment("Great, excellent and helpful, thank you!")
        self.assertEqual(result.label, "positive")
        self.assertGreater(result.score, 0.15)

    def test_negative_text(self):
        result = analyse_sentiment("This is terrible, broken and frustrating")
        self.assertEqual(result.label, "negative")
        self.assertLess(result.score, -0.15)

    def test_neutral_text(self):
        self.assertEqual(analyse_sentiment("The meeting is at noon").label, "neutral")

    def test_negation_flips_polarity(self):
        self.assertLess(analyse_sentiment("this is not good").score, 0)

    def test_score_is_bounded(self):
        result = analyse_sentiment(" ".join(["furious"] * 50))
        self.assertGreaterEqual(result.score, -1.0)


class TestTriage(unittest.TestCase):
    def test_billing_category(self):
        result = triage_text("Charged twice", "I need a refund for this invoice payment")
        self.assertEqual(result.category, "billing")

    def test_technical_category(self):
        result = triage_text("API error", "The webhook integration keeps failing with a 500 error")
        self.assertEqual(result.category, "technical")

    def test_account_category(self):
        result = triage_text("Locked out", "I forgot my password and cannot log in")
        self.assertEqual(result.category, "account")

    def test_shipping_category(self):
        result = triage_text("Late parcel", "Tracking shows my delivery package has not arrived")
        self.assertEqual(result.category, "shipping")

    def test_general_fallback(self):
        category, matched = detect_category("hello there friend")
        self.assertEqual((category, matched), ("general", []))

    def test_urgent_language_sets_urgent(self):
        result = triage_text("URGENT", "Production is down, we are losing money, help immediately")
        self.assertEqual(result.priority, "urgent")

    def test_enterprise_tier_bumps_priority(self):
        free = triage_text("Question", "How do exports work?", "free")
        enterprise = triage_text("Question", "How do exports work?", "enterprise")
        order = ["low", "normal", "high", "urgent"]
        self.assertGreater(order.index(enterprise.priority), order.index(free.priority))

    def test_angry_customer_bumped_to_high(self):
        result = triage_text("Awful", "This is terrible, useless and frustrating, worst ever")
        self.assertIn(result.priority, ("high", "urgent"))

    def test_triage_stamps_ticket_and_history(self):
        ticket = make_ticket(subject="Refund please",
                             body="Duplicate charge on my invoice")
        triage_ticket(ticket)
        self.assertEqual(ticket.category, "billing")
        self.assertTrue(any(h["event"] == "triaged" for h in ticket.history))

    def test_empty_triage_text_rejected(self):
        with self.assertRaises(ValidationError):
            triage_text("", "")


if __name__ == "__main__":
    unittest.main()
