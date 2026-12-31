"""Duplicate / similar-ticket detection and auto-deflection decisions.

Similarity reuses the TF-IDF machinery from the knowledge base, applied to
ticket text, so an outage that generates 200 near-identical tickets can be
merged into one incident instead of 200 separate replies.
"""
from __future__ import annotations

from dataclasses import dataclass

from .knowledge import KnowledgeBase
from .models import Article, Ticket
from .replies import suggest_reply


@dataclass
class SimilarTicket:
    ticket_id: str
    subject: str
    similarity: float

    def to_dict(self) -> dict:
        return {"ticket_id": self.ticket_id, "subject": self.subject,
                "similarity": round(self.similarity, 4)}


def find_similar(ticket: Ticket, others: list[Ticket],
                 threshold: float = 0.45) -> list[SimilarTicket]:
    """Tickets whose subject+body closely match ``ticket`` (excl. itself)."""
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool) \
            or not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    corpus = [t for t in others if t.id != ticket.id]
    if not corpus:
        return []
    # Reuse TF-IDF by indexing tickets as pseudo-articles keyed by ticket id.
    index = KnowledgeBase([
        Article(id=t.id, title=t.subject, body=t.body,
                category=t.category if t.category else "general")
        for t in corpus])
    hits = index.search(f"{ticket.subject} {ticket.body}",
                        top_k=len(corpus), min_score=threshold)
    by_id = {t.id: t for t in corpus}
    return [SimilarTicket(h.article.id, by_id[h.article.id].subject, h.score)
            for h in hits]


def deflection_decision(ticket: Ticket, kb: KnowledgeBase,
                        confidence_threshold: float = 0.75) -> dict:
    if not isinstance(confidence_threshold, (int, float)) \
            or isinstance(confidence_threshold, bool) \
            or not 0 <= confidence_threshold <= 1:
        raise ValueError("confidence_threshold must be between 0 and 1")
    """Can this ticket be safely auto-answered from the knowledge base?

    Only when a suggested reply is high-confidence, cites a real article,
    and the ticket is not urgent/enterprise — those always get a human.
    """
    reply = suggest_reply(ticket, kb)
    blockers: list[str] = []
    if not ticket.is_open:
        blockers.append("ticket is not open")
    if ticket.priority == "urgent":
        blockers.append("urgent tickets always get a human")
    if ticket.customer_tier == "enterprise":
        blockers.append("enterprise tickets always get a human")
    if reply.needs_human or not reply.cited_article_ids:
        blockers.append("no confident knowledge-base answer")
    if reply.confidence < confidence_threshold:
        blockers.append(
            f"reply confidence {reply.confidence} below {confidence_threshold}")
    return {
        "ticket_id": ticket.id,
        "auto_resolvable": not blockers,
        "confidence": reply.confidence,
        "cited_article_ids": reply.cited_article_ids,
        "blockers": blockers,
        "suggested_reply": reply.body if not blockers else None,
    }
