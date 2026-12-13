import {
  ArrowRight, ArrowsClockwise, Check, CompassRose, FileText,
  ListChecks, MagnifyingGlass, SpinnerGap, WarningCircle,
} from "@phosphor-icons/react";
import { useState } from "react";

const STEPS = [
  { title: "Define the search", note: "Role, location, and title variants", icon: ListChecks },
  { title: "Collect postings", note: "Live Adzuna results and relevance checks", icon: MagnifyingGlass },
  { title: "Assemble the brief", note: "Pay, demand, skills, and source evidence", icon: FileText },
];
const STAGES = {
  intake: "Reading the hiring request",
  assess: "Interpreting the role and location",
  clarify: "Waiting for clarification",
  plan_search: "Planning the search",
  review_search_plan: "Waiting for plan approval",
  fetch: "Collecting live postings",
  filter_postings: "Cleaning and checking relevance",
  check_volume: "Checking the evidence target",
  broaden: "Widening the search",
  start_analysis: "Preparing the analysis",
  extract_skills: "Extracting skills from postings",
  merge_analysis: "Summarising demand and pay",
  rate_market: "Rating confidence and outlook",
  write_brief: "Writing the brief",
};
const SEARCH_STAGES = new Set(["fetch", "filter_postings", "check_volume", "broaden"]);
const BRIEF_STAGES = new Set(["start_analysis", "extract_skills", "merge_analysis", "rate_market", "write_brief"]);
const FLOW = [
  { title: "Request", nodes: [
    ["intake", "Intake"], ["assess", "Assess"], ["clarify", "Clarify", "returns to Assess"],
    ["plan_search", "Plan"], ["review_search_plan", "Approve plan", "optional"],
  ] },
  { title: "Collection", nodes: [
    ["fetch", "Fetch"], ["filter_postings", "Filter"], ["check_volume", "Check target"],
    ["broaden", "Widen search", "loops to Fetch"],
  ] },
  { title: "Brief", nodes: [
    ["start_analysis", "Prepare"], ["extract_skills", "Extract skills", "parallel batches"],
    ["merge_analysis", "Merge"], ["rate_market", "Rate evidence"], ["write_brief", "Write brief"],
  ] },
];
const MARKETS = ["gb", "us", "at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "in", "it", "mx", "nl", "nz", "pl", "sg", "za"];
const regionNames = new Intl.DisplayNames("en", { type: "region" });

function Steps({ stage, complete }) {
  const current = complete ? 3 : BRIEF_STAGES.has(stage) ? 2 : SEARCH_STAGES.has(stage) ? 1 : stage ? 0 : -1;
  return (
    <ol className="steps" aria-label="Run workflow">
      {STEPS.map(({ title, note, icon: Icon }, index) => (
        <li key={title} className={current === index ? "current-step" : ""} aria-current={current === index ? "step" : undefined}>
          <span className="step-icon">{index < current ? <Check size={19} aria-hidden="true" /> : <Icon size={19} aria-hidden="true" />}</span>
          <div><strong>{title}</strong><small>{note}</small></div>
        </li>
      ))}
    </ol>
  );
}

export function WorkflowPanel({ stage, status }) {
  const complete = status === "complete";
  return (
    <div className="panel workflow-panel">
      <h3>Scout workflow</h3>
      <Steps stage={stage} complete={complete} />
      <details className="graph-details" open={Boolean(stage) && !complete}>
        <summary>Graph execution</summary>
        <div className="graph-flow">
          {FLOW.map(({ title, nodes }) => <div className="graph-lane" key={title}>
            <strong>{title}</strong>
            <ol aria-label={`${title} graph nodes`}>
              {nodes.map(([key, label, condition]) => {
                const current = key === stage && !complete;
                return <li key={key} className="graph-link" aria-current={current ? "step" : undefined}>
                  {key !== nodes[0][0] && <ArrowRight size={12} aria-hidden="true" />}
                  <div className={`graph-node ${current ? "selected" : ""}`}>
                    <span>{label}</span>
                    {current ? <small>{status === "waiting" ? "Waiting" : status === "failed" ? "Stopped" : "Active"}</small> :
                      condition && <small>{condition}</small>}
                  </div>
                </li>;
              })}
            </ol>
          </div>)}
        </div>
      </details>
    </div>
  );
}

function ClarificationForm({ questions, sending, onResume }) {
  const [answers, setAnswers] = useState(() => questions.map(() => ""));
  return (
    <form onSubmit={(event) => {
      event.preventDefault();
      onResume({ answers: answers.map((answer) => answer.trim()) });
    }}>
      <fieldset disabled={sending}>
        {questions.map((question, index) => (
          <div className="form-field" key={index}>
            <label htmlFor={`answer-${index}`}>{question}</label>
            <input id={`answer-${index}`} required maxLength={700} value={answers[index]} onChange={(event) => {
              const answer = event.target.value;
              setAnswers((previous) => previous.map((item, position) => position === index ? answer : item));
            }} autoFocus={index === 0} />
          </div>
        ))}
        <button type="submit" className="primary-button" disabled={answers.some((answer) => !answer.trim())}>
          Continue search <ArrowRight size={17} aria-hidden="true" />
        </button>
      </fieldset>
    </form>
  );
}

function PlanForm({ initial, sending, onResume }) {
  const [plan, setPlan] = useState({ ...initial, titles: initial.titles.join("\n"), radius_km: initial.radius_km ?? "" });
  const titles = plan.titles.split("\n").map((title) => title.trim()).filter(Boolean);
  function set(field, value) {
    setPlan((previous) => ({ ...previous, [field]: value }));
  }
  return (
    <form onSubmit={(event) => {
      event.preventDefault();
      onResume({ plan: {
        ...plan,
        titles,
        days_back: Number(plan.days_back),
        target_count: Number(plan.target_count),
        radius_km: plan.radius_km === "" ? null : Number(plan.radius_km),
      } });
    }}>
      <fieldset disabled={sending}>
        <label htmlFor="title-variants">Title variants</label>
        <textarea id="title-variants" rows={3} required autoFocus value={plan.titles} onChange={(event) => set("titles", event.target.value)} aria-describedby="title-help" />
        <small id="title-help">Use one to four titles, one per line.</small>
        <div className="pair-fields">
          <div><label htmlFor="market">Market</label>
            <select id="market" value={plan.country} onChange={(event) => set("country", event.target.value)}>
              {MARKETS.map((code) => <option key={code} value={code}>{regionNames.of(code.toUpperCase())}</option>)}
            </select>
          </div>
          <div><label htmlFor="search-location">Location</label>
            <input id="search-location" value={plan.location} onChange={(event) => set("location", event.target.value)} placeholder="Whole market" />
          </div>
          <div><label htmlFor="window">Days back</label>
            <input id="window" type="number" min={1} max={365} required value={plan.days_back} onChange={(event) => set("days_back", event.target.value)} />
          </div>
          <div><label htmlFor="radius">City radius (km)</label>
            <input id="radius" type="number" min={1} max={100} value={plan.radius_km} onChange={(event) => set("radius_km", event.target.value)} />
          </div>
          <div><label htmlFor="target">Posting target</label>
            <input id="target" type="number" min={1} max={300} required value={plan.target_count} onChange={(event) => set("target_count", event.target.value)} />
          </div>
        </div>
        <button className="primary-button" type="submit" disabled={titles.length < 1 || titles.length > 4}>
          Approve and collect <ArrowRight size={17} aria-hidden="true" />
        </button>
      </fieldset>
    </form>
  );
}

export default function RunWorkspace({ run, sending, onResume, onRetry }) {
  const waiting = run?.status === "waiting";
  const pending = waiting && run.pending;
  const reviewingPlan = pending?.kind === "search_plan";
  const failed = run?.status === "failed";
  return (
    <section className="run-workspace" aria-labelledby="run-heading">
      {!run ? (
        <div className="idle-banner">
          <div className="idle-copy">
            <h2 id="run-heading">Your market brief</h2>
            <p>Start a search to see who’s hiring, what they pay, and which skills they ask for.</p>
          </div>
          <div className="contours" aria-hidden="true"><CompassRose size={98} weight="thin" /></div>
        </div>
      ) : (
        <div className="panel run-panel">
          <div className={failed ? "run-status failed" : "run-status"} role="status">
            {failed ? <WarningCircle size={18} aria-hidden="true" /> : waiting ? <ListChecks size={18} aria-hidden="true" /> :
              <SpinnerGap className="spinner" size={18} aria-hidden="true" />}
            {failed ? "Run stopped" : waiting ? "Input needed" : STAGES[run.stage] || "Running market scout"}
          </div>
          {waiting ? (
            <>
              <h2 id="run-heading">{reviewingPlan ? "Review the search plan" : "Clarify your request"}</h2>
              {reviewingPlan ? <PlanForm initial={pending.plan} sending={sending} onResume={onResume} /> :
                <ClarificationForm key={pending.questions.join("|")} questions={pending.questions} sending={sending} onResume={onResume} />}
            </>
          ) : failed ? (
            <>
              <h2 id="run-heading">Continue your run</h2><p>{run.error}</p>
              <button type="button" className="secondary-button" onClick={onRetry} disabled={sending}>
                <ArrowsClockwise size={17} aria-hidden="true" /> Retry saved step
              </button>
            </>
          ) : (
            <>
              <h2 id="run-heading">Building your market brief</h2>
              {run.details?.role && <p>{run.details.role} · {run.details.location}</p>}
              <dl className="progress-counts">
                <div><dt>Fetched</dt><dd>{run.raw_count ?? 0}</dd></div>
                <div><dt>Retained</dt><dd>{run.retained_count ?? 0}</dd></div>
                <div><dt>Retries</dt><dd>{run.retry_count ?? 0} / 2</dd></div>
              </dl>
            </>
          )}
        </div>
      )}
      <WorkflowPanel stage={run?.stage} status={run?.status} />
    </section>
  );
}
