"""Build the git-labnote showcase page.

    python3 build.py

Writes dist/index.html. Everything in the interactive demo is read at build
time from ../examples: the three raw sample transcripts and the files
git-labnote generated from them. Sensitive spans are found with the tool's own
redaction patterns, and the build stops if the spans it marks disagree with the
redaction audit the tool recorded, or if a committed file contains a leak.

build_pdf.py and build_video_frames.py import the loaders, the palette and the
shared pieces of markup from this file so the three outputs cannot drift.
"""

import html
import json
import re
import sys
import textwrap
from pathlib import Path

SITE = Path(__file__).resolve().parent
REPO = SITE.parent
EXAMPLES = REPO / "examples"
DIST = SITE / "dist"
POSTHOG = Path("/Users/keef/Space/analytics/posthog.html")
PROPOSAL_MD = Path("/Users/keef/Space/research/funding-us-2026-12/applications/git-labnote-catalyst-proposal.md")

sys.path.insert(0, str(REPO))
from labnote.adapters import load_session  # noqa: E402
from labnote.redact import (  # noqa: E402
    EMAIL_PATTERN,
    HOME_PATH_PATTERNS,
    IPV4_PATTERN,
    SECRET_PATTERNS,
    _is_redactable_ipv4,
    load_ignore_patterns,
    redact_text,
    scan_leaks,
)

DEMOS = [
    {"key": "climate", "field": "Climate", "agent": "Claude Code", "session": "sample_claude_session.jsonl", "out": "out-climate"},
    {"key": "bio", "field": "Bioinformatics", "agent": "Codex CLI", "session": "sample_codex_rnaseq.jsonl", "out": "out-bio"},
    {"key": "econ", "field": "Economics", "agent": "Cursor", "session": "sample_cursor_econ.md", "out": "out-econ"},
]
KINDS = ["secrets", "emails", "paths", "ips", "custom"]
QUICKSTART = ["labnote init --repo . --hook", "labnote capture --repo .", "labnote verify --repo ."]
CHAPTERS = [
    "The problem",
    "A raw session",
    "Init and capture",
    "The local redactor",
    "PROVENANCE.md",
    "RO-Crate 1.1",
    "CI leak gate",
    "Journal disclosure",
    "Open licences",
]

FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Mono:wght@400;600;700'
    "&family=Libre+Franklin:wght@400;500;600;700&family=STIX+Two+Text:ital,wght@0,400;0,500;0,600;1,400;1,500"
    '&display=swap" rel="stylesheet">'
)

TOKENS = """
:root{--paper:#FAF8F3;--sheet:#FFFFFF;--ink:#16181D;--slate:#525866;--rule:#E4DDD0;--cobalt:#1D4ED8;--crimson:#B91C1C;--green:#15803D;
--serif:"STIX Two Text",Georgia,"Times New Roman",serif;--sans:"Libre Franklin",system-ui,-apple-system,"Segoe UI",sans-serif;
--mono:"Atkinson Hyperlegible Mono",ui-monospace,"SF Mono",Menlo,monospace}
*,*::before,*::after{box-sizing:border-box}
.leak{font-family:var(--mono);font-size:.92em;color:var(--crimson);background:rgba(185,28,28,.07);text-decoration:underline;
text-decoration-thickness:2px;text-underline-offset:3px;padding:1px 2px;overflow-wrap:anywhere;-webkit-box-decoration-break:clone;box-decoration-break:clone}
.leak.is-red,.bar{font-family:var(--mono);font-size:.86em;font-weight:600;letter-spacing:.02em;color:var(--paper);background:var(--ink);
text-decoration:none;padding:2px 5px;white-space:nowrap}
.jk{color:var(--cobalt)}.jk.kw{color:var(--ink);font-weight:600}.js{color:var(--ink)}.jp{color:var(--slate)}.jb{color:var(--slate);font-weight:600}
"""

MARK = (
    '<svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">'
    '<rect x="1.5" y="1.5" width="19" height="19" fill="#FFFFFF" stroke="#16181D" stroke-width="1.5"/>'
    '<path d="M7 1.5v19" stroke="#B91C1C" stroke-width="1.2"/>'
    '<rect x="10" y="6" width="8" height="3.4" fill="#16181D"/>'
    '<path d="M10 13.2h6.5M10 16.4h4" stroke="#1D4ED8" stroke-width="1.5"/></svg>'
)


def esc(text):
    return html.escape(str(text), quote=True)


# ---------------------------------------------------------------- redaction

_OPEN, _CLOSE, _BASE = "", "", 0xE100


def mark_leaks(text, extra=()):
    """Split text into (kind, raw, redacted) segments; kind is None for plain text.

    This walks the redactor's own patterns in the redactor's own order, so the
    spans it marks are the ones `labnote capture` replaces. The last line checks
    that against `redact_text` itself.
    """
    found = []

    def stash(kind, raw, red):
        found.append((kind, raw, red))
        return f"{_OPEN}{chr(_BASE + len(found) - 1)}{_CLOSE}"

    def token(match):
        raw = match.group(0)
        bearer = re.match(r"(?i)bearer\s+", raw)
        if bearer:
            return "Bearer " + stash("secrets", raw[bearer.end():], "[REDACTED_SECRET]")
        return stash("secrets", raw, "[REDACTED_SECRET]")

    def assignment(match):
        if match.group(3).startswith((_OPEN, "[REDACTED")):
            return match.group(0)
        return match.group(1) + match.group(2) + stash("secrets", match.group(3), "[REDACTED_SECRET]") + match.group(4)

    out = text
    for pattern in SECRET_PATTERNS[:-1]:
        out = pattern.sub(token, out)
    out = SECRET_PATTERNS[-1].sub(assignment, out)
    out = EMAIL_PATTERN.sub(lambda m: stash("emails", m.group(0), "[REDACTED_EMAIL]"), out)
    for pattern in HOME_PATH_PATTERNS:
        out = pattern.sub(lambda m: stash("paths", m.group(0), "~"), out)
    out = IPV4_PATTERN.sub(
        lambda m: stash("ips", m.group(1), "[REDACTED_IP]") if _is_redactable_ipv4(m.group(1)) else m.group(0), out
    )
    for raw_pattern in extra:
        out = re.sub(raw_pattern, lambda m: stash("custom", m.group(0), "[REDACTED_CUSTOM]"), out)

    segments = []
    for part in re.split(f"({_OPEN}.{_CLOSE})", out):
        if part.startswith(_OPEN):
            segments.append(found[ord(part[1]) - _BASE])
        elif part:
            segments.append((None, part, part))
    if "".join(s[2] for s in segments) != redact_text(text, list(extra))[0]:
        sys.exit(f"marked spans disagree with labnote.redact for: {text[:60]!r}")
    return segments


