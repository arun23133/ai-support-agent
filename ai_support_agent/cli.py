"""Command-line interface: ``python -m ai_support_agent <command>``."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .analytics import dashboard
from .api import serve
from .config import Config, configure_logging
from .demo_data import demo_articles, demo_tickets
from .errors import SupportAgentError
from .escalation import evaluate_escalation
from .knowledge import KnowledgeBase
from .replies import suggest_reply
from .sla import sla_status
from .store import Store
from .triage import triage_text, triage_ticket


def _print(payload) -> None:
    print(json.dumps(payload, indent=2))


def cmd_demo(_args) -> int:
    kb = KnowledgeBase(demo_articles())
    tickets = demo_tickets()
    print("AI Support Agent — demo run (fictional data)\n")
    for ticket in tickets:
        triage = triage_ticket(ticket)
        escalation = evaluate_escalation(ticket)
        sla = sla_status(ticket)
        print(f"[{ticket.priority:<6}] {ticket.subject}")
        print(f"         category={triage.category} queue={triage.suggested_queue} "
              f"sentiment={triage.sentiment.label} ({triage.sentiment.score})")
        print(f"         SLA resolution due {sla.resolution_due[:16]} · "
              f"escalation level {escalation.level} -> {escalation.queue}")
    first = tickets[0]
    reply = suggest_reply(first, kb, agent_name="Arun")
    print(f"\nSuggested reply for '{first.subject}' "
          f"(confidence {reply.confidence}, cited {reply.cited_article_ids}):\n")
    print(reply.body)
    print("\nAnalytics:")
    _print(dashboard(tickets))
    return 0


def cmd_triage(args) -> int:
    _print(triage_text(args.subject, args.body, args.tier).to_dict())
    return 0


def cmd_search(args) -> int:
    if args.db != ":memory:" and not os.path.exists(args.db):
        # Do not create an empty database file just to search demo data.
        kb = KnowledgeBase(demo_articles())
        print("(no database found — searching bundled demo articles)", file=sys.stderr)
        _print([hit.to_dict() for hit in kb.search(args.query, top_k=args.top_k)])
        return 0
    store = Store(args.db)
    try:
        kb = store.knowledge_base()
        if len(kb) == 0:
            kb = KnowledgeBase(demo_articles())
            print("(database empty — searching bundled demo articles)", file=sys.stderr)
        _print([hit.to_dict() for hit in kb.search(args.query, top_k=args.top_k)])
    finally:
        store.close()
    return 0


def cmd_serve(args) -> int:  # pragma: no cover - long-running server
    config = Config.from_env().with_overrides(
        host=args.host, port=args.port, database_path=args.db)
    configure_logging(config.log_level)
    print(f"AI Support Agent demo UI: http://{config.host}:{config.port}  (Ctrl+C to stop)")
    serve(config, seed_demo=not args.no_demo)
    return 0


def cmd_import(args) -> int:
    store = Store(args.db)
    try:
        _print(store.import_json(args.file))
    finally:
        store.close()
    return 0


def cmd_export(args) -> int:
    store = Store(args.db)
    try:
        print(f"exported to {store.export_json(args.file)}")
    finally:
        store.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-support-agent",
        description="AI customer support agent platform.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="run the end-to-end demo on fictional data")
    triage = sub.add_parser("triage", help="triage a subject + body")
    triage.add_argument("subject")
    triage.add_argument("body")
    triage.add_argument("--tier", default="free",
                        choices=["free", "pro", "enterprise"])
    search = sub.add_parser("search", help="search the knowledge base (TF-IDF)")
    search.add_argument("query")
    search.add_argument("--top-k", type=int, default=3)
    search.add_argument("--db", default="ai_support_agent.db")
    serve_cmd = sub.add_parser("serve", help="start the REST API + demo UI")
    serve_cmd.add_argument("--host", default=None, help="default: SUPPORT_AGENT_HOST or 127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=None, help="default: SUPPORT_AGENT_PORT or 8766")
    serve_cmd.add_argument("--db", default=None, help="default: SUPPORT_AGENT_DB or ai_support_agent.db")
    serve_cmd.add_argument("--no-demo", action="store_true",
                           help="do not seed fictional demo data")
    imp = sub.add_parser("import", help="import tickets/articles JSON into SQLite")
    imp.add_argument("file")
    imp.add_argument("--db", default="ai_support_agent.db")
    exp = sub.add_parser("export", help="export SQLite contents to JSON")
    exp.add_argument("file")
    exp.add_argument("--db", default="ai_support_agent.db")
    return parser


_COMMANDS = {"demo": cmd_demo, "triage": cmd_triage, "search": cmd_search,
             "serve": cmd_serve, "import": cmd_import, "export": cmd_export}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except (SupportAgentError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
