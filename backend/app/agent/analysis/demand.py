from collections import Counter
from datetime import UTC, date, datetime

from ..postings import text_key
from ..state import DemandStats, Posting


def demand_stats(postings: list[Posting], as_of: date) -> DemandStats:
    dates: list[date] = []
    employers: Counter[str] = Counter()
    employer_names: dict[str, str] = {}
    for posting in postings:
        employer = posting["employer"]
        if key := text_key(employer):
            employer_names.setdefault(key, employer)
            employers[key] += 1

        try:
            timestamp = datetime.fromisoformat(posting["posted_at"])
        except ValueError:
            continue
        posted = timestamp.astimezone(UTC).date() if timestamp.tzinfo else timestamp.date()
        if posted <= as_of:
            dates.append(posted)

    return {
        "posting_count": len(postings),
        "employer_counts": {
            employer_names[key]: count
            for key, count in sorted(employers.items(), key=lambda item: (-item[1], item[0]))
        },
        "posted_last_7_days": sum((as_of - posted).days < 7 for posted in dates),
        "posted_last_30_days": sum((as_of - posted).days < 30 for posted in dates),
        "unknown_posting_dates": len(postings) - len(dates),
        "oldest_posted_at": min(dates).isoformat() if dates else None,
        "newest_posted_at": max(dates).isoformat() if dates else None,
    }
