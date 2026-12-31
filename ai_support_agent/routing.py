"""Agent routing: skill-based assignment with capacity-aware load balancing."""
from __future__ import annotations

from dataclasses import dataclass, field

from .errors import ValidationError
from .models import CATEGORIES, TIERS, Ticket

_PRIORITY_WEIGHT = {"urgent": 4, "high": 3, "normal": 2, "low": 1}


@dataclass
class Agent:
    name: str
    skills: tuple[str, ...] = ("general",)
    capacity: int = 10          # max concurrent open tickets
    open_tickets: int = 0
    tiers: tuple[str, ...] = ("free", "pro", "enterprise")

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValidationError("agent name is required")
        for field_name, allowed in (("skills", CATEGORIES), ("tiers", TIERS)):
            value = getattr(self, field_name)
            if isinstance(value, str) or not isinstance(value, (list, tuple)) \
                    or not all(isinstance(v, str) for v in value):
                raise ValidationError(f"{field_name} must be a list of strings")
            unknown = set(value) - set(allowed)
            if unknown:
                raise ValidationError(f"unknown agent {field_name}: {sorted(unknown)}")
            setattr(self, field_name, tuple(value))
        if isinstance(self.capacity, bool) or not isinstance(self.capacity, int) \
                or self.capacity < 1:
            raise ValidationError("agent capacity must be a positive integer")
        if isinstance(self.open_tickets, bool) or not isinstance(self.open_tickets, int) \
                or self.open_tickets < 0:
            raise ValidationError("open_tickets must be a non-negative integer")

    @property
    def utilisation(self) -> float:
        return self.open_tickets / self.capacity

    @property
    def has_capacity(self) -> bool:
        return self.open_tickets < self.capacity


@dataclass
class RoutingDecision:
    ticket_id: str
    assignee: str | None
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"ticket_id": self.ticket_id, "assignee": self.assignee,
                "reasons": self.reasons}


def route_ticket(ticket: Ticket, agents: list[Agent]) -> RoutingDecision:
    """Pick the least-loaded qualified agent; never overload anyone.

    Ranking: exact category skill first, then tier coverage, then lowest
    utilisation. Urgent tickets may use the last capacity slot; others
    leave headroom so urgent work always has somewhere to land.
    """
    if not agents:
        return RoutingDecision(ticket.id, None, ["no agents configured"])
    reasons: list[str] = []
    qualified = [a for a in agents if ticket.category in a.skills]
    if not qualified:
        qualified = [a for a in agents if "general" in a.skills]
        reasons.append(f"no {ticket.category} specialist; falling back to generalists")
    if not qualified:
        return RoutingDecision(ticket.id, None,
                               reasons + ["no qualified agent for this category"])
    tier_ok = [a for a in qualified if ticket.customer_tier in a.tiers]
    if tier_ok:
        qualified = tier_ok
    else:
        reasons.append(f"no agent covers tier {ticket.customer_tier}; ignoring tier")

    def available(agent: Agent) -> bool:
        if ticket.priority == "urgent":
            return agent.has_capacity
        return agent.open_tickets < agent.capacity - 1 or agent.capacity == 1 and agent.has_capacity

    candidates = [a for a in qualified if available(a)]
    if not candidates:
        return RoutingDecision(ticket.id, None,
                               reasons + ["all qualified agents are at capacity"])
    chosen = min(candidates, key=lambda a: (a.utilisation, a.open_tickets, a.name))
    reasons.append(
        f"{chosen.name}: skill={ticket.category}, "
        f"load {chosen.open_tickets}/{chosen.capacity} "
        f"({chosen.utilisation:.0%} utilised)")
    return RoutingDecision(ticket.id, chosen.name, reasons)


def assign_ticket(ticket: Ticket, agents: list[Agent]) -> RoutingDecision:
    decision = route_ticket(ticket, agents)
    if decision.assignee:
        ticket.assignee = decision.assignee
        ticket.record("assigned", decision.assignee)
        for agent in agents:
            if agent.name == decision.assignee:
                agent.open_tickets += 1
    return decision


def queue_load(tickets: list[Ticket]) -> dict:
    """Weighted open-queue load per assignee (urgent work weighs more)."""
    load: dict[str, dict] = {}
    for ticket in tickets:
        if not ticket.is_open:
            continue
        entry = load.setdefault(ticket.assignee or "unassigned",
                                {"open": 0, "weighted_load": 0})
        entry["open"] += 1
        entry["weighted_load"] += _PRIORITY_WEIGHT.get(ticket.priority, 2)
    return load
