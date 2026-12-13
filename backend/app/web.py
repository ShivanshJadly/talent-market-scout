from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from langchain_core.exceptions import ModelError, OutputParserException
from langgraph.types import Command
from pydantic import BaseModel, Field, ValidationError

from .agent.assessment import NonBlank
from .agent.brief_schema import MarketBrief
from .agent.graph import open_graph
from .agent.search import ApprovedSearch, SearchError
from .config import MissingSetting


class StartRun(BaseModel):
    request: NonBlank = Field(max_length=2500)
    review_plan: bool = False


class ResumeRun(BaseModel):
    answers: list[NonBlank] | None = Field(default=None, max_length=3)
    plan: ApprovedSearch | None = None


class Runs:
    def __init__(self, database: str | Path):
        self.database = database
        self.lock = Lock()
        self.workers = ThreadPoolExecutor(max_workers=2)
        self.active: set[str] = set()
        self.errors: dict[str, str] = {}

    def submit(self, run_id: str, value, *, start: bool = False, interrupt_id: str | None = None) -> None:
        with self.lock:
            if run_id in self.active:
                raise HTTPException(409, "This run is already in progress.")
            if not start:
                snapshot = self.snapshot(run_id)
                if isinstance(value, Command) and not any(
                    pending.id == interrupt_id for pending in snapshot.interrupts
                ):
                    raise HTTPException(409, "This run is no longer waiting for input.")
                if value is None and (not snapshot.next or snapshot.interrupts):
                    raise HTTPException(409, "This run has no failed step to retry.")
            self.active.add(run_id)
            self.errors.pop(run_id, None)
            self.workers.submit(self.execute, run_id, value)

    def execute(self, run_id: str, value) -> None:
        failure = None
        try:
            with open_graph(database=self.database, brief=True) as graph:
                graph.invoke(value, {"configurable": {"thread_id": run_id}})
        except (MissingSetting, SearchError) as error:
            failure = str(error)
        except (ModelError, OutputParserException, ValidationError):
            failure = "The provider could not finish this step. Retry to continue the run."
        except Exception:
            failure = "The run stopped unexpectedly. Retry from its last saved step."
        finally:
            with self.lock:
                if failure:
                    self.errors[run_id] = failure
                self.active.discard(run_id)

    def snapshot(self, run_id: str):
        with open_graph(database=self.database, brief=True) as graph:
            snapshot = graph.get_state({"configurable": {"thread_id": run_id}})
        if not snapshot.values:
            raise HTTPException(404, "No run matches that ID.")
        return snapshot

    def view(self, run_id: str) -> dict:
        with self.lock:
            active, error = run_id in self.active, self.errors.get(run_id)
        try:
            snapshot = self.snapshot(run_id)
        except HTTPException:
            if active or error:
                return {"id": run_id, "status": "running" if active else "failed", "stage": "intake", "error": error}
            raise
        values = snapshot.values
        pending = snapshot.interrupts[0].value if snapshot.interrupts else None
        if active:
            status = "running"
        elif pending:
            status = "waiting"
        elif "brief" in values:
            status = "complete"
        else:
            status = "failed"
            error = error or "This run stopped at a saved step. Retry to continue."
        return {
            "id": run_id,
            "status": status,
            "stage": snapshot.next[0] if snapshot.next else ("write_brief" if values.get("brief") else "intake"),
            "error": error,
            "pending": pending,
            "request": values.get("request"),
            "details": values.get("details"),
            "plan": values.get("plan"),
            "raw_count": len(values.get("raw_postings", [])),
            "retained_count": len(values.get("postings", [])),
            "retry_count": values.get("retry_count", 0),
            "brief": values.get("brief"),
        }


def create_app(database: str | Path = "scout-web.sqlite") -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runs = Runs(database)
        try:
            yield
        finally:
            app.state.runs.workers.shutdown()

    app = FastAPI(title="Talent Market Scout", lifespan=lifespan)

    @app.post("/api/runs", status_code=202)
    def start_run(payload: StartRun):
        run_id = uuid4().hex
        app.state.runs.submit(run_id, payload.model_dump(), start=True)
        return {"id": run_id}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: UUID):
        return app.state.runs.view(run_id.hex)

    @app.post("/api/runs/{run_id}/resume", status_code=202)
    def resume_run(run_id: UUID, payload: ResumeRun):
        runs = app.state.runs
        snapshot = runs.snapshot(run_id.hex)
        if not snapshot.interrupts:
            raise HTTPException(409, "This run is not waiting for input.")
        pending = snapshot.interrupts[0].value
        if pending.get("kind") == "search_plan":
            if payload.plan is None or payload.answers is not None:
                raise HTTPException(422, "Approve the search plan to continue.")
            answer = payload.plan.model_dump()
        else:
            if payload.answers is None or payload.plan is not None or len(payload.answers) != len(pending["questions"]):
                raise HTTPException(422, "Answer each clarification question to continue.")
            answer = payload.answers
        runs.submit(run_id.hex, Command(resume=answer), interrupt_id=snapshot.interrupts[0].id)
        return {"id": run_id.hex}

    @app.post("/api/runs/{run_id}/retry", status_code=202)
    def retry_run(run_id: UUID):
        app.state.runs.submit(run_id.hex, None)
        return {"id": run_id.hex}

    @app.get("/api/runs/{run_id}/brief/{extension}")
    def download(run_id: UUID, extension: str):
        values = app.state.runs.snapshot(run_id.hex).values
        if "brief" not in values:
            raise HTTPException(409, "The brief is still in progress.")
        brief = MarketBrief.model_validate(values["brief"])
        if extension == "json":
            body, content_type = brief.model_dump_json(indent=2), "application/json"
        elif extension == "md":
            body, content_type = values["markdown"], "text/markdown"
        else:
            raise HTTPException(404, "Unknown brief format.")
        return Response(
            body, media_type=content_type,
            headers={"Content-Disposition": f'attachment; filename="brief.{extension}"'},
        )

    frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


app = create_app()