def segments_html(segments, redacted=False):
    """Render marked text. Raw spans carry both states so the page can flip them."""
    out = []
    for kind, raw, red in segments:
        if kind is None:
            out.append(esc(raw))
        else:
            cls, shown = ("leak is-red", red) if redacted else ("leak", raw)
            out.append(
                f'<span class="{cls}" data-kind="{kind}" data-raw="{esc(raw)}" data-red="{esc(red)}">{esc(shown)}</span>'
            )
    return "".join(out)


def bars(text):
    """Escape committed text and draw each [REDACTED_X] marker as a redaction bar."""
    return re.sub(r"\[REDACTED_[A-Z]+\]", lambda m: f'<span class="bar">{m.group(0)}</span>', esc(text))


def count_kinds(turns):
    return {k: sum(1 for _, segs in turns for s in segs if s[0] == k) for k in KINDS}


def tail_from_leak(segments):
    """The sentence holding the first leak, and everything after it."""
    first = next((i for i, s in enumerate(segments) if s[0]), None)
    if first is None:
        return segments
    lead = "".join(s[1] for s in segments[:first])
    cut = max(lead.rfind(". "), lead.rfind("? ")) + 2
    if cut < 2:
        return segments
    return [(None, lead[cut:], lead[cut:])] + segments[first:]


# ---------------------------------------------------------------- loading


def load_demo(cfg):
    out = EXAMPLES / cfg["out"]
    extra = load_ignore_patterns(out)
    session = load_session(EXAMPLES / cfg["session"])
    records = json.loads((out / ".labnote" / "records.json").read_text())
    crate_text = (out / "ro-crate-metadata.json").read_text()
    provenance = (out / "PROVENANCE.md").read_text()
    record = records[-1]
    turns = [(t, mark_leaks(t.text, extra)) for t in session.turns if t.text.strip()]

    counts = count_kinds(turns)
    if counts != record["redaction_counts"]:
        sys.exit(f"{cfg['out']}: marked {counts}, but the recorded audit says {record['redaction_counts']}")
    leaks = scan_leaks(provenance, extra) + scan_leaks(crate_text, extra)
    if leaks:
        sys.exit(f"{cfg['out']}: committed files leak: {leaks}")
    if record["commit_sha"] not in provenance:
        sys.exit(f"{cfg['out']}: PROVENANCE.md and records.json disagree on the commit")

    return {
        **cfg,
        "session_obj": session,
        "turns": turns,
        "counts": counts,
        "total": sum(counts.values()),
        "record": record,
        "records": records,
        "crate": json.loads(crate_text),
        "provenance": provenance,
        "disclosure": (out / "disclosure.txt").read_text(),
        "repo_name": json.loads((out / ".labnote.json").read_text())["repo_name"],
        "leaks_found": len(leaks),
    }


def split_disclosure(text):
    """`labnote disclosure` output as (paragraph, checklist, CITATION.cff lines).

    The paragraph comes first. Every later block is a title line ending in a
    colon and then indented lines. The checklist is (title, lines), or None for
    output from a version of the tool that does not print one.
    """
    para, *blocks = re.split(r"\n\s*\n", text.strip())
    titled = {}
    for block in blocks:
        title, _, body = block.partition("\n")
        titled[title.strip().rstrip(":")] = textwrap.dedent(body).strip()
    cff = next((body for title, body in titled.items() if title.startswith("CITATION.cff")), None)
    checks = next(((title, body.splitlines()) for title, body in titled.items() if "checklist" in title.lower()), None)
    if cff is None:
        sys.exit("disclosure.txt has no CITATION.cff block")
    return para.strip(), checks, cff


def inline_md(text, new_tab=False):
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*(.+?)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    attrs = ' target="_blank" rel="noopener"' if new_tab else ""
    return re.sub(r"\[(.+?)\]\((.+?)\)", rf'<a href="\2"{attrs}>\1</a>', text)


def proposal_blocks():
    """The proposal as (kind, payload) blocks, in order. Kinds: h1, meta, h2, p, ul, table."""
    blocks = []
    for block in re.split(r"\n\s*\n", PROPOSAL_MD.read_text().strip()):
        lines = block.split("\n")
        if block.startswith("# "):
            blocks.append(("h1", block[2:].strip()))
        elif block.startswith("## "):
            blocks.append(("h2", block[3:].strip()))
        elif block.startswith("|"):
            blocks.append(("table", [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]))
        elif block.startswith("- "):
            blocks.append(("ul", [ln[2:].strip() for ln in lines]))
        elif not any(kind == "h2" for kind, _ in blocks):
            blocks.append(("meta", lines))
        else:
            blocks.append(("p", " ".join(lines)))
    return blocks


LICENCE = r"(?:Apache 2\.0|CC BY 4\.0|CC0)(?: on \w+)?(?: with DOI)?"
MONTH = r"\*\*([A-Z][a-z]+) (\d{4})\.\*\* (.+)"


def proposal_list(pattern, what):
    """The first bullet list in the proposal whose every item matches `pattern`.

    The lists are found by what they contain, not by their heading, because
    the proposal's headings and wording are still being edited.
    """
    for kind, payload in proposal_blocks():
        if kind == "ul" and all(re.search(pattern, item) for item in payload):
            return payload
    sys.exit(f"the proposal has no {what}")


def comparison():
    rows = [
        [c.strip() for c in line.strip().strip("|").split("|")]
        for line in (REPO / "README.md").read_text().splitlines()
        if line.startswith("|")
    ]
    return rows[0], rows[2:]


# ---------------------------------------------------------------- JSON-LD


