"""Clearly-labelled demo data (fictional customers and help articles)."""
from __future__ import annotations

from .models import Article, Ticket

DEMO_ARTICLES: list[dict] = [
    {"title": "Resetting your password", "category": "account",
     "tags": ["password", "login", "locked"],
     "body": "If you are locked out or forgot your password, use the "
             "'Forgot password' link on the sign-in page. We email you a "
             "reset link that expires after 30 minutes. If the email does "
             "not arrive, check spam and confirm you used the account email."},
    {"title": "Refunds and duplicate charges", "category": "billing",
     "tags": ["refund", "charged twice", "invoice"],
     "body": "Duplicate charges are refunded automatically within 5-10 "
             "business days. To request a refund for a subscription payment, "
             "reply with your invoice number and we will process it to the "
             "original card. You will receive a confirmation email."},
    {"title": "Fixing API timeout errors", "category": "technical",
     "tags": ["api", "timeout", "500", "webhook"],
     "body": "API timeouts usually mean a webhook endpoint is slow to "
             "respond. Check that your endpoint returns HTTP 200 within 5 "
             "seconds, retry with exponential backoff, and verify your API "
             "key has not expired in Settings > Developers."},
    {"title": "Tracking your delivery", "category": "shipping",
     "tags": ["delivery", "tracking", "package"],
     "body": "Once your order ships you receive a tracking link by email. "
             "Tracking updates can lag the courier by up to 24 hours. If "
             "your package has not arrived within the delivery window, "
             "reply with your order number and we will investigate."},
]

DEMO_TICKETS: list[dict] = [
    {"subject": "Charged twice for my subscription",
     "body": "I was charged twice this month and need a refund for the "
             "duplicate invoice payment please.",
     "customer_email": "demo.customer1@example.com", "customer_name": "Demo Customer One",
     "customer_tier": "pro"},
    {"subject": "URGENT: production API is down",
     "body": "Our production integration is failing with timeout errors and "
             "we are losing money. This is urgent, please help immediately.",
     "customer_email": "demo.customer2@example.com", "customer_name": "Demo Customer Two",
     "customer_tier": "enterprise"},
    {"subject": "Locked out of my account",
     "body": "I forgot my password and the reset login email never arrives. "
             "I am locked out of my account.",
     "customer_email": "demo.customer3@example.com", "customer_name": "Demo Customer Three"},
    {"subject": "Where is my package?",
     "body": "The tracking page has not updated and my delivery is late. "
             "When will my package arrive?",
     "customer_email": "demo.customer4@example.com", "customer_name": "Demo Customer Four"},
]


def demo_articles() -> list[Article]:
    return [Article.from_dict(dict(item)) for item in DEMO_ARTICLES]


def demo_tickets() -> list[Ticket]:
    return [Ticket.from_dict(dict(item)) for item in DEMO_TICKETS]
