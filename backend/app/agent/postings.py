"""Convert raw Adzuna ads to the posting records used for analysis."""

import hashlib
import html
import math
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit

from .state import Posting, ScoutState

MARKUP = re.compile(r"</?[a-z][^<>]*>|<!--.*?-->", re.IGNORECASE | re.DOTALL)
HIDDEN_MARKUP = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)


def clean_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    visible = HIDDEN_MARKUP.sub(" ", html.unescape(value))
    return " ".join(MARKUP.sub(" ", visible).split())


def text_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"[^\W_]+[+#]*", normalized))


def salary_amount(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        amount = float(value)
    except (ValueError, OverflowError):
        return None
    return amount if math.isfinite(amount) and amount > 0 else None


def source_url_key(value: str) -> str:
    try:
        url = urlsplit(value)
        if url.scheme not in {"http", "https"} or not url.hostname:
            return ""
    except ValueError:
        return ""
    adzuna_link = url.hostname.removeprefix("www.").startswith("adzuna.")
    tracking = set()
    if adzuna_link and re.search(r"(?:/details/|/land/ad/)\d+/?$", url.path):
        tracking = {"se", "v"}
    query = [
        (key, val) for key, val in parse_qsl(url.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key not in tracking
    ]
    return f"{url.netloc.lower()}{url.path.rstrip('/')}?{urlencode(sorted(query))}"


def filter_postings(state: ScoutState) -> dict[str, object]:
    titles = [*state["plan"]["titles"], state.get("details", {}).get("role", "")]
    wanted_titles = {text_key(title) for title in titles} - {""}
    postings: list[Posting] = []
    seen: set[tuple[str, str]] = set()
    counts = {"unusable": 0, "unrelated": 0, "duplicate": 0, "missing_salary": 0}

    for raw in state["raw_postings"]:
        title = clean_text(raw.get("title"))
        title_key = text_key(title)
        raw_id = raw.get("id")
        source_id = str(raw_id).strip() if type(raw_id) in {str, int} else ""
        raw_url = raw.get("redirect_url")
        url = raw_url.strip() if isinstance(raw_url, str) else ""
        url_key = source_url_key(url)
        if not title_key or not (source_id or url_key):
            counts["unusable"] += 1
            continue
        if not any(f" {wanted} " in f" {title_key} " for wanted in wanted_titles):
            counts["unrelated"] += 1
            continue

        company = raw.get("company")
        employer = clean_text(company.get("display_name") if isinstance(company, dict) else company)
        area = raw.get("location")
        location = clean_text(area.get("display_name") if isinstance(area, dict) else area)
        description = clean_text(raw.get("description"))
        posting_id = source_id or "url:" + hashlib.sha256(url_key.encode()).hexdigest()
        keys = {("id", posting_id)}
        if url_key:
            keys.add(("url", url_key))
        if employer and location and len(description) >= 80:
            fingerprint = "\x1f".join(text_key(field) for field in (
                title, employer, location, description
            ))
            keys.add(("content", fingerprint))
        duplicate = bool(seen.intersection(keys))
        seen.update(keys)
        if duplicate:
            counts["duplicate"] += 1
            continue

        minimum = salary_amount(raw.get("salary_min"))
        maximum = salary_amount(raw.get("salary_max"))
        if minimum is None and maximum is None:
            counts["missing_salary"] += 1
        prediction = str(raw.get("salary_is_predicted")).strip().lower()
        currency = clean_text(raw.get("salary_currency")).upper()
        postings.append({
            "id": posting_id,
            "title": title,
            "description": description,
            "employer": employer,
            "location": location,
            "url": url if url_key else "",
            "posted_at": clean_text(raw.get("created")),
            "salary_min": minimum,
            "salary_max": maximum,
            "currency": currency or None,
            "pay_period": clean_text(raw.get("salary_period")).lower() or None,
            "salary_predicted": {"0": False, "false": False, "1": True, "true": True}.get(prediction),
        })

    return {"postings": postings, "filter_counts": counts}