def json_lines(value, depth=0, key=None, last=True, parent=None):
    """Pretty-print JSON as (depth, html) lines, with the sign-off values marked live."""
    comma = "" if last else '<span class="jp">,</span>'
    head = ""
    if key is not None:
        kw = " kw" if key.startswith("@") else ""
        head = f'<span class="jk{kw}">"{esc(key)}"</span><span class="jp">: </span>'
    if isinstance(value, (dict, list)) and value:
        opener, closer = ("{", "}") if isinstance(value, dict) else ("[", "]")
        yield depth, f'{head}<span class="jp">{opener}</span>'
        items = list(value.items()) if isinstance(value, dict) else [(None, v) for v in value]
        for i, (k, v) in enumerate(items):
            yield from json_lines(v, depth + 1, k, i == len(items) - 1, value)
        yield depth, f'<span class="jp">{closer}</span>{comma}'
        return
    if isinstance(value, str):
        if key == "actionStatus" and "/" in value:
            base, _, status = value.rpartition("/")
            body = f'"{esc(base)}/<span data-live="status">{esc(status)}</span>"'
        else:
            body = bars(json.dumps(value, ensure_ascii=False))
        cell = f'<span class="js">{body}</span>'
    elif isinstance(value, bool):
        live = ' data-live="verified"' if key == "value" and isinstance(parent, dict) and parent.get("name") == "humanVerified" else ""
        cell = f'<span class="jb"{live}>{json.dumps(value)}</span>'
    else:
        cell = f'<span class="jb">{esc(json.dumps(value))}</span>'
    yield depth, head + cell + comma


def json_html(value):
    return "".join(
        f'<div class="jl{" live" if "data-live" in line else ""}" style="--i:{depth}">{line}</div>'
        for depth, line in json_lines(value)
    )


# ---------------------------------------------------------------- page parts

ICON_DOWN = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M8 2v11M3.5 8.5 8 13l4.5-4.5"/></svg>'
ICON_PLAY = '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.2v11.6l9.4-5.8z" fill="currentColor"/></svg>'
ICON_DOC = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M3.5 1.5h6l3 3v10h-9zM9.5 1.5v3h3M6 8.5h4M6 11.5h4"/></svg>'
ICON_BAR = '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><rect x="1" y="5" width="14" height="6" fill="currentColor"/></svg>'


def quickstart_html():
    lines = []
    for cmd in QUICKSTART:
        prog, sub, *flags = cmd.split(" ")
        lines.append(
            f'<span class="p">$ </span><span class="c">{prog}</span> <span class="s">{sub}</span> <span class="f">{esc(" ".join(flags))}</span>'
        )
    return "\n".join(lines)


def turn_html(turn, segments, agent):
    who = "User" if turn.role == "user" else agent
    time = f"<span>{turn.timestamp[11:16]} UTC</span>" if turn.timestamp else ""
    return f'<div class="turn"><div class="who"><b>{esc(who)}</b>{time}</div><div class="say">{segments_html(segments)}</div></div>'


def provenance_html(d):
    r, md = d["record"], d["provenance"].splitlines()
    title = md[0].lstrip("# ").strip()
    note = next(line for line in md[1:] if line.strip())
    metrics = []
    for line in md:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 2 and cells[0] != "Metric" and not cells[0].startswith("-"):
            value = re.sub(r"^(\d+)( / \d+)$", r'<span data-live="count">\1</span>\2', esc(cells[1]))
            metrics.append(f"<div><dt>{esc(cells[0])}</dt><dd>{value}</dd></div>")
    files = ", ".join(f"<code>{esc(f)}</code>" for f in r["files_changed"]) or "none detected"
    audit = ", ".join(f"{k}={r['redaction_counts'][k]}" for k in KINDS)

    def items(values):
        return "<ul>" + "".join(f"<li>{bars(v)}</li>" for v in values) + "</ul>"

    checked = " checked" if r["human_verified"] else ""
    return f"""<div class="prov">
<h4 class="prov-title">{esc(title)}</h4>
<p class="prov-note">{inline_md(note)}</p>
<dl class="metrics">{"".join(metrics)}</dl>
<h5 class="entry-head"><span class="sha">{esc(r["commit_sha"])}</span>{esc(r["commit_subject"])}</h5>
<dl class="rows">
<dt>Recorded</dt><dd><code>{esc(r["recorded_at"])}</code></dd>
<dt>Agents</dt><dd>{esc(", ".join(r["agents"]))}</dd>
<dt>Models</dt><dd>{esc(", ".join(r["models"]))}</dd>
<dt>Files changed</dt><dd>{files}</dd>
<dt>Intent</dt><dd>{bars(r["intent_summary"])}</dd>
<dt>Key decisions</dt><dd>{items(r["key_decisions"])}</dd>
<dt>Alternatives rejected</dt><dd>{items(r["alternatives_rejected"])}</dd>
<dt>Redaction audit</dt><dd><code>{esc(audit)}</code></dd>
</dl>
<label class="signoff"><input type="checkbox"{checked}><span><strong>Human verified scientific logic and outputs</strong>
<small>The one line the tool never fills in. Tick it and the archive metadata and the journal disclosure change with it.</small></span></label>
<div class="wired">
<button type="button" class="wire" data-goto="crate"><span class="wire-file">ro-crate-metadata.json</span><span class="wire-val">actionStatus: <b data-live="status">PotentialActionStatus</b>, humanVerified: <b data-live="verified">false</b></span></button>
<button type="button" class="wire" data-goto="disc"><span class="wire-file">Journal Disclosure</span><span class="wire-val">marked <b data-live="count">0</b> of {len(d["records"])} recorded entries as verified</span></button>
</div>
</div>"""


def crate_html(d):
    graph = d["crate"]["@graph"]
    return f"""<div class="crate-bar"><span><b>RO-Crate 1.1</b> JSON-LD</span><span>{len(graph)} graph entities</span>
<span>actionStatus: <b data-live="status">PotentialActionStatus</b></span><span>humanVerified: <b data-live="verified">false</b></span></div>
<div class="json" tabindex="0" aria-label="ro-crate-metadata.json">{json_html(d["crate"])}</div>"""


def disclosure_html(d):
    k = d["key"]
    para, checks, cff = split_disclosure(d["disclosure"])
    para_html, n = re.subn(r"(marked )(\d+)( of \d+)", r'\1<b data-live="count">\2</b>\3', esc(para))
    if n != 1:
        sys.exit(f"{d['out']}: disclosure.txt has no 'marked X of N' sentence")
    checklist = ""
    if checks:
        rows = []
        for line in checks[1]:
            mark, text = line[:3], esc(line[3:].strip())
            text, live = re.subn(r"\((\d+)(/\d+ entries signed off\))", r'(<b data-live="count">\1</b>\2', text)
            rows.append(f'<div class="ck"><span class="cb"{" data-live=box" if live else ""}>{esc(mark)} </span><span>{text}</span></div>')
        checklist = f"""<hr>
<div class="disc-head"><span class="label">{esc(checks[0])}</span><button type="button" class="copy" data-copy-from="{k}-checks">Copy</button></div>
<div class="checks" id="{k}-checks">{chr(10).join(rows)}</div>"""
    return f"""<div class="disc">
<div class="disc-head"><span class="label">Manuscript methods paragraph</span><button type="button" class="copy" data-copy-from="{k}-para">Copy</button></div>
<p id="{k}-para">{para_html}</p>
{checklist}
<hr>
<div class="disc-head"><span class="label">CITATION.cff</span><button type="button" class="copy" data-copy-from="{k}-cff">Copy</button></div>
<pre id="{k}-cff">{esc(cff)}</pre>
</div>"""


