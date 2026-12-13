import {
  DownloadSimple, ArrowSquareOut, Buildings, ChartBarHorizontal, CurrencyCircleDollar,
  FileText, MapPin, MagnifyingGlass, TrendUp, WarningCircle,
} from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { downloadUrl } from "./api.js";
import { WorkflowPanel } from "./RunWorkspace.jsx";

const number = new Intl.NumberFormat("en", { maximumFractionDigits: 1 });

function money(value, currency) {
  return new Intl.NumberFormat("en", {
    style: "currency", currency, currencyDisplay: "narrowSymbol", maximumFractionDigits: 0,
  }).format(value);
}

function PostingLink({ source }) {
  return source.url ? <a href={source.url} rel="noreferrer" target="_blank">
    {source.title} <ArrowSquareOut size={14} aria-hidden="true" />
  </a> : <span>{source.title}</span>;
}

function Evidence({ insight, sources }) {
  if (!insight) return null;
  return (
    <details className="evidence">
      <summary>
        <span className={`confidence ${insight.confidence.toLowerCase()}`}>{insight.confidence} confidence</span>
        {number.format(insight.supporting_postings)} supporting {insight.supporting_postings === 1 ? "posting" : "postings"}
      </summary>
      <p>{insight.evidence_reason}</p>
      {insight.posting_ids.length > 0 && <ul>
        {insight.posting_ids.map((id) => {
          const source = sources.get(id);
          return <li key={id}><PostingLink source={source} /><small>{source.employer || id}</small></li>;
        })}
      </ul>}
    </details>
  );
}

function RankedInsights({ title, icon: Icon, entries, sources, empty }) {
  const max = Math.max(1, ...entries.map(({ metrics }) => metrics.postings));
  return (
    <section className="panel result-panel">
      <h3><Icon size={20} aria-hidden="true" /> {title}</h3>
      {!entries.length && <p className="muted">{empty}</p>}
      <div className="ranked-list">
        {entries.map((entry) => <div className="ranked-row" key={entry.title}>
          <div className="ranked-label">
            <span>{entry.title}</span>
            <strong>{number.format(entry.metrics.postings)}
              {entry.metrics.share_percent != null && <small>{number.format(entry.metrics.share_percent)}%</small>}
            </strong>
          </div>
          <div className="ranked-track" aria-hidden="true">
            <div style={{ "--length": `${entry.metrics.postings / max * 100}%` }} />
          </div>
          <Evidence insight={entry} sources={sources} />
        </div>)}
      </div>
    </section>
  );
}

function Salary({ insight, disclosure, sources }) {
  const { currency, p25, median, p75 } = insight.metrics;
  const amounts = [...sources.values()].map((source) => source.annual_pay).filter((value) => value != null);
  const minimum = Math.min(...amounts);
  const maximum = Math.max(...amounts);
  const position = (value) => maximum > minimum ? (value - minimum) / (maximum - minimum) * 100 : 50;
  return (
    <section className="panel result-panel salary-panel">
      <h3><CurrencyCircleDollar size={20} aria-hidden="true" /> Annual pay</h3>
      {median != null ? (
        <>
          <p className="muted">Middle 50% of {insight.supporting_postings} comparable salaries · {currency}</p>
          <div className="salary-track" aria-hidden="true" style={{
            "--start": `${position(p25)}%`,
            "--spread": `${position(p75) - position(p25)}%`,
            "--median": `${position(median)}%`,
          }}><span /><i /></div>
          <dl className="salary-labels">
            <div><dt>25th percentile</dt><dd>{money(p25, currency)}</dd></div>
            <div><dt>Median</dt><dd>{money(median, currency)}</dd></div>
            <div><dt>75th percentile</dt><dd>{money(p75, currency)}</dd></div>
          </dl>
        </>
      ) : <p className="muted">{insight.finding}</p>}
      <Evidence insight={insight} sources={sources} />
      <p className="disclosure">{disclosure.finding}</p>
      <Evidence insight={disclosure} sources={sources} />
    </section>
  );
}

function SourcePostings({ postings }) {
  const [filter, setFilter] = useState("");
  const term = filter.trim().toLowerCase();
  const results = postings.filter((post) => [post.title, post.employer, post.id].some((value) => value.toLowerCase().includes(term)));
  return (
    <section className="panel result-panel">
      <h3>Source postings</h3>
      <div className="input-icon source-search">
        <MagnifyingGlass size={17} aria-hidden="true" />
        <input type="search" aria-label="Filter source postings" placeholder="Filter by title, employer, or ID" value={filter} onChange={(event) => setFilter(event.target.value)} />
      </div>
      <p className="muted" role="status">{results.length} of {postings.length} postings</p>
      {!results.length && <p>No postings match your filter.</p>}
      <ul className="source-list">
        {results.map((source) => <li key={source.id}>
          <div><PostingLink source={source} /><small>{source.employer || "Employer unavailable"}</small></div>
          <small>{source.posted_on || "Date unavailable"}</small>
        </li>)}
      </ul>
    </section>
  );
}

