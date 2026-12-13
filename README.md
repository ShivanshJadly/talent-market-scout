# Talent Market Scout

The Python backend includes Gemini and Adzuna clients and a checkpointed LangGraph
workflow. Gemini assesses hiring requests and asks targeted questions when the
role or location needs clarification. The graph accepts search and reporting
functions through `ScoutNodes`.

## Submission

| Run | Walkthrough | Brief |
| --- | --- | --- |
| Data Analyst, Bangalore | [Clear request](samples/clear-data-analyst-bangalore/run.md) | [Markdown](samples/clear-data-analyst-bangalore/brief.md) · [JSON](samples/clear-data-analyst-bangalore/brief.json) |
| Engineer, Texas | [Clarification and resume](samples/ambiguous-engineer-texas/run.md) | [Markdown](samples/ambiguous-engineer-texas/brief.md) · [JSON](samples/ambiguous-engineer-texas/brief.json) |

[One-page technical write-up](docs/technical-writeup.md) · [Video walkthrough](demo/walkthrough.mp4)

## Web dashboard

Complete the Python setup below first. Build the React frontend with
Node.js 20.19+ or 22.12+ and start FastAPI from the repository root.

```powershell
npm --prefix frontend ci
npm --prefix frontend run build
.venv/Scripts/python.exe -m uvicorn backend.app.web:app --host 127.0.0.1 --port 8000
```

