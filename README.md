# Talent Market Scout

The Python backend includes Gemini and Adzuna clients and a checkpointed LangGraph
workflow. Domain operations such as request assessment, job search and report
generation are supplied through `ScoutNodes`. The tests use offline examples
to exercise the graph before those operations are connected to live providers.

## Setup

Run from the repository root in PowerShell with Python 3.12.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set `GEMINI_API_KEY`, `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` in the local `.env`.
Set `GEMINI_MODEL` to a model available to your account. Existing environment
variables take precedence. Keep credentials out of Git.

## Verify setup

```powershell
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m backend.app.check
```

The check sends a short Gemini prompt and requests one London developer posting
from Adzuna. Each configured provider runs independently. The command exits
with code 1 if either check fails or lacks credentials.

Direct dependencies live in `backend/requirements.in`. The pinned versions in
`backend/requirements.txt` come from a clean Windows Python 3.12 environment.

## Graph and state

`open_graph(nodes, database)` opens a SQLite checkpointer and yields the compiled
graph. Use a fresh `thread_id` for each hiring request. Keep the database path
and thread ID to resume a paused run after reopening the graph.

1. Intake preserves the original request. Assessment returns parsed details and
   a list of questions. An empty list sends the request straight to planning.
2. Clarification pauses with one to three questions. Resume with
   `Command(resume=["Civil", "Austin"])` for two questions in that order.
   The graph asks again for incomplete answers and reassesses the full history.
3. Planning sets the target number of relevant postings. Each fetch appends raw
   results. Filtering replaces the working set with unique relevant postings
   from all attempts.
4. A shortfall triggers at most two broader searches. The original target stays
   fixed. Analysis receives the remaining shortfall flag even when no jobs match.
5. Analysis and writing share batch results, statistics, confidence, errors and
   assumptions through `ScoutState`. The final fields hold the JSON-ready brief
   and Markdown report.

Run the offline routing and persistence tests from the repository root.

```powershell
.venv/Scripts/python.exe -m pytest -q backend/tests
```
