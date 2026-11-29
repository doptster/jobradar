"""Resume -> single-file, ATS-friendly HTML with print CSS (browser "Save as PDF").

Plain semantic HTML, one column, real text (no images/tables) — what ATS parsers read
best. No system PDF libraries needed.
"""

from __future__ import annotations

from html import escape

from .models import Resume

CSS = """
@page { size: A4; margin: 16mm 16mm; }
body { font: 10.5pt/1.4 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
       color: #111; max-width: 780px; margin: 24px auto; padding: 0 16px; }
h1 { font-size: 20pt; margin: 0; } .headline { color: #444; margin: 2px 0 6px; }
.contact { color: #444; font-size: 9.5pt; }
h2 { font-size: 11pt; text-transform: uppercase; letter-spacing: .06em;
     border-bottom: 1px solid #999; margin: 16px 0 6px; padding-bottom: 2px; }
.role { margin: 8px 0 2px; display: flex; justify-content: space-between; gap: 12px; }
.role b { font-weight: 600; } .dates { color: #444; white-space: nowrap; }
ul { margin: 2px 0 6px 18px; padding: 0; } li { margin: 1px 0; }
@media print { body { margin: 0; padding: 0; } }
"""


def render_html(r: Resume, title: str | None = None) -> str:
    e = escape
    parts = [
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{e(title or r.name or 'Resume')}</title><style>{CSS}</style></head><body>",
        f"<h1>{e(r.name)}</h1>",
    ]
    if r.headline:
        parts.append(f"<div class='headline'>{e(r.headline)}</div>")
    if r.contact:
        parts.append(f"<div class='contact'>{' · '.join(e(c) for c in r.contact)}</div>")
    if r.summary:
        parts.append(f"<h2>Summary</h2><p>{e(r.summary)}</p>")
    if r.skills:
        parts.append(f"<h2>Skills</h2><p>{e(', '.join(r.skills))}</p>")
    if r.experience:
        parts.append("<h2>Experience</h2>")
        for role in r.experience:
            dates = " – ".join(x for x in (role.start, role.end) if x)
            company = f", {e(role.company)}" if role.company else ""
            parts.append(
                f"<div class='role'><span><b>{e(role.title)}</b>{company}</span>"
                f"<span class='dates'>{e(dates)}</span></div>"
            )
            if role.bullets:
                parts.append("<ul>" + "".join(f"<li>{e(b)}</li>" for b in role.bullets) + "</ul>")
    if r.education:
        parts.append("<h2>Education</h2>" + "".join(f"<p>{e(x)}</p>" for x in r.education))
    for sec, lines in r.other.items():
        parts.append(f"<h2>{e(sec.title())}</h2>" + "".join(f"<p>{e(x)}</p>" for x in lines))
    parts.append("</body></html>")
    return "".join(parts)