def demo_html(d, first):
    k = d["key"]
    turns = "".join(turn_html(t, segs, d["agent"]) for t, segs in d["turns"])
    cells = "".join(f'<div><b data-count="{kind}">0</b><span>{kind}</span></div>' for kind in KINDS)
    models = ", ".join(d["record"]["models"])
    hidden = "" if first else " hidden"
    tabs = [("prov", "PROVENANCE.md", provenance_html(d)), ("crate", "ro-crate-metadata.json", crate_html(d)), ("disc", "Journal Disclosure", disclosure_html(d))]
    tab_buttons = "".join(
        f'<button type="button" role="tab" id="{k}-tab-{name}" data-tab="{name}" aria-controls="{k}-{name}" aria-selected="{str(i == 0).lower()}">{label}</button>'
        for i, (name, label, _) in enumerate(tabs)
    )
    panels = "".join(
        f'<div class="panel" role="tabpanel" id="{k}-{name}" data-panel="{name}" aria-labelledby="{k}-tab-{name}"{"" if i == 0 else " hidden"}>{body}</div>'
        for i, (name, _, body) in enumerate(tabs)
    )
    return f"""<div class="demo" id="demo-{k}" role="tabpanel" aria-labelledby="field-{k}" data-others="{sum(r["human_verified"] for r in d["records"][:-1])}" data-total="{len(d["records"])}"{hidden}>
<div class="demo-grid">
<div class="col">
<h3 class="col-head"><span class="sq sq-crimson"></span>Local session transcript <span>(never leaves machine)</span></h3>
<div class="redactor">
<div class="redactor-row"><button type="button" class="btn btn-ink toggle" aria-pressed="false">{ICON_BAR}<span>Apply local redactor</span></button>
<span class="status" aria-live="polite">{d["total"]} sensitive items exposed</span></div>
<div class="audit" aria-label="Redaction audit counts">{cells}</div>
</div>
<div class="transcript">
<div class="filebar"><code>{esc(d["session"])}</code><span>{len(d["turns"])} turns, {esc(models)}</span></div>
{turns}
</div>
</div>
<div class="col">
<h3 class="col-head"><span class="sq sq-green"></span>Committed to repository <span>({d["leaks_found"]} leaks verified)</span></h3>
<div class="tabs" role="tablist" aria-label="Committed files">{tab_buttons}</div>
{panels}
</div>
</div>
</div>"""


def compare_html():
    head, body = comparison()
    tools = [row[0] for row in body]
    us = len(tools) - 1
    th = "".join(f'<th scope="col" class="{"us" if i == us else ""}">{inline_md(t)}</th>' for i, t in enumerate(tools))
    rows = []
    for col, attr in enumerate(head[1:], 1):
        cells = "".join(
            f'<td class="{"us" if i == us else ""}" data-tool="{esc(row[0].strip("`"))}">{inline_md(row[col])}</td>'
            for i, row in enumerate(body)
        )
        rows.append(f'<tr><th scope="row">{esc(attr)}</th>{cells}</tr>')
    return f'<table class="cmp"><thead><tr><th scope="col"><span class="vh">Compared on</span></th>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


NUMBER_WORDS = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"]


def roadmap():
    """(headline, period, html) for the roadmap section, from the proposal's schedule and deliverables."""
    schedule = [re.match(MONTH, item).groups() for item in proposal_list(MONTH, "dated schedule")]
    deliverables = proposal_list(LICENCE, "list of licensed deliverables")
    months = "".join(
        f'<li><div class="mo">{month} <span>{year}</span></div><p>{inline_md(text)}</p></li>' for month, year, text in schedule
    )
    cards = []
    for n, item in enumerate(deliverables, 1):
        licence = re.search(LICENCE, item).group(0)
        cards.append(f'<article><div class="n">D{n}</div><div><div class="lic">{esc(licence)}</div><p>{inline_md(item)}</p></div></article>')
    headline = f"{NUMBER_WORDS[len(schedule)]} months, {NUMBER_WORDS[len(deliverables)].lower()} open deliverables."
    period = f"{schedule[0][0]} to {schedule[-1][0]} {schedule[-1][1]}"
    return headline, period, f'<ol class="timeline" style="--n:{len(schedule)}">{months}</ol><div class="deliv">{"".join(cards)}</div>'


