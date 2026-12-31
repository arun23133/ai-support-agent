"""Ticket triage: category detection and priority assignment."""
from __future__ import annotations

from dataclasses import dataclass, field

from .errors import ValidationError
from .models import Ticket
from .sentiment import SentimentResult, analyse_sentiment

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "billing": ("invoice", "charged", "charge", "refund", "payment", "billing",
                "subscription", "price", "receipt", "card declined"),
    "technical": ("error", "bug", "crash", "not working", "broken", "api",
                  "timeout", "500", "fails", "failing", "integration", "webhook"),
    "account": ("password", "login", "log in", "sign in", "account", "locked",
                "two-factor", "2fa", "delete my", "email change"),
    "shipping": ("delivery", "shipped", "tracking", "package", "arrive",
                 "courier", "address change", "parcel"),
}
_URGENT_PHRASES = ("urgent", "asap", "immediately", "production is down",
                   "site is down", "outage", "cannot access", "can't access",
                   "losing money", "security breach", "data loss")
_HIGH_PHRASES = ("not working", "broken", "blocked", "error", "failed",
                 "locked out", "charged twice")


@dataclass
class TriageResult:
    category: str
    priority: str
    sentiment: SentimentResult
    reasons: list[str] = field(default_factory=list)
    suggested_queue: str = "general"

    def to_dict(self) -> dict:
        return {
            "category": self.category, "priority": self.priority,
            "sentiment": self.sentiment.to_dict(), "reasons": self.reasons,
            "suggested_queue": self.suggested_queue,
        }


def detect_category(text: str) -> tuple[str, list[str]]:
    if not isinstance(text, str):
        raise ValidationError("text must be a string")
    lowered = text.lower()
    scores = {category: [kw for kw in keywords if kw in lowered]
              for category, keywords in _CATEGORY_KEYWORDS.items()}
    best = max(scores, key=lambda c: len(scores[c]))
    if not scores[best]:
        return "general", []
    return best, scores[best]


def triage_ticket(ticket: Ticket) -> TriageResult:
    """Classify a ticket and stamp category/priority onto it."""
    text = f"{ticket.subject}\n{ticket.body}"
    lowered = text.lower()
    category, matched = detect_category(text)
    sentiment = analyse_sentiment(text)
    reasons: list[str] = []
    if matched:
        reasons.append(f"category keywords matched: {matched}")

    priority = "normal"
    urgent_hits = [p for p in _URGENT_PHRASES if p in lowered]
    high_hits = [p for p in _HIGH_PHRASES if p in lowered]
    if urgent_hits:
        priority = "urgent"
        reasons.append(f"urgency phrases: {urgent_hits}")
    elif high_hits:
        priority = "high"
        reasons.append(f"impact phrases: {high_hits}")

    # Enterprise customers and very unhappy customers move up one level.
    order = ["low", "normal", "high", "urgent"]
    if ticket.customer_tier == "enterprise" and priority != "urgent":
        priority = order[order.index(priority) + 1]
        reasons.append("enterprise tier bump")
    if sentiment.score <= -0.5 and priority in ("low", "normal"):
        priority = "high"
        reasons.append(f"strong negative sentiment ({sentiment.score})")

    ticket.category = category
    ticket.priority = priority
    ticket.record("triaged", f"{category}/{priority}")
    return TriageResult(category, priority, sentiment, reasons,
                        suggested_queue=f"{category}-support")


def triage_text(subject: str, body: str, customer_tier: str = "free") -> TriageResult:
    if not isinstance(subject, str) or not isinstance(body, str) \
            or not subject.strip() or not body.strip():
        raise ValidationError("subject and body are required")
    probe = Ticket(subject=subject, body=body,
                   customer_email="triage@example.com", customer_tier=customer_tier)
    return triage_ticket(probe)
