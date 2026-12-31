"""Persistence: SQLite store with JSON import/export.

Tickets and articles are stored as JSON documents in typed tables so the
same payload round-trips through the REST API and JSON files unchanged.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .errors import ConflictError, NotFoundError, ValidationError
from .knowledge import KnowledgeBase
from .models import Article, Ticket

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id TEXT PRIMARY KEY, status TEXT NOT NULL,
    category TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY, category TEXT NOT NULL, payload TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # -- tickets -------------------------------------------------------
    def add_ticket(self, ticket: Ticket) -> Ticket:
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO tickets (id, status, category, payload) VALUES (?, ?, ?, ?)",
                    (ticket.id, ticket.status, ticket.category,
                     json.dumps(ticket.to_dict())))
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"a ticket with id {ticket.id} already exists") from exc
        return ticket

    def update_ticket(self, ticket: Ticket) -> Ticket:
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE tickets SET status=?, category=?, payload=? WHERE id=?",
                (ticket.status, ticket.category, json.dumps(ticket.to_dict()), ticket.id))
            self._conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"ticket {ticket.id} not found")
        return ticket

    def get_ticket(self, ticket_id: str) -> Ticket:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload FROM tickets WHERE id=?", (ticket_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"ticket {ticket_id} not found")
        return Ticket.from_dict(json.loads(row["payload"]))

    def list_tickets(self, status: str | None = None,
                     category: str | None = None) -> list[Ticket]:
        query = "SELECT payload FROM tickets WHERE 1=1"
        params: list[str] = []
        if status:
            query += " AND status=?"
            params.append(status)
        if category:
            query += " AND category=?"
            params.append(category)
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        tickets = [Ticket.from_dict(json.loads(r["payload"])) for r in rows]
        return sorted(tickets, key=lambda t: t.created_at)

    def delete_ticket(self, ticket_id: str) -> None:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
            self._conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"ticket {ticket_id} not found")

    # -- articles ------------------------------------------------------
    def add_article(self, article: Article) -> Article:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO articles (id, category, payload) VALUES (?, ?, ?)",
                (article.id, article.category, json.dumps(article.to_dict())))
            self._conn.commit()
        return article

    def list_articles(self) -> list[Article]:
        with self._lock:
            rows = self._conn.execute("SELECT payload FROM articles").fetchall()
        return [Article.from_dict(json.loads(r["payload"])) for r in rows]

    def knowledge_base(self) -> KnowledgeBase:
        return KnowledgeBase(self.list_articles())

    # -- JSON import/export --------------------------------------------
    def export_json(self, path: str | Path) -> Path:
        payload = {
            "tickets": [t.to_dict() for t in self.list_tickets()],
            "articles": [a.to_dict() for a in self.list_articles()],
        }
        target = Path(path)
        try:
            target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError as exc:
            raise ValidationError(f"cannot export to {path}: {exc}") from exc
        return target

    def import_json(self, path: str | Path) -> dict[str, int]:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"cannot import {path}: {exc}") from exc
        if not isinstance(payload, dict):
            raise ValidationError("import file must contain a JSON object")
        raw_articles, raw_tickets = payload.get("articles", []), payload.get("tickets", [])
        if not isinstance(raw_articles, list) or not isinstance(raw_tickets, list):
            raise ValidationError("'articles' and 'tickets' must be lists")
        articles = [Article.from_dict(item) for item in raw_articles]
        tickets = [Ticket.from_dict(item) for item in raw_tickets]
        if len({t.id for t in tickets}) != len(tickets):
            raise ValidationError("import file contains duplicate ticket ids")
        existing = {t.id for t in self.list_tickets()}
        clash = existing & {t.id for t in tickets}
        if clash:
            raise ConflictError(f"tickets already exist: {sorted(clash)}")
        for article in articles:
            self.add_article(article)
        for ticket in tickets:
            self.add_ticket(ticket)
        return {"tickets": len(tickets), "articles": len(articles)}