CSS = """
[hidden]{display:none!important}
html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:400 17px/1.6 var(--sans);-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
a{color:var(--cobalt);text-underline-offset:3px}
code{font-family:var(--mono);font-size:.92em}
:focus-visible{outline:2px solid var(--cobalt);outline-offset:3px}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.wrap{max-width:1240px;margin:0 auto;padding:0 clamp(20px,4.5vw,56px)}
.label{font:400 12px/1.3 var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--slate)}

.top{display:flex;align-items:center;justify-content:space-between;padding:22px 0;border-bottom:1px solid var(--rule)}
.wordmark{display:inline-flex;align-items:center;gap:10px;font:600 17px/1 var(--mono);color:var(--ink);text-decoration:none;letter-spacing:-.01em}
.top nav{display:flex;gap:30px}
.top nav a{font:500 14px/1 var(--sans);color:var(--slate);text-decoration:none;padding:6px 0;border-bottom:1px solid transparent}
.top nav a:hover{color:var(--ink);border-bottom-color:var(--ink)}

.hero{padding:clamp(44px,7vw,96px) 0 clamp(48px,7vw,92px)}
.hero-grid{display:grid;grid-template-columns:minmax(0,8fr) minmax(0,5fr);gap:clamp(32px,4.5vw,64px);align-items:end;margin-top:clamp(28px,3.4vw,44px)}
.eyebrow{font:400 13px/1.5 var(--mono);color:var(--slate);margin:0 0 22px}
h1{font:500 clamp(2.4rem,5.9vw,5rem)/1.04 var(--serif);letter-spacing:-.02em;margin:0}
h1>span,h1>em{display:block}
h1 em{font-weight:400}
h1 .u{white-space:nowrap}
h1 .u{text-decoration:underline;text-decoration-color:var(--cobalt);text-decoration-thickness:.055em;text-underline-offset:.14em}
.sub{font-size:clamp(1.06rem,1.45vw,1.22rem);line-height:1.55;color:var(--slate);max-width:33em;margin:0}
.actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:34px}
.btn{display:inline-flex;align-items:center;gap:10px;font:600 14.5px/1 var(--sans);padding:15px 17px;border:1px solid var(--ink);border-radius:2px;text-decoration:none;cursor:pointer;transition:transform .12s ease,background-color .12s ease}
.btn:active{transform:translateY(1px)}
.btn svg{flex:none}
.btn-ink{background:var(--ink);color:var(--paper)}
.btn-ink:hover{background:#2B2F39}
.btn-cobalt{background:var(--cobalt);border-color:var(--cobalt);color:#fff}
.btn-cobalt:hover{background:#1A43BC;border-color:#1A43BC}
.btn-paper{background:var(--rule);color:var(--ink)}
.btn-paper:hover{background:#D8CFBD}

.qs{background:var(--sheet);border:1px solid var(--rule)}
.qs-head{display:flex;align-items:center;justify-content:space-between;padding:9px 9px 9px 18px;border-bottom:1px solid var(--rule)}
.copy{font:600 12.5px/1 var(--sans);background:var(--ink);color:var(--paper);border:1px solid var(--ink);border-radius:2px;padding:11px 14px;min-width:78px;cursor:pointer;transition:background-color .12s ease}
.copy:hover{background:#2B2F39}
.copy.done,.copy.done:hover{background:var(--green);border-color:var(--green);color:#fff}
.qs pre{margin:0;padding:20px 18px;font:400 14.5px/1.95 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere}
.qs .p{color:var(--slate);user-select:none}.qs .c{font-weight:600}.qs .s{color:var(--cobalt);font-weight:600}.qs .f{color:var(--slate)}
.qs-foot{padding:12px 18px;border-top:1px solid var(--rule);font:400 12.5px/1.6 var(--mono);color:var(--slate)}

section{padding:clamp(56px,7vw,92px) 0;border-top:1px solid var(--rule)}
.sec-head{display:grid;grid-template-columns:minmax(0,7fr) minmax(0,5fr);gap:clamp(20px,5vw,80px);align-items:end;margin-bottom:clamp(28px,4vw,52px)}
.sec-no{font:400 13px/1 var(--mono);color:var(--slate);margin:0 0 16px}
.sec-no b{color:var(--ink);font-weight:600;margin-right:12px}
h2{font:500 clamp(1.8rem,3.3vw,2.7rem)/1.1 var(--serif);letter-spacing:-.012em;margin:0;text-wrap:balance}
.lede{color:var(--slate);margin:0;max-width:32em}

.fields{display:flex;border-bottom:1px solid var(--rule);margin-bottom:30px}
.fields button{appearance:none;background:none;border:0;border-bottom:2px solid transparent;margin:0 38px -1px 0;padding:12px 0;font:600 16px/1.3 var(--sans);color:var(--slate);cursor:pointer;text-align:left}
.fields button .a{font:400 .86em var(--mono)}
.fields button:hover{color:var(--ink)}
.fields button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--ink)}

.demo-grid{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:clamp(24px,3vw,44px);align-items:start}
.demo-grid>.col:first-child{position:sticky;top:20px}
.col-head{display:flex;align-items:center;flex-wrap:wrap;gap:4px 9px;font:600 15px/1.4 var(--sans);margin:0 0 14px}
.col-head>span:last-child{font-weight:400;color:var(--slate)}
.sq{width:9px;height:9px;flex:none}.sq-crimson{background:var(--crimson)}.sq-green{background:var(--green)}
.redactor,.transcript{background:var(--sheet);border:1px solid var(--rule)}
.transcript{border-top:0}
.redactor-row{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px 14px;padding:12px 16px 12px 12px}
.toggle{padding:12px 16px;font-size:14px}
.demo.redacted .toggle{background:var(--crimson);border-color:var(--crimson);color:#fff}
.demo.redacted .toggle:hover{background:#A01717}
.status{font:600 14px/1.3 var(--sans);color:var(--crimson)}
.demo.clean .status{color:var(--green)}
.audit{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));border-top:1px solid var(--rule)}
.audit div{padding:10px 0 11px 14px;border-left:1px solid var(--rule)}
.audit div:first-child{border-left:0}
.audit b{display:block;font:500 26px/1.05 var(--serif);font-variant-numeric:tabular-nums}
.audit span{font:400 11.5px/1 var(--mono);color:var(--slate)}
.filebar{display:flex;justify-content:space-between;flex-wrap:wrap;gap:2px 12px;padding:10px 16px;font:400 12.5px/1.5 var(--mono);color:var(--slate);background:var(--paper);border-bottom:1px solid var(--rule)}
.filebar code{color:var(--ink);font-size:1em}
.turn{display:grid;grid-template-columns:104px minmax(0,1fr);border-top:1px solid var(--rule)}
.filebar+.turn{border-top:0}
.who{padding:16px 0 16px 16px;font:400 11px/1.55 var(--mono);color:var(--slate);text-transform:uppercase;letter-spacing:.05em}
.who b{display:block;color:var(--ink);font-weight:600}
.say{padding:14px 18px 17px 16px;border-left:1px solid var(--rule);font-size:15px;line-height:1.64;overflow-wrap:anywhere}
@keyframes snap{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0)}}
.demo .leak.is-red{animation:snap .18s cubic-bezier(.2,.9,.3,1)}

.tabs{display:flex;gap:30px;border-bottom:1px solid var(--rule)}
.tabs button{appearance:none;background:none;border:0;border-bottom:2px solid transparent;margin-bottom:-1px;padding:9px 0 11px;font:400 14px/1.25 var(--mono);color:var(--slate);cursor:pointer;text-align:left}
.tabs button:hover{color:var(--ink)}
.tabs button[aria-selected=true]{color:var(--ink);font-weight:600;border-bottom-color:var(--cobalt)}
.panel{background:var(--sheet);border:1px solid var(--rule);border-top:0}

.prov{padding:26px 28px 24px}
.prov-title{font:500 21px/1.25 var(--serif);margin:0}
.prov-note{font-size:13.5px;line-height:1.55;color:var(--slate);margin:6px 0 0;max-width:46em}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:18px 0 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.metrics div{padding:10px 12px 11px 0}
.metrics dt{font:400 11.5px/1.35 var(--mono);color:var(--slate)}
.metrics dd{margin:3px 0 0;font:600 14px/1.3 var(--sans);overflow-wrap:anywhere}
.entry-head{margin:22px 0 10px;font:500 20px/1.3 var(--serif)}
.sha{font:600 .8em var(--mono);color:var(--cobalt);text-decoration:underline;text-decoration-thickness:1.5px;text-underline-offset:4px;margin-right:10px}
.rows{display:grid;grid-template-columns:128px minmax(0,1fr);margin:0}
.rows dt{font:400 11px/1.75 var(--mono);text-transform:uppercase;letter-spacing:.05em;color:var(--slate);padding:11px 12px 11px 0;border-top:1px solid var(--rule)}
.rows dd{margin:0;padding:10px 0 11px 16px;border-top:1px solid var(--rule);border-left:1px solid var(--rule);font-size:14.5px;line-height:1.6;overflow-wrap:anywhere}
.rows ul{margin:0;padding:0;list-style:none}
.rows li{padding-left:15px;position:relative}
.rows li+li{margin-top:7px}
.rows li::before{content:"";position:absolute;left:0;top:.62em;width:5px;height:5px;background:var(--ink)}
.signoff{display:flex;gap:14px;align-items:flex-start;padding:16px;border:1px solid var(--ink);background:var(--paper);cursor:pointer;transition:border-color .15s ease}
.signoff input{appearance:none;-webkit-appearance:none;width:24px;height:24px;flex:none;margin:1px 0 0;border:2px solid var(--ink);border-radius:0;background:#fff;display:grid;place-content:center;cursor:pointer}
.signoff input:checked{background:var(--green);border-color:var(--green)}
.signoff input:checked::after{content:"";width:12px;height:7px;border-left:3px solid #fff;border-bottom:3px solid #fff;transform:translateY(-2px) rotate(-45deg)}
.demo.verified .signoff{border-color:var(--green)}
.signoff strong{display:block;font:600 16px/1.4 var(--sans)}
.signoff small{display:block;font-size:13px;line-height:1.5;color:var(--slate);margin-top:2px}
.wired{margin-top:4px}
.wire{appearance:none;display:grid;grid-template-columns:200px minmax(0,1fr);gap:2px 14px;width:100%;background:none;border:0;border-bottom:1px solid var(--rule);padding:11px 0;font:400 12.5px/1.5 var(--mono);color:var(--slate);text-align:left;cursor:pointer}
.wire:last-child{border-bottom:0;padding-bottom:0}
.wire-file{color:var(--cobalt);text-decoration:underline}
.wire b{color:var(--ink);font-weight:600}
[data-live].on,.wire [data-live].on{color:var(--green);font-weight:700}

.crate-bar{display:flex;flex-wrap:wrap;gap:4px 24px;padding:12px 18px;border-bottom:1px solid var(--rule);font:400 12.5px/1.5 var(--mono);color:var(--slate)}
.crate-bar b{color:var(--ink);font-weight:600}
.json{position:relative;padding:16px 18px 20px;font:400 13px/1.68 var(--mono);max-height:640px;overflow:auto}
.jl{padding-left:calc(var(--i)*2ch);overflow-wrap:anywhere}
@keyframes flash{from{background:rgba(21,128,61,.2)}to{background:transparent}}
.jl.flash{animation:flash 1.6s ease-out}

.disc{padding:24px 28px 28px}
.disc-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:12px}
.disc-head .label{min-width:0}
.disc p{font:400 17px/1.62 var(--serif);margin:0;overflow-wrap:anywhere}
.disc p b{font-weight:600}
.disc hr{border:0;border-top:1px solid var(--rule);margin:24px 0 16px}
.checks{display:grid;gap:7px;font:400 13px/1.6 var(--mono)}
.ck{display:grid;grid-template-columns:4ch minmax(0,1fr);overflow-wrap:anywhere}
.cb{font-weight:600;white-space:pre}
.disc pre{margin:0;padding:16px 18px;background:var(--paper);border:1px solid var(--rule);font:400 13px/1.7 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere}

.video-frame{background:var(--ink);border:1px solid var(--ink)}
.video-frame video{aspect-ratio:16/9;background:var(--ink)}
.video-cap{display:grid;grid-template-columns:170px minmax(0,1fr);background:var(--sheet);border:1px solid var(--rule);border-top:0}
.video-cap>div{padding:18px 22px}
.video-cap>div+div{border-left:1px solid var(--rule)}
.video-cap .fig{font:600 13px/1.5 var(--mono)}
.video-cap .fig span{display:block;font-weight:400;color:var(--slate)}
.video-cap p{margin:0 0 12px;font-size:15.5px}
.steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px 24px;margin:0;padding:0;list-style:none;counter-reset:s;font-size:14px;color:var(--slate)}
.steps li{counter-increment:s}
.steps li::before{content:counter(s,decimal-leading-zero);font:400 12px var(--mono);color:var(--ink);margin-right:10px}

.cmp{width:100%;border-collapse:collapse;font-size:15.5px;line-height:1.5}
.cmp th,.cmp td{text-align:left;vertical-align:top;padding:18px 28px 19px 0;border-bottom:1px solid var(--rule)}
.cmp thead th{font:600 15px/1.3 var(--mono);padding-bottom:12px;border-bottom:1px solid var(--ink)}
.cmp thead th code{font-size:1em}
.cmp thead .us{color:var(--cobalt);border-bottom:3px solid var(--cobalt)}
.cmp tbody th{width:19%;font:400 11.5px/1.9 var(--mono);text-transform:uppercase;letter-spacing:.05em;color:var(--slate)}
.cmp td{width:27%;color:var(--slate)}
.cmp td.us{color:var(--ink);font-weight:500}

.timeline{display:grid;grid-template-columns:repeat(var(--n,5),minmax(0,1fr));margin:0;padding:0;list-style:none;border-top:1px solid var(--ink)}
.timeline li{position:relative;padding:0 22px 0 0}
.timeline li::before{content:"";display:block;width:1px;height:14px;background:var(--ink)}
.mo{font:600 13.5px/1 var(--mono);margin:12px 0 10px}
.mo span{font-weight:400;color:var(--slate)}
.timeline p{margin:0;font-size:14.5px;line-height:1.56;color:var(--slate)}
.deliv{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 clamp(24px,4vw,64px);margin-top:clamp(40px,5vw,64px)}
.deliv article{display:grid;grid-template-columns:44px minmax(0,1fr);padding:20px 0 26px;border-top:1px solid var(--rule)}
.deliv .n{font:400 13px/1.9 var(--mono);color:var(--slate)}
.lic{font:600 13px/1.9 var(--mono);color:var(--cobalt);margin:0 0 4px}
.deliv p{margin:0;font-size:16px;line-height:1.58}
.closing{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:18px 32px;margin-top:clamp(36px,5vw,56px);padding-top:28px;border-top:1px solid var(--rule)}
.closing p{margin:0;max-width:36em;color:var(--slate)}

footer{display:flex;justify-content:space-between;flex-wrap:wrap;gap:12px 24px;padding:26px 0 44px;border-top:1px solid var(--ink);font:400 13px/1.5 var(--mono);color:var(--slate)}
footer .wordmark{font-size:14px}

@media(max-width:980px){
.hero-grid,.sec-head,.demo-grid{grid-template-columns:minmax(0,1fr)}
.hero-grid{align-items:start}
.demo-grid>.col:first-child{position:static}
.timeline{grid-template-columns:minmax(0,1fr);border-top:0;border-left:1px solid var(--ink)}
.timeline li{padding:0 0 24px 22px}
.timeline li:last-child{padding-bottom:0}
.timeline li::before{position:absolute;left:0;top:6px;width:14px;height:1px}
.mo{margin-top:0}
}
@media(max-width:760px){
.top nav{display:none}
.deliv{grid-template-columns:minmax(0,1fr)}
.cmp,.cmp tbody,.cmp tr,.cmp th,.cmp td{display:block;width:auto}
.cmp thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.cmp tbody tr{border-top:1px solid var(--ink);padding:14px 0 6px}
.cmp tbody th{border:0;padding:0 0 4px}
.cmp td{padding:10px 0 12px}
.cmp tbody tr td:last-child{border-bottom:0}
.cmp td::before{content:attr(data-tool);display:block;font:600 13px/1.5 var(--mono);color:var(--ink)}
.cmp td.us::before{color:var(--cobalt)}
.video-cap{grid-template-columns:minmax(0,1fr)}
.video-cap>div+div{border-left:0;border-top:1px solid var(--rule)}
.steps{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:600px){
body{font-size:16px}
.actions .btn{width:100%}
.fields{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 12px}
.fields button{margin-right:0;font-size:14px;padding:10px 0}
.fields .sep{display:none}.fields .d,.fields .a{display:block}
.tabs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 12px;align-items:end}
.tabs button{font-size:12.5px;overflow-wrap:anywhere}
.turn{grid-template-columns:minmax(0,1fr)}
.who{display:flex;gap:10px;padding:13px 16px 0}
.who b{display:inline}
.say{border-left:0;padding:5px 16px 15px}
.audit div{padding-left:10px}
.audit span{font-size:10.5px}
.prov,.disc{padding:20px 16px}
.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}
.metrics div:nth-child(n+3){border-top:1px solid var(--rule)}
.rows{grid-template-columns:minmax(0,1fr)}
.rows dt{padding:10px 0 0}
.rows dd{border:0;padding:1px 0 11px}
.wire{grid-template-columns:minmax(0,1fr)}
.json{padding:14px 12px 18px;font-size:12px}
.jl{padding-left:calc(var(--i)*1ch)}
.steps{grid-template-columns:minmax(0,1fr)}
}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.demo .leak.is-red,.jl.flash{animation:none}.btn,.copy{transition:none}}
"""

