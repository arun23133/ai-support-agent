"""Suggested replies grounded in retrieved knowledge-base articles.

The draft always cites the article it is based on, and when retrieval
finds nothing confident it says so instead of inventing an answer — a
human agent then writes the reply from scratch.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .knowledge import KnowledgeBase
from .models import Ticket
from .sentiment import analyse_sentiment

_OPENERS = {
    "billing": "Thanks for flagging this — billing issues are on us to sort out quickly.",
    "technical": "Sorry you hit this. Let's get it working again.",
    "account": "Happy to help you get back into your account.",
    "shipping": "Thanks for checking in on your delivery.",
    "general": "Thanks for reaching out.",
}
_EMPATHY = "I understand this is frustrating, and I appreciate your patience. "


@dataclass
class SuggestedReply:
    body: str
    confidence: float
    cited_article_ids: list[str] = field(default_factory=list)
    needs_human: bool = False

    def to_dict(self) -> dict:
        return {"body": self.body, "confidence": self.confidence,
                "cited_article_ids": self.cited_article_ids,
                "needs_human": self.needs_human}


def suggest_reply(ticket: Ticket, kb: KnowledgeBase,
                  agent_name: str = "Support Team") -> SuggestedReply:
    query = f"{ticket.subject} {ticket.body}"
    hits = kb.search(query, top_k=2)
    if not isinstance(agent_name, str) or not agent_name.strip():
        raise ValueError("agent_name must be a non-empty string")
    first_name = ticket.customer_name.split()[0] if ticket.customer_name.strip() else ""
    greeting = f"Hi {first_name}," if first_name else "Hi there,"
    opener = _OPENERS.get(ticket.category, _OPENERS["general"])
    if analyse_sentiment(query).score <= -0.4:
        opener = _EMPATHY + opener

    if not hits:
        body = (f"{greeting}\n\n{opener}\n\nI've passed your message to a "
                f"specialist who will follow up shortly with a detailed answer.\n\n"
                f"Best regards,\n{agent_name}")
        return SuggestedReply(body, confidence=0.2, needs_human=True)

    top = hits[0]
    excerpt = top.article.body.strip()
    if len(excerpt) > 420:
        excerpt = excerpt[:417].rsplit(" ", 1)[0] + "…"
    body = (f"{greeting}\n\n{opener}\n\n{excerpt}\n\n"
            f"(Source: \"{top.article.title}\" in our help centre.)\n\n"
            f"If that doesn't solve it, just reply here and we'll dig in.\n\n"
            f"Best regards,\n{agent_name}")
    return SuggestedReply(
        body, confidence=round(min(0.5 + top.score, 0.95), 3),
        # Only the top article is quoted in the body, so only it is cited.
        cited_article_ids=[top.article.id],
        needs_human=top.score < 0.15)
