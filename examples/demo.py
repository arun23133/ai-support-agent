"""End-to-end example using the library API (fictional demo data).

Run from the project root:  python3 examples/demo.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai_support_agent import (KnowledgeBase, Store, dashboard,  # noqa: E402
                              evaluate_escalation, suggest_reply, triage_ticket)
from ai_support_agent.demo_data import demo_articles, demo_tickets  # noqa: E402


def main() -> None:
    store = Store(":memory:")
    for article in demo_articles():
        store.add_article(article)
    kb: KnowledgeBase = store.knowledge_base()

    tickets = demo_tickets()
    print("Auto-triaged tickets (fictional demo data):")
    for ticket in tickets:
        triage = triage_ticket(ticket)
        escalation = evaluate_escalation(ticket)
        store.add_ticket(ticket)
        print(f"  [{ticket.priority:<6}] {ticket.subject} "
              f"-> {triage.category}/{triage.suggested_queue}, "
              f"escalation level {escalation.level}")

    print("\nKnowledge-base search for 'charged twice refund':")
    for hit in kb.search("charged twice refund"):
        print(f"  {hit.score:.3f}  {hit.article.title}")

    print("\nSuggested reply for the first ticket:\n")
    print(suggest_reply(tickets[0], kb, agent_name="Arun").body)

    print("\nDashboard:", dashboard(store.list_tickets())["by_category"])
    store.close()


if __name__ == "__main__":
    main()