JS = """
(function () {
  var all = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var one = function (sel, root) { return (root || document).querySelector(sel); };

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) { return navigator.clipboard.writeText(text); }
    return new Promise(function (resolve, reject) {
      var area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (err) { ok = false; }
      document.body.removeChild(area);
      if (ok) { resolve(); } else { reject(new Error('copy failed')); }
    });
  }

  all('.copy').forEach(function (button) {
    var label = button.textContent;
    button.addEventListener('click', function () {
      var from = button.getAttribute('data-copy-from');
      var text = from ? document.getElementById(from).textContent : button.getAttribute('data-copy-text');
      copyText(text.trim()).then(function () {
        button.textContent = 'Copied';
        button.classList.add('done');
      }, function () {
        button.textContent = 'Press Ctrl+C';
      }).then(function () {
        setTimeout(function () { button.textContent = label; button.classList.remove('done'); }, 1600);
      });
    });
  });

  var fields = all('.fields [role=tab]');
  fields.forEach(function (tab) {
    tab.addEventListener('click', function () {
      fields.forEach(function (other) { other.setAttribute('aria-selected', String(other === tab)); });
      all('.demo').forEach(function (demo) { demo.hidden = demo.id !== tab.getAttribute('aria-controls'); });
    });
  });

  all('.demo').forEach(function (root) {
    var leaks = all('.leak', root);
    var toggle = one('.toggle', root);
    var status = one('.status', root);
    var box = one('.signoff input', root);
    var tabs = all('.tabs [role=tab]', root);
    var others = Number(root.getAttribute('data-others')) || 0;
    var total = Number(root.getAttribute('data-total')) || 1;
    var changed = false;

    var timers = [];
    var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    function tally() {
      var done = leaks.filter(function (leak) { return leak.classList.contains('is-red'); });
      all('[data-count]', root).forEach(function (cell) {
        var kind = cell.getAttribute('data-count');
        cell.textContent = done.filter(function (leak) { return leak.getAttribute('data-kind') === kind; }).length;
      });
      var exposed = leaks.length - done.length;
      status.textContent = done.length ? done.length + ' redacted locally, ' + exposed + ' exposed' : exposed + ' sensitive items exposed';
      root.classList.toggle('clean', exposed === 0);
    }

    // Blacks the spans out one after another, so the audit counts tick up as each one goes.
    function setRedacted(on) {
      timers.forEach(clearTimeout);
      timers = [];
      root.classList.toggle('redacted', on);
      one('span', toggle).textContent = on ? 'Show raw leaks' : 'Apply local redactor';
      toggle.setAttribute('aria-pressed', String(on));
      leaks.forEach(function (leak, i) {
        var flip = function () {
          leak.textContent = leak.getAttribute(on ? 'data-red' : 'data-raw');
          leak.classList.toggle('is-red', on);
          tally();
        };
        if (on && !still) { timers.push(setTimeout(flip, i * 110)); } else { flip(); }
      });
      tally();
    }

    function setVerified(on) {
      root.classList.toggle('verified', on);
      all('[data-live]', root).forEach(function (node) {
        var what = node.getAttribute('data-live');
        if (what === 'status') { node.textContent = on ? 'CompletedActionStatus' : 'PotentialActionStatus'; }
        if (what === 'verified') { node.textContent = on ? 'true' : 'false'; }
        if (what === 'count') { node.textContent = others + (on ? 1 : 0); }
        if (what === 'box') { node.textContent = others + (on ? 1 : 0) >= total ? '[x] ' : '[ ] '; }
        node.classList.toggle('on', on);
      });
    }

    function show(name) {
      tabs.forEach(function (tab) { tab.setAttribute('aria-selected', String(tab.getAttribute('data-tab') === name)); });
      all('.panel', root).forEach(function (panel) { panel.hidden = panel.getAttribute('data-panel') !== name; });
      if (name === 'crate' && changed) {
        var pane = one('.json', root);
        var line = one('.jl.live', pane);
        pane.scrollTop = Math.max(0, line.offsetTop - pane.clientHeight / 2);
        all('.jl.live', pane).forEach(function (row) {
          row.classList.remove('flash');
          void row.offsetWidth;
          row.classList.add('flash');
        });
        changed = false;
      }
    }

    toggle.addEventListener('click', function () { setRedacted(!root.classList.contains('redacted')); });
    box.addEventListener('change', function () { changed = true; setVerified(box.checked); });
    tabs.forEach(function (tab) { tab.addEventListener('click', function () { show(tab.getAttribute('data-tab')); }); });
    all('.wire', root).forEach(function (wire) { wire.addEventListener('click', function () { show(wire.getAttribute('data-goto')); }); });
    setVerified(box.checked);
  });
})();
"""


