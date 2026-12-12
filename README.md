# Talent Market Scout

The Python foundation includes Gemini and Adzuna clients and a live connectivity check.
The agent workflow is still pending.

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
