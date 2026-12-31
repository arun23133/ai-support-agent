"""Domain models: tickets, knowledge-base articles and agents."""
from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .errors import ValidationError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PRIORITIES = ("low", "normal", "high", "urgent")
CATEGORIES = ("billing", "technical", "account", "shipping", "general")
STATUSES = ("open", "pending", "escalated", "resolved", "closed")
TIERS = ("free", "pro", "enterprise")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _require(value: object, name: str) -> None:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValidationError(f"{name} is required")


def _string(value: object, name: str, *, required: bool = False) -> str:
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValidationError(f"{name} must be a {'non-empty ' if required else ''}string")
    return value


@dataclass
class Ticket:
    subject: str
    body: str
    customer_email: str
    customer_name: str = ""
    customer_tier: str = "free"
    category: str = "general"
    priority: str = "normal"
    status: str = "open"
    assignee: str = ""
    channel: str = "email"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: str = field(default_factory=lambda: utcnow().isoformat())
    first_response_at: str = ""
    resolved_at: str = ""
    history: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        for name in ("subject", "body", "customer_email"):
            _string(getattr(self, name), name, required=True)
        for name in ("customer_name", "assignee", "channel", "id"):
            _string(getattr(self, name), name, required=name in ("channel", "id"))
        if not isinstance(self.history, list) or not all(
                isinstance(h, dict) for h in self.history):
            raise ValidationError("history must be a list of objects")
        self.customer_email = self.customer_email.strip().lower()
        if not EMAIL_RE.match(self.customer_email):
            raise ValidationError(f"invalid email address: {self.customer_email!r}")
        for name, allowed in (("priority", PRIORITIES), ("category", CATEGORIES),
                              ("status", STATUSES), ("customer_tier", TIERS)):
            if getattr(self, name) not in allowed:
                raise ValidationError(
                    f"{name} must be one of {allowed}, got {getattr(self, name)!r}")
        for name in ("created_at", "first_response_at", "resolved_at"):
            value = getattr(self, name)
            _string(value, name, required=name == "created_at")
            if value:
                try:
                    datetime.fromisoformat(value)
                except ValueError as exc:
                    raise ValidationError(f"{name} must be ISO-8601") from exc

    @staticmethod
    def parse_dt(value: str) -> datetime:
        """Parse ISO-8601, treating naive timestamps as UTC."""
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

    @property
    def created_dt(self) -> datetime:
        return self.parse_dt(self.created_at)

    @property
    def is_open(self) -> bool:
        return self.status in ("open", "pending", "escalated")

    def record(self, event: str, detail: str = "") -> None:
        self.history.append({"event": event, "detail": detail,
                             "at": utcnow().isoformat()})

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Ticket":
        if not isinstance(data, dict):
            raise ValidationError("ticket payload must be a JSON object")
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(data) - known
        if unknown:
            raise ValidationError(f"unknown ticket fields: {sorted(unknown)}")
        missing = {"subject", "body", "customer_email"} - set(data)
        if missing:
            raise ValidationError(f"missing ticket fields: {sorted(missing)}")
        return cls(**data)


@dataclass
class Article:
    title: str
    body: str
    category: str = "general"
    tags: list[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def __post_init__(self) -> None:
        _string(self.title, "title", required=True)
        _string(self.body, "body", required=True)
        _string(self.id, "id", required=True)
        if self.category not in CATEGORIES:
            raise ValidationError(f"category must be one of {CATEGORIES}")
        if not isinstance(self.tags, (list, tuple)) or not all(
                isinstance(t, str) for t in self.tags):
            raise ValidationError("tags must be a list of strings")
        self.tags = [t.strip().lower() for t in self.tags if t.strip()]

    @property
    def text(self) -> str:
        return f"{self.title} {self.body} {' '.join(self.tags)}"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Article":
        if not isinstance(data, dict):
            raise ValidationError("article payload must be a JSON object")
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        unknown = set(data) - known
        if unknown:
            raise ValidationError(f"unknown article fields: {sorted(unknown)}")
        missing = {"title", "body"} - set(data)
        if missing:
            raise ValidationError(f"missing article fields: {sorted(missing)}")
        return cls(**data)
