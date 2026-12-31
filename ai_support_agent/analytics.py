"""Agent and queue analytics computed from tickets."""
from __future__ import annotations

from collections import Counter
from datetime import datetime

from .models import Ticket
from .sentiment import analyse_sentiment
from .sla import compliance_report


def _hours_between(start_iso: str, end_iso: str) -> float | None:
    if not start_iso or not end_iso:
        return None
    start = Ticket.parse_dt(start_iso)
    end = Ticket.parse_dt(end_iso)
    return (end - start).total_seconds() / 3600


def dashboard(tickets: list[Ticket]) -> dict:
    total = len(tickets)
    response_hours = [h for t in tickets
                      if (h := _hours_between(t.created_at, t.first_response_at)) is not None]
    resolution_hours = [h for t in tickets
                        if (h := _hours_between(t.created_at, t.resolved_at)) is not None]
    sentiments = Counter(
        analyse_sentiment(f"{t.subject} {t.body}").label for t in tickets)
    workload = Counter(t.assignee or "unassigned" for t in tickets if t.is_open)
    return {
        "total_tickets": total,
        "open_tickets": sum(1 for t in tickets if t.is_open),
        "by_category": dict(Counter(t.category for t in tickets)),
        "by_priority": dict(Counter(t.priority for t in tickets)),
        "by_status": dict(Counter(t.status for t in tickets)),
        "by_tier": dict(Counter(t.customer_tier for t in tickets)),
        "sentiment_distribution": {label: sentiments.get(label, 0)
                                   for label in ("positive", "neutral", "negative")},
        "avg_first_response_hours": (round(sum(response_hours) / len(response_hours), 2)
                                     if response_hours else None),
        "avg_resolution_hours": (round(sum(resolution_hours) / len(resolution_hours), 2)
                                 if resolution_hours else None),
        "agent_workload_open": dict(workload),
        "sla": compliance_report(tickets),
    }
