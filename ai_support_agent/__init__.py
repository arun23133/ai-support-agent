"""AI Support Agent — AI customer support platform (stdlib only)."""
from .analytics import dashboard
from .errors import (ConflictError, NotFoundError, SupportAgentError,
                     ValidationError)
from .escalation import apply_escalation, evaluate_escalation
from .knowledge import KnowledgeBase, tokenize
from .models import Article, Ticket
from .replies import suggest_reply
from .sentiment import analyse_sentiment
from .sla import compliance_report, sla_deadlines, sla_status
from .store import Store
from .triage import detect_category, triage_text, triage_ticket

__version__ = "1.0.0"
__all__ = [
    "Article", "Ticket", "Store", "KnowledgeBase", "tokenize",
    "SupportAgentError", "ValidationError", "NotFoundError", "ConflictError",
    "triage_ticket", "triage_text", "detect_category", "analyse_sentiment",
    "suggest_reply", "sla_deadlines", "sla_status", "compliance_report",
    "evaluate_escalation", "apply_escalation", "dashboard", "__version__",
]
from .duplicates import deflection_decision, find_similar  # noqa: E402
from .routing import Agent, assign_ticket, queue_load, route_ticket  # noqa: E402

__all__ += ["Agent", "route_ticket", "assign_ticket", "queue_load",
            "find_similar", "deflection_decision"]
