"""Escalation rules engine.

Rules are evaluated in order and every fired rule is reported, so an
escalation is never a mystery. Level 0 = no escalation, 1 = senior agent,
2 = team lead / on-call.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .models import Ticket
from .sentiment import analyse_sentiment
from .sla import sla_status


@dataclass
class EscalationDecision:
    ticket_id: str
    level: int
    queue: str
    reasons: list[str] = field(default_factory=list)

    @property
    def escalate(self) -> bool:
        return self.level > 0

    def to_dict(self) -> dict:
        return {"ticket_id": self.ticket_id, "level": self.level,
                "escalate": self.escalate, "queue": self.queue,
                "reasons": self.reasons}


def evaluate_escalation(ticket: Ticket, now: datetime | None = None,
                        repeat_contact_count: int = 0) -> EscalationDecision:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if isinstance(repeat_contact_count, bool) \
            or not isinstance(repeat_contact_count, int) or repeat_contact_count < 0:
        raise ValueError("repeat_contact_count must be a non-negative integer")
    reasons: list[str] = []
    level = 0

    def raise_to(new_level: int, reason: str) -> None:
        nonlocal level
        level = max(level, new_level)
        reasons.append(reason)

    if not ticket.is_open:
        return EscalationDecision(ticket.id, 0, "none", ["ticket is not open"])

    if ticket.priority == "urgent":
        raise_to(2, "urgent priority goes to on-call")
    status = sla_status(ticket, now)
    if status.resolution_breached:
        raise_to(2, "resolution SLA breached")
    elif status.at_risk:
        raise_to(1, "resolution SLA at risk (<25% of window left)")
    if status.first_response_breached and not ticket.first_response_at:
        raise_to(1, "first-response SLA breached with no reply yet")

    sentiment = analyse_sentiment(f"{ticket.subject} {ticket.body}")
    if sentiment.score <= -0.75:
        raise_to(1, f"severely negative sentiment ({sentiment.score})")
    if ticket.customer_tier == "enterprise" and ticket.priority in ("high", "urgent"):
        raise_to(1, "enterprise customer with high-impact issue")
    if repeat_contact_count >= 3:
        raise_to(1, f"customer contacted {repeat_contact_count} times about this")

    age_hours = (now - ticket.created_dt).total_seconds() / 3600
    if age_hours > 72 and ticket.priority in ("high", "urgent"):
        raise_to(2, f"high-impact ticket open for {age_hours:.0f}h")

    queue = {0: f"{ticket.category}-support", 1: "senior-support",
             2: "on-call-lead"}[level]
    return EscalationDecision(ticket.id, level, queue, reasons)


def apply_escalation(ticket: Ticket, decision: EscalationDecision) -> Ticket:
    if decision.escalate:
        ticket.status = "escalated"
        ticket.assignee = decision.queue
        ticket.record("escalated", f"level {decision.level}: {'; '.join(decision.reasons)}")
    return ticket
