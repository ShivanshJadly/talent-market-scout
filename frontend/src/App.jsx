import { ArrowUpRight, CompassRose, Plus, WarningCircle } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { loadPreferences, loadRun, resumeRun, retryRun, savePreferences, startRun } from "./api.js";
import BriefView from "./BriefView.jsx";
import RequestForm from "./RequestForm.jsx";
import RunWorkspace from "./RunWorkspace.jsx";

function updateAddress(id) {
  const url = new URL(window.location.href);
  if (id) url.searchParams.set("run", id);
  else url.searchParams.delete("run");
  window.history.replaceState(null, "", url);
}

export default function App() {
  const [runId, setRunId] = useState(() => new URLSearchParams(window.location.search).get("run"));
  const [run, setRun] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState("");
  const [connectionError, setConnectionError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [draftVersion, setDraftVersion] = useState(0);
  const [preferences, setPreferences] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    loadPreferences(controller.signal).then(setPreferences).catch(() => {});
    return () => controller.abort();
  }, []);

  async function remember(payload) {
    const saved = await savePreferences(payload);
    setPreferences(saved);
  }

  useEffect(() => {
    if (!runId) return;
    const controller = new AbortController();
    let timer;
    async function poll() {
      try {
        const next = await loadRun(runId, controller.signal);
        if (controller.signal.aborted) return;
        setRun(next);
        setConnectionError("");
        if (next.status === "running") timer = window.setTimeout(poll, 850);
      } catch (error) {
        if (!controller.signal.aborted) setConnectionError(error.message);
      }
    }
    poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [runId, refresh]);

  async function submit(action) {
    setSubmitting(true);
    setActionError("");
    try {
      const { id } = await action();
      setRun({ id, status: "running", stage: run?.stage || "intake" });
      setConnectionError("");
      setRunId(id);
      setRefresh((value) => value + 1);
      updateAddress(id);
    } catch (error) {
      setActionError(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  function reset() {
    setRunId(null);
    setRun(null);
    setActionError("");
    setConnectionError("");
    setDraftVersion((value) => value + 1);
    updateAddress(null);
  }

  const current = run || (runId && !connectionError ? { status: "running", stage: "intake" } : null);
  const locked = submitting || current?.status === "running" || current?.status === "waiting";

  return (
    <>
      <a className="skip-link" href="#workspace">Skip to workspace</a>
      <header className="site-header">
        <div className="frame masthead">
          <div className="brand">
            <span className="brand-icon"><CompassRose size={24} weight="duotone" aria-hidden="true" /></span>
            <span>Talent Market Scout</span>
          </div>
          <div className="header-actions">
            <a className="source-link" href="https://developer.adzuna.com/" target="_blank" rel="noreferrer">
              Adzuna data <ArrowUpRight size={14} aria-hidden="true" />
            </a>
            {runId && !locked && <button type="button" className="secondary-button" onClick={reset}>
              <Plus size={16} aria-hidden="true" /> New brief
            </button>}
          </div>
        </div>
      </header>
      <main id="workspace" className="frame page">
        <div className="page-heading">
          <h1>Market research</h1>
          <p>Explore hiring demand, pay, and skills from live job postings.</p>
        </div>
        {connectionError && <div className="alert" role="alert">
          <WarningCircle size={20} aria-hidden="true" />
          <span>{connectionError}</span>
          <button type="button" className="text-button" onClick={() => setRefresh((value) => value + 1)}>Retry connection</button>
        </div>}
        {actionError && <div className="alert" role="alert">
          <WarningCircle size={20} aria-hidden="true" /><span>{actionError}</span>
        </div>}
        <div className="workspace-grid">
          <RequestForm
            key={draftVersion}
            locked={locked}
            submitting={submitting}
            savedRequest={current?.request}
            preferences={preferences}
            onSavePreferences={remember}
            onSubmit={(payload) => submit(() => startRun(payload))}
          />
          {current?.status === "complete" ? <BriefView run={current} /> : (
            <RunWorkspace
              run={current}
              sending={submitting}
              onResume={(payload) => submit(() => resumeRun(runId, payload))}
              onRetry={() => submit(() => retryRun(runId))}
            />
          )}
        </div>
      </main>
    </>
  );
}