function Recommendations({ brief }) {
  const { recommendations, run_notes } = brief;
  const band = recommendations.salary_band;
  return (
    <section className="panel result-panel recommendations">
      <h3><FileText size={20} aria-hidden="true" /> Recommendations</h3>
      <dl>
        <div><dt>Job title</dt><dd>{recommendations.job_title}</dd></div>
        <div><dt>Annual salary band</dt><dd>{band ? `${money(band.lower, band.currency)}–${money(band.upper, band.currency)} ${band.currency}` : "Insufficient pay evidence"}</dd>
          <small>{recommendations.salary_note}</small></div>
        <div><dt>Skills to lead with</dt><dd>{recommendations.leading_skills.join(", ") || "Insufficient skill evidence"}</dd>
          {recommendations.skills_note && <small>{recommendations.skills_note}</small>}</div>
      </dl>
      <details className="evidence">
        <summary>Run notes</summary>
        <p>{run_notes.raw_postings} fetched · {run_notes.search_retries} retries · target {run_notes.target_postings}</p>
        {run_notes.clarifications.map(({ question, answer }, index) => <p key={index}><strong>{question}</strong><br />{answer}</p>)}
        {[...run_notes.assumptions, ...run_notes.errors].map((note, index) => <p key={index}>{note}</p>)}
      </details>
    </section>
  );
}

export default function BriefView({ run }) {
  const [view, setView] = useState("insights");
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus(); }, []);
  const { brief } = run;
  const sources = new Map(brief.sources.map((source) => [source.id, source]));
  const lookup = (title) => brief.insights.find((entry) => entry.title === title);
  const salary = lookup("Annual pay");
  const volume = lookup("Posting volume");
  const recency = lookup("Recent postings");
  const employers = brief.insights.filter((entry) => entry.category === "Demand" && entry !== volume && entry !== recency);
  const skills = brief.insights.filter((entry) => entry.category === "Skills" && entry.metrics.share_percent != null);
  const outlook = brief.hiring_outlook;
  const partial = brief.run_notes.collection_interrupted;
  return (
    <section className="brief-view" aria-labelledby="brief-heading">
      <div className="brief-banner">
        <div className="brief-title">
          <h2 id="brief-heading" ref={heading} tabIndex={-1}>{brief.role}</h2>
          <p><MapPin size={17} aria-hidden="true" /> {brief.location} <span>·</span> {brief.as_of}</p>
        </div>
        <div className="downloads" aria-label="Download brief">
          <a href={downloadUrl(run.id, "json")} download><DownloadSimple size={16} aria-hidden="true" /> JSON</a>
          <a href={downloadUrl(run.id, "md")} download><DownloadSimple size={16} aria-hidden="true" /> Markdown</a>
        </div>
      </div>
      <div className="panel metric-panel">
        <div><span>Postings analysed</span><strong>{brief.run_notes.postings_analyzed}</strong></div>
        <div><span>Median annual pay</span><strong>{salary.metrics.median == null ? "Unavailable" : money(salary.metrics.median, salary.metrics.currency)}</strong></div>
        <div><span>Hiring outlook</span><strong>{outlook.rating}</strong>{outlook.provisional && <small>Provisional</small>}</div>
      </div>
      {(partial || brief.run_notes.insufficient_data) && <div className="alert" role="status">
        <WarningCircle size={18} aria-hidden="true" />
        {partial
          ? "Collection stopped early. This brief uses the available evidence."
          : `Found ${brief.run_notes.postings_analyzed} of the ${brief.run_notes.target_postings} requested postings.`}
      </div>}
      <div className="view-switch" aria-label="Brief views">
        <button type="button" aria-pressed={view === "insights"} onClick={() => setView("insights")}>Insights</button>
        <button type="button" aria-pressed={view === "sources"} onClick={() => setView("sources")}>Sources <span>{brief.sources.length}</span></button>
      </div>
      {view === "sources" ? <SourcePostings postings={brief.sources} /> : (
        <div className="insights-grid">
          <section className="panel result-panel summary-panel">
            <h3><TrendUp size={20} aria-hidden="true" /> Market summary</h3>
            <p>{brief.summary.join(" ")}</p>
            <p className="outlook-reason">{outlook.reason}</p>
            <Evidence insight={volume} sources={sources} />
            <p className="disclosure">{recency.finding}</p>
            <Evidence insight={recency} sources={sources} />
          </section>
          <RankedInsights title="Top hiring employers" icon={Buildings} entries={employers} sources={sources} empty="The retained postings yielded no named employers." />
          <RankedInsights title="Skills in demand" icon={ChartBarHorizontal} entries={skills} sources={sources} empty="No skills were extracted from the available text." />
          <Salary insight={salary} disclosure={lookup("Pay disclosure")} sources={sources} />
          <Recommendations brief={brief} />
        </div>
      )}
      <WorkflowPanel stage={run.stage} status={run.status} />
    </section>
  );
}