def page():
    demos = [load_demo(cfg) for cfg in DEMOS]
    posthog = POSTHOG.read_text()
    field_tabs = "".join(
        f'<button type="button" role="tab" id="field-{d["key"]}" aria-controls="demo-{d["key"]}" aria-selected="{str(i == 0).lower()}">'
        f'<span class="d">{d["field"]}</span><span class="sep"> · </span><span class="a">{d["agent"]}</span></button>'
        for i, d in enumerate(demos)
    )
    steps = "".join(f"<li>{esc(c)}</li>" for c in CHAPTERS)
    road_title, road_period, road_html = roadmap()
    icon = "data:image/svg+xml," + MARK.replace("#", "%23").replace('"', "'").replace("<", "%3C").replace(">", "%3E")
    title = "git-labnote: keep the lab notebook when AI writes the analysis code"
    description = (
        "A local-first CLI that turns AI coding sessions into a privacy-scrubbed lab notebook in your repository: "
        "PROVENANCE.md, RO-Crate 1.1 metadata and a journal-ready AI disclosure."
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:type" content="website">
<meta name="theme-color" content="#FAF8F3">
<link rel="icon" href="{icon}">
{posthog}
{FONTS}
<style>{TOKENS}{CSS}</style>
</head>
<body id="top">
<div class="wrap">
<header class="top">
<a class="wordmark" href="#top">{MARK}git-labnote</a>
<nav aria-label="Sections"><a href="#demo">Demo</a><a href="#video">Video</a><a href="#compare">Comparison</a><a href="#roadmap">Roadmap</a></nav>
</header>

<main>
<div class="hero">
<p class="eyebrow">Open source, Apache 2.0. Python 3.10+, zero dependencies.</p>
<h1><span>AI writes the analysis code.</span> <em>Keep the <span class="u">lab notebook</span>.</em></h1>
<div class="hero-grid">
<div>
<p class="sub">git-labnote turns local AI coding sessions into a short, privacy-scrubbed notebook entry in your repository: what was asked, what was decided, what was rejected, and what a human checked.</p>
<div class="actions">
<a class="btn btn-ink" href="#demo">{ICON_DOWN}Try Interactive Demo</a>
<a class="btn btn-cobalt" href="#video">{ICON_PLAY}Watch 50s Video</a>
<a class="btn btn-paper" href="/proposal.pdf">{ICON_DOC}Read 5-Page Proposal PDF</a>
</div>
</div>
<div class="qs">
<div class="qs-head"><span class="label">Quickstart</span><button type="button" class="copy" data-copy-text="{esc(chr(10).join(QUICKSTART))}">Copy</button></div>
<pre>{quickstart_html()}</pre>
<div class="qs-foot">Runs offline. Raw transcripts never leave your machine.</div>
</div>
</div>
</div>

<section id="demo">
<div class="sec-head">
<div><p class="sec-no"><b>01</b>Interactive demo</p><h2>One session, before and after the redactor.</h2></div>
<p class="lede">Three sample sessions from three agents. On the left, what sat in the local transcript. On the right, the files git-labnote wrote from it, rendered from the real output.</p>
</div>
<div class="fields" role="tablist" aria-label="Discipline">{field_tabs}</div>
{"".join(demo_html(d, i == 0) for i, d in enumerate(demos))}
</section>

<section id="video">
<div class="sec-head">
<div><p class="sec-no"><b>02</b>Walkthrough</p><h2>The whole loop in 50 seconds.</h2></div>
<p class="lede">One climate-science session, from the raw transcript to the paragraph a journal asks for.</p>
</div>
<div class="video-frame"><video controls playsinline preload="metadata" poster="demo-poster.png" style="width:100%;height:auto;display:block"><source src="demo.mp4" type="video/mp4"></video></div>
<div class="video-cap">
<div class="fig">Fig. 1<span>0:50, captions only</span></div>
<div><p>A 50-second walkthrough in nine captioned steps. No audio needed.</p><ol class="steps">{steps}</ol></div>
</div>
</section>

<section id="compare">
<div class="sec-head">
<div><p class="sec-no"><b>03</b>Comparison</p><h2>Blame tracks lines. Chat exports keep everything. A lab notebook keeps the reasoning.</h2></div>
<p class="lede">Research software needs the middle ground: the decisions without the transcript, in a format an archive understands.</p>
</div>
{compare_html()}
</section>

<section id="roadmap">
<div class="sec-head">
<div><p class="sec-no"><b>04</b>Roadmap</p><h2>{road_title}</h2></div>
<p class="lede">Proposed to the Research Software Catalyst Fund for {road_period}. Everything ships open: Apache 2.0 on GitHub, CC BY 4.0 and CC0 on Zenodo.</p>
</div>
{road_html}
<div class="closing"><p>The full plan, budget and schedule are in the five-page proposal.</p><a class="btn btn-ink" href="/proposal.pdf">{ICON_DOC}Read 5-Page Proposal PDF</a></div>
</section>
</main>

<footer><a class="wordmark" href="#top">{MARK}git-labnote</a><span>Apache 2.0 · CC BY 4.0 · CC0 · Keith Baumwald</span></footer>
</div>
<script>{JS}</script>
</body>
</html>
"""


def main():
    DIST.mkdir(exist_ok=True)
    out = DIST / "index.html"
    out.write_text(page())
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