Open [Talent Market Scout](http://127.0.0.1:8000). Enter a role and location,
add any hiring preferences, and run the scout. The optional plan review pauses
before fetching and lets you edit the title variants, market, radius, date
window, and evidence target. Results include confidence, pay, employers,
skills, source filters, and JSON and Markdown downloads.
Edited date and radius limits stay fixed during collection retries.

**Search preferences** saves the preferred currency and plan-review choice in
the SQLite-backed LangGraph Store for this browser. A new request can override
either default. The currency preference is recorded when it differs from the
market currency used to report salaries. **Graph execution** shows the current
LangGraph node, optional pauses, the search retry loop, and the parallel skill
batches.

The local server stores checkpoints in `scout-web.sqlite`. The run URL restores
the same thread after a refresh. For frontend development, keep FastAPI on port
8000 and run `npm --prefix frontend run dev` in a second terminal. Vite proxies
the API to FastAPI.

## Render demo

The [Render Blueprint](render.yaml) builds and serves React and FastAPI in one
container. Import the repository as a Blueprint and provide the Gemini and
Adzuna keys plus a strong `SCOUT_ACCESS_PASSWORD` in Render's environment
settings. The reviewer signs in as `scout` with that password. The public
`/healthz` endpoint reports service readiness. See [Render Blueprint setup](https://render.com/docs/infrastructure-as-code).

The Blueprint uses Render's free web service for demos. Render can recycle its
local SQLite files on restarts, redeploys, and idle shutdowns. For persistence
on a service with a mounted volume, set `SCOUT_DB_PATH` to a writable SQLite
file there and run one replica and one worker. See [Render free service limits](https://render.com/docs/free#free-web-services).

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
planned title to query through the LangChain `search_adzuna` tool.

The graph cleans display text and description markup, then checks titles against
the requested role and planned variants. Title aliases outside the plan may be
missed. Location scope comes from Adzuna's search filters. The graph deduplicates
by posting ID, source URL, or matching normalized title, employer, location, and
description. Postings without either valid pay bound count as missing salary.
The prediction flag stays available separately.

The graph measures the target against retained postings. When the count falls
short, it allows two broader attempts in the same market. Each retry doubles
the flexible date window up to 365 days and the flexible city radius up to
100 km. Limits identified by the planner stay fixed. Adzuna pagination is
capped at four, six, and eight pages of 25 per title across the three attempts.

The preview shows the raw and retained counts, exclusions, missing-pay count,
retry notes, and source links. If the target is still unmet, it shows the
shortfall alongside the available evidence. Raw API records stay in the local
checkpoint for traceability.

### Market analysis

Use `--analyse` to continue from live search into demand, compensation, and
skills analysis. This mode uses `scout-analysis.sqlite` by default. Use the
same mode and database on resume if the run pauses for clarification.

```powershell
.venv/Scripts/python.exe -m backend.app.agent.intake_cli --analyse start "Data Analyst, London, UK. Target 30 postings."
```

- **Demand** counts retained postings, ranks employers, and reports posting
  dates plus the number posted in the latest 7 and 30 UTC calendar days.
- **Compensation** reports the share of all retained postings with explicitly
  disclosed structured pay. Annual percentiles use the midpoint of each
  compatible range or its single stated bound. Hourly, daily, weekly, and
  monthly figures use 2,080 hours, 260 working days, 52 weeks, and 12 months
  per year. If the field lacks a pay period, the code looks for a matching
  amount and period in the supplied ad snippet. The calculation uses market
  currency and leaves pay with unknown periods or different currencies out
  of the percentiles. See the [Adzuna API schema](https://developer.adzuna.com/swagger/spec/test2.json).
- **Skills** uses [LangGraph Send](https://docs.langchain.com/oss/python/langgraph/use-graph-api#3-decide-if-you-need-send-or-command)
  to send up to 20 postings per Gemini call, with up to three calls in
  parallel. It checks skill names against posting text, merges known aliases,
  and counts each skill once per posting. Percentages use postings with
  extraction results. The preview shows coverage and includes the posting IDs
  behind each skill count.

Adzuna provides description snippets, so the extracted skills and pay periods
reflect the text available in the API response.

### Confidence and hiring outlook

The analysis preview reports a confidence tag and supporting posting count for
each metric, named employer, and skill. **High** requires at least 50 supporting
postings and 75% coverage. **Medium** requires at least 15 supporting postings
and 50% coverage. Other results are **Low**. Demand coverage measures progress
against the collection target. Other coverage measures the share of retained
postings with usable evidence for that metric. Individual employer and skill
ratings use the coverage of their parent metric. Compensation drops one level,
with a floor of Low, when the middle 50% of annual pay spans more than half the
median.

The outlook uses observed competition over the latest 30 days. Fewer than 15
dated postings or under 50% date or recent employer coverage yields a
provisional **Competitive** outlook. With sufficient evidence, **Hard to fill**
requires at least 40 recent postings and 10 named employers. **Favourable**
requires at most 10 recent postings and five employers, a 30-day or longer
search, a met target, and at least 75% date and recent employer coverage.
Other runs return **Competitive**, flagged as provisional when the target falls
short. Each outlook includes one reason. Candidate supply and time-to-hire
require separate evidence.

### Export a market brief

Use `--brief` to generate a validated JSON brief, readable Markdown, and a
standalone HTML report with expandable evidence links. Open `brief.html` in a
browser to read the report and download the companion files.

```powershell
.venv/Scripts/python.exe -m backend.app.agent.intake_cli --brief start "Data Analyst, Bangalore"
.venv/Scripts/python.exe -m backend.app.agent.intake_cli --brief start "Engineer, Texas"
.venv/Scripts/python.exe -m backend.app.agent.intake_cli --brief resume THREAD_ID "Civil engineering"
```

The CLI saves `brief.json`, `brief.md`, and `brief.html` under
`reports/THREAD_ID/` by default. Set `--output-dir` before the subcommand to
change the parent folder. The workflow stores its checkpoint in
`scout-brief.sqlite`. Use the same database to resume or re-export. A completed
run can be re-exported with `--brief resume THREAD_ID` and no answers.

The brief includes summary, insights, recommendations, outlook, and run notes.
Every insight includes a confidence tag, supporting count, and posting IDs that
resolve to the source list. It shows up to five top employers and skills. The
recommended title comes from intake, the leading skills from the top three
observed skills, and the salary band from the middle 50% when at least three
comparable disclosures support it.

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

### Failure recovery

- Adzuna requests get up to two retries for transport failures, timeouts,
  rate limits, and selected temporary HTTP errors. The client observes short
  `Retry-After` values and ends the attempt when the requested wait exceeds
  eight seconds. [HTTP Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#name-retry-after)
- If collection stops after retrieving postings, the graph keeps those results
  and writes a partial brief with an explicit run note. A failure before any
  postings arrive leaves the graph at its saved fetch step. Use **Retry saved
  step** in the dashboard or resume the CLI thread with no answers.
- Malformed structured Gemini output gets one more attempt. Failed skill
  batches leave a coverage note and preserve the demand and salary findings.
  Set `GEMINI_FALLBACK_MODEL` to a second Gemini model available to the same
  API key to enable one fallback attempt after invalid structured output or
  a recoverable model error.

Run the offline tests from the repository root. They cover routing, more than
200 postings, sparse and empty results, malformed output, timeouts, simulated
rate limits, partial collection, and checkpoint recovery.

```powershell
.venv/Scripts/python.exe -m pytest -q backend/tests
```
