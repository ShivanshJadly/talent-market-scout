"""Start or resume a hiring intake, job search, analysis, or market brief."""

import argparse
import json
import sys
from pathlib import Path
from uuid import UUID, uuid4

from langchain_core.exceptions import ModelError, OutputParserException
from langgraph.types import Command
from pydantic import ValidationError

from ..config import MissingSetting
from .brief_schema import MarketBrief
from .graph import open_graph
from .report_render import export_brief
from .search import SearchError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", help="SQLite checkpoint file")
    parser.add_argument("--output-dir", type=Path, default=Path("reports"), help="Root for brief exports")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--search", action="store_true", help="Plan and fetch live job postings")
    mode.add_argument("--analyse", action="store_true", help="Search and analyse matching postings")
    mode.add_argument("--brief", action="store_true", help="Export JSON, Markdown, and HTML briefs")
    subcommands = parser.add_subparsers(dest="action", required=True)
    start = subcommands.add_parser("start")
    start.add_argument("request")
    resume = subcommands.add_parser("resume")
    resume.add_argument("thread_id")
    resume.add_argument("answers", nargs="*")
    args = parser.parse_args()
    database = args.db or (
        "scout-brief.sqlite" if args.brief else
        "scout-analysis.sqlite" if args.analyse else
        "scout-search.sqlite" if args.search else
        "scout-intake.sqlite"
    )

    thread_id = uuid4().hex if args.action == "start" else args.thread_id
    if args.brief:
        try:
            output = args.output_dir / UUID(thread_id).hex
        except ValueError:
            parser.error("Brief export expects the thread ID printed by start")
    config = {"configurable": {"thread_id": thread_id}}
    print(f"Thread ID {thread_id}", flush=True)
    try:
        with open_graph(
            database=database, search=args.search, analyse=args.analyse, brief=args.brief
        ) as graph:
            if args.action == "start":
                if not args.request.strip():
                    parser.error("Hiring request cannot be blank")
                result = graph.invoke({"request": args.request}, config)
            else:
                snapshot = graph.get_state(config)
                if snapshot.interrupts:
                    result = graph.invoke(Command(resume=args.answers), config)
                elif snapshot.next and not args.answers:
                    result = graph.invoke(None, config)
                elif args.brief and "brief" in snapshot.values and not args.answers:
                    result = snapshot.values
                else:
                    parser.error("No pending clarification or step to retry")
    except (MissingSetting, SearchError) as error:
        print(error, file=sys.stderr)
        return 1
    except (ModelError, OutputParserException, ValidationError) as error:
        print(f"Workflow failed ({type(error).__name__}).", file=sys.stderr)
        return 1

    if pending := result.get("__interrupt__"):
        prompt = pending[0].value
        if error := prompt.get("error"):
            print(error)
        for index, question in enumerate(prompt["questions"], start=1):
            print(f"{index}. {question}")
    elif args.brief:
        try:
            export_brief(MarketBrief.model_validate(result["brief"]), output)
        except (OSError, ValidationError) as error:
            print(f"Brief export failed ({type(error).__name__}).", file=sys.stderr)
            return 1
        print(f"Brief saved to {output.resolve()}")
    elif args.search or args.analyse:
        postings = result["postings"]
        summary = {
            "plan": result["plan"],
            "raw_posting_count": len(result["raw_postings"]),
            "retained_posting_count": len(postings),
            "filter_counts": result["filter_counts"],
            "search_retries": result["retry_count"],
            "insufficient_data": result["insufficient_data"],
            "notes": result["assumptions"],
            "postings": [
                {"id": job["id"], "title": job["title"], "url": job["url"]}
                for job in postings
            ],
        }
        if result.get("collection_interrupted"):
            summary["collection_interrupted"] = True
            summary["collection_errors"] = result["errors"]
        if args.analyse:
            summary.update({
                "analysis_date": result["analysis_date"],
                "stats": result["stats"],
                "confidence": result["confidence"],
                "confidence_evidence": result["confidence_evidence"],
                "hiring_outlook": result["outlook"],
                "analysis_errors": result["errors"],
            })
        print(json.dumps(summary, indent=2))
    else:
        print(json.dumps(result["details"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
