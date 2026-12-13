# Talent Market Scout

The Python backend includes Gemini and Adzuna clients and a checkpointed LangGraph
workflow. Gemini assesses hiring requests and asks targeted questions when the
role or location needs clarification. The graph accepts search and reporting
functions through `ScoutNodes`.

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

`open_graph(database=...)` runs the Gemini intake and returns the parsed hiring
details when the request is ready to search. Try it with the local Gemini key.

```powershell
.venv/Scripts/python.exe -m backend.app.agent.intake_cli start "Data Analyst, Bangalore"
.venv/Scripts/python.exe -m backend.app.agent.intake_cli start "Engineer, Texas"
```

The second command prints a thread ID and the questions from Gemini. Run
`resume` with that ID and one quoted answer per question, in order. For example,
if Gemini asks which discipline to search for, run the following command with
the printed ID in place of `THREAD_ID`.

```powershell
.venv/Scripts/python.exe -m backend.app.agent.intake_cli resume THREAD_ID "Civil engineering"
```

The CLI keeps checkpoints in `scout-intake.sqlite`. If you set `--db`, use
the same path on both commands. If Gemini fails during assessment, retry with
`resume THREAD_ID` and omit the answers.

### Live job collection

Add `--search` before `start` or `resume` to run through planning and Adzuna
collection. This mode uses `scout-search.sqlite` by default.

```powershell
.venv/Scripts/python.exe -m backend.app.agent.intake_cli --search start "Data Analyst, Bangalore"
.venv/Scripts/python.exe -m backend.app.agent.intake_cli --search start "Engineer, Texas"
.venv/Scripts/python.exe -m backend.app.agent.intake_cli --search resume THREAD_ID "Civil engineering"
```

The planner sets title variants, the Adzuna market and location, a city radius
when applicable, a date window, and a collection target. Gemini selects which
planned title to query through the LangChain `search_adzuna` tool. Each title
gets up to four pages of 25 postings. Collection stops when enough distinct
posting IDs are seen or all variants are tried. The target is best effort.

The search preview lists raw posting IDs, titles, and Adzuna links. Full API
records stay in the local checkpoint, including any overlap between searches.

### Full workflow wiring

`open_graph(nodes, database)` opens a SQLite checkpointer and yields the compiled
graph with search and reporting enabled. Pass `assess_request` as the
`ScoutNodes.assess` function to use the Gemini assessment in that workflow.
Use a fresh `thread_id` for each hiring request. Keep the database path and
thread ID to resume a paused run after reopening the graph.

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
