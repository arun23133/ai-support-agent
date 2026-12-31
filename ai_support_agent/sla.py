"""SLA policies, deadlines, breach detection and compliance reporting."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .errors import ValidationError
from .models import Ticket

# priority -> (first-response hours, resolution hours)
SLA_POLICY: dict[str, tuple[float, float]] = {
    "urgent": (1, 4),
    "high": (4, 24),
    "normal": (8, 72),
    "low": (24, 168),
}
_TIER_MULTIPLIER = {"enterprise": 0.5, "pro": 0.75, "free": 1.0}


@dataclass
class SLAStatus:
    ticket_id: str
    first_response_due: str
    resolution_due: str
    first_response_breached: bool
    resolution_breached: bool
    at_risk: bool
    hours_remaining: float

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def sla_deadlines(ticket: Ticket) -> tuple[datetime, datetime]:
    if ticket.priority not in SLA_POLICY:
        raise ValidationError(f"no SLA policy for priority {ticket.priority!r}")
    first_hours, resolution_hours = SLA_POLICY[ticket.priority]
    multiplier = _TIER_MULTIPLIER.get(ticket.customer_tier, 1.0)
    created = ticket.created_dt
    return (created + timedelta(hours=first_hours * multiplier),
            created + timedelta(hours=resolution_hours * multiplier))


def sla_status(ticket: Ticket, now: datetime | None = None) -> SLAStatus:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    first_due, resolution_due = sla_deadlines(ticket)
    responded = bool(ticket.first_response_at)
    resolved = bool(ticket.resolved_at)
    first_breached = (ticket.parse_dt(ticket.first_response_at) > first_due
                      if responded else now > first_due)
    resolution_breached = (ticket.parse_dt(ticket.resolved_at) > resolution_due
                           if resolved else now > resolution_due)
    remaining = (resolution_due - now).total_seconds() / 3600
    window = (resolution_due - ticket.created_dt).total_seconds() / 3600
    at_risk = bool(ticket.is_open and not resolution_breached
                   and window > 0 and remaining / window < 0.25)
    return SLAStatus(ticket.id, first_due.isoformat(), resolution_due.isoformat(),
                     bool(first_breached), bool(resolution_breached), at_risk,
                     round(remaining, 2))


def compliance_report(tickets: list[Ticket], now: datetime | None = None) -> dict:
    if not tickets:
        return {"tickets": 0, "first_response_compliance": 1.0,
                "resolution_compliance": 1.0, "breached": [], "at_risk": []}
    statuses = [sla_status(t, now) for t in tickets]
    first_ok = sum(1 for s in statuses if not s.first_response_breached)
    resolution_ok = sum(1 for s in statuses if not s.resolution_breached)
    return {
        "tickets": len(tickets),
        "first_response_compliance": round(first_ok / len(tickets), 4),
        "resolution_compliance": round(resolution_ok / len(tickets), 4),
        "breached": [s.ticket_id for s in statuses if s.resolution_breached],
        "at_risk": [s.ticket_id for s in statuses if s.at_risk],
    }
