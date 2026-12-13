import re
from html import escape
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile

from .brief_schema import Category, Insight, MarketBrief, SourcePosting

CATEGORIES: tuple[Category, ...] = ("Demand", "Compensation", "Skills")
STYLES = """
  :root { color-scheme: light; color: #17231f; background: #f3f6f2; font: 16px/1.55 system-ui, sans-serif; }
  body { max-width: 58rem; margin: 0 auto; padding: clamp(1rem, 5vw, 4rem); }
  h1, h2, h3 { line-height: 1.2; }
  h1 { font-size: clamp(2rem, 6vw, 3.5rem); margin-bottom: .5rem; }
  h2 { font-size: 1.45rem; }
  h3 { font-size: 1.05rem; margin-bottom: .35rem; }
  a { color: #215942; text-underline-offset: .2em; }
  nav { display: flex; flex-wrap: wrap; gap: 1rem; }
  .card { background: #fff; border: 1px solid #d8e1d9; border-radius: .7rem; margin: 1rem 0; padding: 1.25rem; }
  article + article { border-top: 1px solid #e0e8df; margin-top: 1rem; padding-top: .3rem; }
  article p { margin: .3rem 0 .55rem; }
  details { margin: .35rem 0; }
  summary { cursor: pointer; font-weight: 600; }
  small, .meta { color: #455950; }
  footer { margin-top: 2rem; }
  li { overflow-wrap: anywhere; }
  @media print { nav, footer { display: none; } .card { break-inside: avoid; } }
"""


def markdown_text(value: str) -> str:
    line = " ".join(value.splitlines())
    return re.sub(r"([\\`*_\[\]])", r"\\\1", escape(line, quote=False))


def posting_count(count: int, descriptor: str = "") -> str:
    noun = "posting" if count == 1 else "postings"
    return f"{count} {descriptor} {noun}" if descriptor else f"{count} {noun}"


def confidence_label(insight: Insight) -> str:
    return f"{insight.confidence} confidence · {posting_count(insight.supporting_postings, 'supporting')}"


def concluding_sections(brief: MarketBrief) -> list[tuple[str, list[str]]]:
    recommendations = brief.recommendations
    recs = [f"Suggested title · {recommendations.job_title}"]
    if band := recommendations.salary_band:
        recs.append(f"Suggested salary · {band.currency} {band.lower:,.0f}–{band.upper:,.0f} per year.")
    recs.append(recommendations.salary_note)
    if recommendations.leading_skills:
        recs.append(f"Lead with · {', '.join(recommendations.leading_skills)}.")
        if recommendations.skills_note:
            recs.append(recommendations.skills_note)
    else:
        recs.append("The sample yielded no skills to lead with.")
    outlook = brief.hiring_outlook
    rating = outlook.rating + (" (provisional)" if outlook.provisional else "")
    run = brief.run_notes
    notes = [
        f"Request · {run.request}",
        f"Analysed {run.postings_analyzed} of {run.raw_postings} fetched postings. "
        f"Target {run.target_postings}. Search retries {run.search_retries}.",
        *[f"Asked · {item.question} Answer · {item.answer}" for item in run.clarifications],
        *run.assumptions,
        *run.errors,
    ]
    return [("Recommendations", recs), ("Hiring outlook", [rating, outlook.reason]), ("Run notes", notes)]


def markdown_source(source: SourcePosting) -> str:
    label = markdown_text(source.id)
    return f"[{label}](<{source.url}>)" if source.url else label


def render_markdown(brief: MarketBrief) -> str:
    lines = [
        f"# {markdown_text(brief.role)} in {markdown_text(brief.location)}",
        "",
        f"Market brief as of {brief.as_of.isoformat()}",
        "",
        "## Summary",
        "",
        " ".join(markdown_text(sentence) for sentence in brief.summary),
    ]
    sources = {source.id: source for source in brief.sources}
    for category in CATEGORIES:
        lines.extend(["", f"## {category}", ""])
        for insight in (item for item in brief.insights if item.category == category):
            lines.append(
                f"- **{markdown_text(insight.title)}.** {markdown_text(insight.finding)} "
                f"*{confidence_label(insight)}.*"
            )
            ids = [markdown_source(sources[key]) for key in islice(insight.posting_ids, 3)]
            if ids:
                suffix = " and more in [brief.json](brief.json)" if len(insight.posting_ids) > 3 else ""
                lines.append(f"  Evidence · {', '.join(ids)}{suffix}.")
    for title, items in concluding_sections(brief):
        lines.extend(["", f"## {title}", "", *[f"- {markdown_text(item)}" for item in items]])
    lines.extend(["", "Source data from [the Adzuna API](https://developer.adzuna.com/).", ""])
    return "\n".join(lines)


def html_source(source: SourcePosting) -> str:
    label = f"{source.title} · {source.id}"
    if source.employer:
        label += f" · {source.employer}"
    if source.url:
        return f'<a href="{escape(str(source.url), quote=True)}">{escape(label)}</a>'
    return escape(label)


def render_html(brief: MarketBrief) -> str:
    title = escape(f"{brief.role} in {brief.location}")
    sources = {source.id: source for source in brief.sources}
    cards = ['<section class="card"><h2>Summary</h2><p>'
             + " ".join(escape(line) for line in brief.summary) + "</p></section>"]
    for category in CATEGORIES:
        articles = []
        for insight in (item for item in brief.insights if item.category == category):
            links = "".join(f"<li>{html_source(sources[key])}</li>" for key in insight.posting_ids)
            evidence = (
                f"<details><summary>Evidence · {posting_count(insight.supporting_postings)}</summary>"
                f"<p>{escape(insight.evidence_reason)}</p><ul>{links}</ul></details>"
                if links else ""
            )
            articles.append(
                f"<article><h3>{escape(insight.title)}</h3><p>{escape(insight.finding)}</p>"
                f"<p><small>{confidence_label(insight)}</small></p>{evidence}</article>"
            )
        cards.append(f'<section class="card"><h2>{category}</h2>{"".join(articles)}</section>')
    for heading, lines in concluding_sections(brief):
        body = "".join(f"<p>{escape(line)}</p>" for line in lines)
        cards.append(f'<section class="card"><h2>{heading}</h2>{body}</section>')
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Talent Market Scout</title><style>{STYLES}</style></head>
<body>
<header><h1>{title}</h1><p class="meta">Market brief as of {brief.as_of.isoformat()}</p>
<nav aria-label="Report downloads"><a href="brief.json" download>Download JSON</a>
<a href="brief.md" download>Download Markdown</a></nav></header>
<main>{"".join(cards)}</main>
<footer>Source data from <a href="https://developer.adzuna.com/">the Adzuna API</a>.</footer>
</body></html>
"""


def export_brief(brief: MarketBrief, directory: Path) -> None:
    documents = {
        "brief.json": brief.model_dump_json(indent=2) + "\n",
        "brief.md": render_markdown(brief),
        "brief.html": render_html(brief),
    }
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in documents.items():
        temporary = NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=directory, delete=False
        )
        path = Path(temporary.name)
        try:
            with temporary:
                temporary.write(content)
            path.replace(directory / name)
        finally:
            path.unlink(missing_ok=True)
