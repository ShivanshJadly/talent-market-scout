import { ArrowRight, Briefcase, MapPin } from "@phosphor-icons/react";
import { useState } from "react";

const EXAMPLES = [
  { role: "Data Analyst", location: "Bangalore", label: "Data Analyst · Bangalore" },
  { role: "Engineer", location: "Texas", label: "Engineer · Texas" },
];

export default function RequestForm({ locked, submitting, savedRequest, onSubmit }) {
  const [role, setRole] = useState("");
  const [location, setLocation] = useState("");
  const [details, setDetails] = useState("");
  const [review, setReview] = useState(false);

  function submit(event) {
    event.preventDefault();
    if (!role.trim() || !location.trim()) return;
    onSubmit({
      request: [`${role.trim()}, ${location.trim()}`, details.trim()].filter(Boolean).join(". "),
      review_plan: review,
    });
  }

  return (
    <aside className="panel request-panel" aria-labelledby="request-heading">
      <h2 id="request-heading">Hiring request</h2>
      <p className="panel-intro">Set the role and location you want to research.</p>
      {savedRequest && !role && !location && <div className="saved-request">
        <strong>Saved request</strong><p>{savedRequest}</p>
      </div>}
      {(!locked || role || location || !savedRequest) && <form onSubmit={submit}>
        <fieldset disabled={locked}>
          <label htmlFor="role">Role</label>
          <div className="input-icon">
            <Briefcase size={17} aria-hidden="true" />
            <input id="role" required maxLength={140} value={role} onChange={(event) => setRole(event.target.value)} placeholder="e.g. Data Analyst" />
          </div>
          <label htmlFor="location">Location</label>
          <div className="input-icon">
            <MapPin size={17} aria-hidden="true" />
            <input id="location" required maxLength={140} value={location} onChange={(event) => setLocation(event.target.value)} placeholder="e.g. Bangalore" />
          </div>
          <label htmlFor="details">Hiring details <span className="optional">Optional</span></label>
          <textarea id="details" rows={3} maxLength={1900} value={details} onChange={(event) => setDetails(event.target.value)} placeholder="Seniority, work mode, or currency" />
          <label className="checkbox-row">
            <input type="checkbox" checked={review} onChange={(event) => setReview(event.target.checked)} />
            <span>Review the search plan first</span>
          </label>
          <button className="primary-button request-submit" type="submit" disabled={!role.trim() || !location.trim()}>
            {submitting ? "Starting run…" : "Run market scout"} <ArrowRight size={17} aria-hidden="true" />
          </button>
        </fieldset>
      </form>}
      {!locked && <div className="examples">
        <span>Try an example</span>
        <div>
          {EXAMPLES.map((example) => <button key={example.label} type="button" className="example-button" onClick={() => {
            setRole(example.role);
            setLocation(example.location);
          }}>{example.label}</button>)}
        </div>
      </div>}
    </aside>
  );
}
