import { ArrowRight, Briefcase, MapPin } from "@phosphor-icons/react";
import { useState } from "react";

const EXAMPLES = [
  { role: "Data Analyst", location: "Bangalore", label: "Data Analyst · Bangalore" },
  { role: "Engineer", location: "Texas", label: "Engineer · Texas" },
];
const CURRENCIES = ["AUD", "BRL", "CAD", "CHF", "EUR", "GBP", "INR", "MXN", "NZD", "PLN", "SGD", "USD", "ZAR"];

export default function RequestForm({ locked, submitting, savedRequest, preferences, onSavePreferences, onSubmit }) {
  const [role, setRole] = useState("");
  const [location, setLocation] = useState("");
  const [details, setDetails] = useState("");
  const [review, setReview] = useState(null);
  const [currency, setCurrency] = useState(null);
  const [savedStatus, setSavedStatus] = useState("");
  const [saving, setSaving] = useState(false);
  const selectedCurrency = currency ?? preferences?.currency ?? "";
  const shouldReview = review ?? preferences?.review_plan ?? false;
  const defaults = { currency: selectedCurrency || null, review_plan: shouldReview };

  async function saveDefaults() {
    setSaving(true);
    setSavedStatus("");
    try {
      await onSavePreferences(defaults);
      setSavedStatus("Defaults saved for this browser.");
    } catch (error) {
      setSavedStatus(error.message);
    } finally {
      setSaving(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    if (!role.trim() || !location.trim()) return;
    onSubmit({
      request: [`${role.trim()}, ${location.trim()}`, details.trim()].filter(Boolean).join(". "),
      ...defaults,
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
          <details className="request-defaults">
            <summary>Search preferences</summary>
            <label htmlFor="currency">Preferred currency</label>
            <select id="currency" value={selectedCurrency} onChange={(event) => {
              setCurrency(event.target.value);
              setSavedStatus("");
            }} aria-describedby="currency-help">
              <option value="">Market currency</option>
              {[...new Set([...CURRENCIES, selectedCurrency].filter(Boolean))].map((value) => <option key={value}>{value}</option>)}
            </select>
            <small id="currency-help">Salary figures use the market’s currency.</small>
            <label className="checkbox-row">
              <input type="checkbox" checked={shouldReview} onChange={(event) => {
                setReview(event.target.checked);
                setSavedStatus("");
              }} />
              <span>Review the search plan first</span>
            </label>
            <button type="button" className="secondary-button" disabled={saving} onClick={saveDefaults}>
              {saving ? "Saving…" : "Save defaults"}
            </button>
            {savedStatus && <p className="preference-status" role="status">{savedStatus}</p>}
          </details>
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
