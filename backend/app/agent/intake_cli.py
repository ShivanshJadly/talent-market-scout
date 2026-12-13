"""Start or resume a Gemini hiring intake from the terminal."""

import argparse
import json
import sys
from uuid import uuid4

from langchain_core.exceptions import ModelAPIError, OutputParserException
from langgraph.types import Command
from pydantic import ValidationError

from ..config import MissingSetting
from .graph import open_graph


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="scout-intake.sqlite", help="SQLite checkpoint file")
    subcommands = parser.add_subparsers(dest="action", required=True)
    start = subcommands.add_parser("start")
    start.add_argument("request")
    resume = subcommands.add_parser("resume")
    resume.add_argument("thread_id")
    resume.add_argument("answers", nargs="*")
    args = parser.parse_args()

    thread_id = uuid4().hex if args.action == "start" else args.thread_id
    config = {"configurable": {"thread_id": thread_id}}
    print(f"Thread ID {thread_id}", flush=True)
    try:
        with open_graph(database=args.db) as graph:
            if args.action == "start":
                if not args.request.strip():
                    parser.error("Hiring request cannot be blank")
                result = graph.invoke({"request": args.request}, config)
            else:
                snapshot = graph.get_state(config)
                if snapshot.interrupts:
                    result = graph.invoke(Command(resume=args.answers), config)
                elif snapshot.next == ("assess",) and not args.answers:
                    result = graph.invoke(None, config)
                else:
                    parser.error("No pending clarification or assessment to retry")
    except MissingSetting as error:
        print(error, file=sys.stderr)
        return 1
    except (ModelAPIError, OutputParserException, ValidationError) as error:
        print(f"Gemini assessment failed ({type(error).__name__}).", file=sys.stderr)
        return 1

    if pending := result.get("__interrupt__"):
        prompt = pending[0].value
        if error := prompt.get("error"):
            print(error)
        for index, question in enumerate(prompt["questions"], start=1):
            print(f"{index}. {question}")
    else:
        print(json.dumps(result["details"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
