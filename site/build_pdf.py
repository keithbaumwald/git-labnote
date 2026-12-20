"""Typeset the Catalyst Fund proposal as a full-bleed PDF in the lab-notebook look.

    python3 build_pdf.py

Reads the proposal Markdown, draws Figure 1 from the real climate example (the
raw sample transcript and the files git-labnote wrote from it), prints with
headless Chrome, writes the PDF next to the Markdown and copies it to
dist/proposal.pdf for the site.

The fund allows five pages, and the Markdown is still being edited, so the
script paginates for itself instead of relying on hand-placed breaks:

1. Chrome measures every paragraph, list item, table and the figure at a type
   size from SIZES. The largest size that fits in MAX_PAGES wins.
2. `paginate` fills fixed Letter pages. Nothing is split across pages, a
   lead-in line ending in a colon stays with what it introduces, and the figure
   floats to the top of the next page when it does not fit where it is cited.
3. The pages are then balanced: of every way to fill that many pages, the one
   whose emptiest page is fullest wins, so no page is left nearly empty.
4. Chrome lays out the result once more and the script exits non-zero if any
   page's text runs past its bottom margin, or if pdfinfo counts more than
   MAX_PAGES pages.

The title band on page one takes up whatever height that page leaves over.
"""

import json
import re
import shutil
import subprocess
import sys

import build as site

SRC = site.PROPOSAL_MD
OUT = SRC.with_suffix(".pdf")
COPY = site.DIST / "proposal.pdf"
TMP = site.SITE / ".proposal.html"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
MAX_PAGES = 5
SIZES = (11.0, 10.8, 10.6, 10.4, 10.2, 10.0, 9.8, 9.6)  # body type in points, largest first
FIGURE_SECTION = 2  # the figure follows the first paragraph of this section (the plan), counting from 1

# Page geometry in inches. PRINT_CSS and the paginator both read these.
PAGE_H, TOP, BOTTOM, FIRST_TOP, BAND_MIN = 11.0, 0.68, 0.82, 0.32, 1.9
PX = 96.0
ROOM = (PAGE_H - TOP - BOTTOM) * PX
ROOM_FIRST = (PAGE_H - BAND_MIN - FIRST_TOP - BOTTOM) * PX
PT = PX / 72
GAPS = {"start": 22 * PT + 1, "figure": 12 * PT, "after-figure": 11 * PT, "tight": 4 * PT, "normal": 6 * PT}
SPREAD_MAX = 9 * PT  # a page is stretched to its bottom margin only if that adds at most this much per gap

KIND_WORDS = {
    "secrets": ("secret", "secrets"),
    "emails": ("email address", "email addresses"),
    "paths": ("home path", "home paths"),
    "ips": ("IP address", "IP addresses"),
    "custom": ("custom pattern", "custom patterns"),
}


# ---------------------------------------------------------------- blocks


def table(rows):
    head, body = rows[0], rows[2:]
    out = ["<table><thead><tr>" + "".join(f"<th>{site.inline_md(c)}</th>" for c in head) + "</tr></thead><tbody>"]
    for row in body:
        out.append("<tr>" + "".join(f"<td>{site.inline_md(c)}</td>" for c in row) + "</tr>")
    return "".join(out) + "</tbody></table>"


def dated(items):
    """A list whose items all open with a bold label and a full stop (the schedule)."""
    rows = [re.match(r"\*\*(.+?)\.\*\* (.+)", item) for item in items]
    if not all(rows):
        return None
    cells = "".join(f"<dt>{site.esc(m.group(1))}</dt><dd>{site.inline_md(m.group(2))}</dd>" for m in rows)
    return f'<dl class="sched">{cells}</dl>'


def paragraph(text):
    numbered = re.match(r"\*\*(\d+)\. (.+?)\*\*\s*(.*)", text)
    if numbered:
        n, lead, rest = numbered.groups()
        return f'<p class="comp"><span class="num">{n}</span><b>{site.inline_md(lead)}</b> {site.inline_md(rest)}</p>'
    note = ' class="note"' if re.fullmatch(r"\*[^*].*[^*]\*", text) else ""  # a closing note set wholly in italics
    return f"<p{note}>{site.inline_md(text)}</p>"


ARROW = '<svg class="arrow" viewBox="0 0 16 10" aria-hidden="true"><path d="M0 5h13M9.5 1.2 13.6 5 9.5 8.8" fill="none" stroke="#16181D" stroke-width="1.3"/></svg>'


def figure():
    d = site.load_demo(site.DEMOS[0])
    record, counts = d["record"], d["counts"]
    version = json.loads((site.EXAMPLES / d["out"] / ".labnote.json").read_text())["version"]
    action = next(e for e in d["crate"]["@graph"] if e.get("@type") == "CreateAction")
    verified = next(p for p in action["additionalProperty"] if p["name"] == "humanVerified")

    turns = []
    for i, (turn, segments) in enumerate(t for t in d["turns"] if any(s[0] for s in t[1])):
        shown = segments if i == 0 else site.tail_from_leak(segments)
        cut = '<span class="cut">[...]</span> ' if shown is not segments else ""
        who = "User" if turn.role == "user" else d["agent"]
        turns.append(f'<p><span class="who">{who}</span>{cut}{site.segments_html(shown)}</p>')

    ledger = "".join(f"<tr><td>{kind}</td><td>{counts[kind]}</td></tr>" for kind in site.KINDS)
    audit = ", ".join(f"{k}={record['redaction_counts'][k]}" for k in site.KINDS)
    crate_lines = [
        ("@type", action["@type"]),
        ("name", action["name"]),
        ("actionStatus", action["actionStatus"]),
        ("humanVerified", verified["value"]),
    ]
    crate = "".join(
        f'<div><span class="jk">"{k}"</span><span class="jp">: </span><span class="js">{site.esc(json.dumps(v))}</span></div>'
        for k, v in crate_lines
    )
    found = [f"{n} {KIND_WORDS[k][n != 1]}" for k, n in counts.items() if n]
    found_text = ", ".join(found[:-1]) + " and " + found[-1] if len(found) > 1 else found[0]

    return f"""<figure class="fig">
<div class="fig-grid">
<div class="stage">
<div class="st-h"><b>1</b>Raw local transcript ({d["total"]} sensitive items marked)</div>
<div class="st-b raw">{"".join(turns)}</div>
<div class="st-f">{site.esc(d["session"])}. Never leaves the machine.</div>
</div>
{ARROW}
<div class="mid">
<div class="st-h"><b>2</b>Deterministic local redactor</div>
<table class="ledger"><tbody>{ledger}</tbody><tfoot><tr><td>redacted</td><td>{d["total"]}</td></tr></tfoot></table>
<div class="st-f">Fixed patterns, offline, before anything is written.</div>
</div>
{ARROW}
<div class="stage">
<div class="st-h"><b>3</b>PROVENANCE.md + RO-Crate 1.1 CreateAction ({d["leaks_found"]} leaks)</div>
<div class="st-b out">
<p class="commit"><span class="sha">{site.esc(record["commit_sha"])}</span>{site.esc(record["commit_subject"])}</p>
<p><span class="who">Intent</span>{site.bars(record["intent_summary"])}</p>
<p class="mono">Redaction audit: {site.esc(audit)}</p>
<p class="tick"><span class="box"></span>Human verified scientific logic and outputs</p>
<div class="crate">{crate}</div>
</div>
</div>
</div>
<figcaption><b>Figure 1.</b> One sample {site.esc(d["agent"])} session run through git-labnote v{site.esc(version)}. The redactor finds {found_text} and replaces them on the researcher's machine. Only the redacted notebook entry and its RO-Crate record are committed, and the sign-off box stays empty until a person ticks it.</figcaption>
</figure>"""


def units():
    """The title block, then every unbreakable piece of the proposal in order.

    Each unit is a dict: body for the text column, head for the margin column
    (set on the first unit of a section), and the flags the paginator reads.
    """
    front, out, number, head, placed = {}, [], 0, "", False

    def add(body, **flags):
        nonlocal head
        out.append({"body": body, "head": head, "start": bool(head), "keep": False, "item": False, "figure": False, **flags})
        head = ""

    for kind, payload in site.proposal_blocks():
        if kind in ("h1", "meta"):
            front[kind] = payload
        elif kind == "h2":
            number += 1
            head = f'<span class="no">{number:02d}</span><h2>{site.inline_md(payload)}</h2>'
        elif kind == "table":
            add(table(payload))
        elif kind == "ul":
            schedule = dated(payload)
            if schedule:
                add(schedule)
            for n, item in enumerate([] if schedule else payload):
                # never leave one list item alone at the foot or the head of a page
                add(f"<ul><li>{site.inline_md(item)}</li></ul>", item=True, keep=n in (0, len(payload) - 2))
        else:
            add(paragraph(payload), keep=payload.rstrip().endswith(":"))
        if number == FIGURE_SECTION and not placed and kind != "h2":
            out.append({"body": figure(), "head": "", "start": False, "keep": False, "item": False, "figure": True})
            placed = True
    for unit, after in zip(out, out[1:] + [{"start": True}]):
        unit["solo"] = unit["start"] and after["start"]  # a one-block section: its heading must not overhang
    if not placed:
        sys.exit(f"the proposal has no section {FIGURE_SECTION} to hang Figure 1 on: update FIGURE_SECTION")
    return front, out


# ---------------------------------------------------------------- pagination


def gap(prev, unit):
    """The class and the space above a unit, given the unit before it on the page."""
    if prev is None:
        return "top", 0.0
    if unit["figure"]:
        return "figure", GAPS["figure"]
    if unit["start"]:
        return "start", GAPS["start"]
    if prev["figure"]:
        return "after-figure", GAPS["after-figure"]
    if unit["item"] and prev["item"]:
        return "tight", GAPS["tight"]
    return "normal", GAPS["normal"]


def paginate(items, limit=1.0):
    """Fill pages to `limit` of their room. Returns a list of pages of units."""
    pages, used, waiting = [[]], 0.0, []

    def room():
        return limit * (ROOM_FIRST if len(pages) == 1 else ROOM)

    def cost(unit, prev):
        return unit["h"] + gap(prev, unit)[1]

    def place(unit):
        nonlocal used
        used += cost(unit, pages[-1][-1] if pages[-1] else None)
        pages[-1].append(unit)

    def turn():
        nonlocal used
        pages.append([])
        used = 0.0
        while waiting:
            place(waiting.pop(0))

    for i, unit in enumerate(items):
        prev = pages[-1][-1] if pages[-1] else None
        need = cost(unit, prev)
        if unit["figure"]:
            if used + need <= room():
                place(unit)
            else:
                waiting.append(unit)
            continue
        if unit["keep"] and i + 1 < len(items):
            need += cost(items[i + 1], unit)
        if pages[-1] and used + need > room():
            turn()
        place(unit)
    if waiting:
        turn()
    return pages


def fill(page, first):
    used, prev = 0.0, None
    for unit in page:
        used += unit["h"] + gap(prev, unit)[1]
        prev = unit
    return used / (ROOM_FIRST if first else ROOM)


def fills(pages):
    return [fill(page, i == 0) for i, page in enumerate(pages)]


def balance(items):
    """The fewest pages the text needs, with the emptiest page as full as it can be."""
    best = paginate(items)
    for notch in range(99, 50, -1):
        trial = paginate(items, notch / 100)
        if len(trial) == len(best) and max(fills(trial)) <= 1 and min(fills(trial)) > min(fills(best)):
            best = trial
    return best


# ---------------------------------------------------------------- markup


def band(front):
    name, sep, rest = front["h1"].partition(": ")
    title = rest[0].upper() + rest[1:] if sep else name
    label, *who = front["meta"]
    who_lines = "".join(f"<span>{site.inline_md(s.strip())}</span>" for s in re.split(r"(?<=\.)\s+", " ".join(who)) if s.strip())
    wordmark = f'<div class="wm">{site.MARK}{site.esc(name)}</div>' if sep else "<div></div>"
    return f"""<header class="band">{wordmark}
<div class="band-main"><p class="for">{site.inline_md(label)}</p><div><h1>{site.inline_md(title)}</h1><p class="who-line">{who_lines}</p></div></div>
</header>"""


def unit_html(unit, cls):
    if unit["figure"]:
        return f'<div class="u {cls}" data-u>{unit["body"]}</div>'
    solo = " solo" if unit["solo"] else ""
    return f'<div class="u row {cls}{solo}" data-u><header>{unit["head"]}</header><div class="body">{unit["body"]}</div></div>'


def document(title, pages_html, size, script):
    css = PRINT_CSS.replace("__SIZE__", f"{size}").replace("__TOP__", f"{TOP}").replace("__BOTTOM__", f"{BOTTOM}")
    css = css.replace("__FIRST_TOP__", f"{FIRST_TOP}").replace("__BAND_MIN__", f"{BAND_MIN}").replace("__PAGE_H__", f"{PAGE_H}")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{site.esc(title)}</title>
{site.FONTS}<style>{site.TOKENS}{css}</style></head><body>{pages_html}<script>{script}</script></body></html>"""
    if chr(0x2014) in page:
        sys.exit("the proposal contains an em dash")
    return page


def measuring_page(items):
    """Every unit stacked in one column of the real width, with no gaps, to be measured."""
    return f'<div class="page measuring"><div class="flowbox"><div class="flow">{"".join(unit_html(u, "top") for u in items)}</div></div></div>'


def final_pages(front, pages):
    out, share = [], fills(pages)
    for i, page in enumerate(pages):
        cells, prev = [], None
        for unit in page:
            cells.append(unit_html(unit, gap(prev, unit)[0]))
            prev = unit
        first = i == 0
        slack = (1 - share[i]) * ROOM / max(1, len(page) - 1)
        spread = " spread" if not first and slack <= SPREAD_MAX else ""
        out.append(
            f'<div class="page{" first" if first else ""}">{band(front) if first else ""}'
            f'<div class="flowbox"><div class="flow{spread}">{"".join(cells)}</div></div>'
            f'<footer class="folio"><span>git-labnote</span><span>Research Software Catalyst Fund proposal</span><span>{i + 1} / {len(pages)}</span></footer></div>'
        )
    return "".join(out)


PRINT_CSS = """
@page{size:Letter;margin:0}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;background:var(--paper);color:var(--ink);font:400 __SIZE__pt/1.46 var(--sans);-webkit-font-smoothing:antialiased}
p{margin:0}
a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--cobalt);text-underline-offset:2pt}
code{font-family:var(--mono);font-size:.9em}
b{font-weight:600}

.page{position:relative;width:8.5in;height:__PAGE_H__in;overflow:hidden;background:var(--paper);display:flex;flex-direction:column;break-after:page}
.page:last-child{break-after:auto}
.page::before{content:"";position:absolute;top:0;bottom:0;left:1.98in;width:1px;background:var(--rule)}
.page.measuring{height:auto;overflow:visible}
.flowbox{flex:1;min-height:0;margin:__TOP__in .68in __BOTTOM__in;position:relative}
.first .flowbox{flex:none;margin-top:__FIRST_TOP__in}
.flow{display:flex;flex-direction:column}
.flow.spread{height:100%;justify-content:space-between}
.folio{position:absolute;left:.68in;right:.68in;bottom:.4in;display:grid;grid-template-columns:1.15in 1fr auto;column-gap:.3in;font:400 7.2pt/1 var(--mono);color:var(--slate)}

.band{position:relative;z-index:1;flex:1;min-height:__BAND_MIN__in;display:grid;grid-template-columns:1.15in 1fr;column-gap:.3in;background:var(--ink);color:var(--paper);padding:.5in .68in .38in}
.band-main{display:flex;flex-direction:column;justify-content:space-between}
.wm{display:flex;align-items:center;gap:5pt;align-self:start;font:600 8.8pt/1 var(--mono);white-space:nowrap}
.wm svg{width:12pt;height:12pt;flex:none}
.for{font:400 7.4pt/12pt var(--mono);letter-spacing:.05em;text-transform:uppercase;margin:0 0 12pt;opacity:.85}
h1{font:500 24pt/1.12 var(--serif);letter-spacing:-.012em;margin:0;text-wrap:balance}
.who-line{margin:13pt 0 0;padding-top:9pt;border-top:1px solid rgba(250,248,243,.3);font:400 9pt/1.5 var(--sans)}
.who-line span{display:block}

.u{margin-top:6pt}
.u.top{margin-top:0}
.u.tight{margin-top:4pt}
.u.after-figure{margin-top:11pt}
.u.figure{margin-top:12pt}
.u.start{margin-top:11pt;padding-top:11pt;border-top:1px solid var(--rule)}
.row{position:relative;display:grid;grid-template-columns:1.15in 1fr;column-gap:.3in}
.row>header{position:absolute;left:0;top:0;width:1.15in}
.row.start>header{top:11pt}
.row.solo>header{position:static}
.row>.body{grid-column:2}
.row .no{display:block;font:400 7.4pt/calc(__SIZE__pt*1.46) var(--mono);color:var(--slate)}
h2{font:500 12.6pt/1.2 var(--serif);margin:1pt 0 0;text-wrap:balance}
.note{margin-top:5pt;padding-top:9pt;border-top:1px solid var(--rule);font-size:.9em;color:var(--slate)}
.comp{position:relative;padding-left:.27in}
.comp .num{position:absolute;left:0;top:0;font:600 8.6pt/calc(__SIZE__pt*1.46) var(--mono);color:var(--cobalt)}
ul{list-style:none;margin:0;padding:0}
li{position:relative;padding-left:.27in}
li::before{content:"";position:absolute;left:1pt;top:calc(__SIZE__pt*.73 - 2pt);width:4pt;height:4pt;background:var(--ink)}
.sched{display:grid;grid-template-columns:.98in 1fr;margin:0}
.sched dt{font:600 8.2pt/calc(__SIZE__pt*1.46) var(--mono);padding-top:5pt;border-top:1px solid var(--rule)}
.sched dd{margin:0;padding:5pt 0 5.5pt;border-top:1px solid var(--rule)}
.sched dt:first-of-type,.sched dt:first-of-type+dd{border-top:0;padding-top:0}
.sched dd:last-child{padding-bottom:0}
table{width:100%;border-collapse:collapse}
th{font:400 7.2pt/1.3 var(--mono);letter-spacing:.05em;text-transform:uppercase;color:var(--slate);text-align:left;padding:3pt 0 5pt;border-bottom:1px solid var(--ink)}
td{padding:5pt 12pt 5.2pt 0;border-bottom:1px solid var(--rule);vertical-align:top}
td:last-child,th:last-child{text-align:right;padding-right:0;white-space:nowrap;font-variant-numeric:tabular-nums}
tbody tr:last-child td{border-bottom:0;border-top:1px solid var(--ink)}

.fig{position:relative;z-index:1;margin:0;padding:0 0 12pt;background:var(--paper);border-bottom:1px solid var(--rule)}
.fig-grid{display:grid;grid-template-columns:minmax(0,1fr) 13pt 1.16in 13pt minmax(0,1fr);column-gap:4pt;align-items:stretch}
.arrow{width:13pt;align-self:center}
.stage,.mid{display:flex;flex-direction:column;border:1px solid var(--rule);background:var(--sheet)}
.mid{background:var(--ink);border-color:var(--ink);color:var(--paper)}
.st-h{display:flex;gap:6pt;min-height:30pt;padding:6pt 9pt 5pt;font:600 7.9pt/1.3 var(--sans);border-bottom:1px solid var(--rule)}
.st-h b{font:600 7.9pt/1.3 var(--mono);color:var(--slate)}
.mid .st-h{border-bottom-color:rgba(250,248,243,.3)}
.mid .st-h b{color:var(--paper)}
.st-b{flex:1;padding:8pt 9pt 7pt;font-size:8.2pt;line-height:1.5;overflow-wrap:anywhere}
.st-b p{margin:0 0 5.5pt}
.st-b .who{font:400 6.4pt/1 var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--slate);margin-right:5pt}
.st-b .cut{color:var(--slate)}
.st-f{padding:5pt 9pt;border-top:1px solid var(--rule);font:400 6.5pt/1.4 var(--mono);color:var(--slate)}
.mid .st-f{border-top-color:rgba(250,248,243,.3);color:var(--paper)}
.fig .leak{padding:0 1pt;text-decoration-thickness:1.2pt;text-underline-offset:1.6pt}
.fig .bar{padding:.6pt 3pt}
.ledger{flex:1;margin:4pt 0}
.ledger td{padding:3.2pt 9pt;border:0;font:400 7.8pt/1.3 var(--mono);color:var(--paper)}
.ledger td:last-child{font-weight:600}
.ledger tbody tr:last-child td{border:0}
.ledger tfoot td{border-top:1px solid rgba(250,248,243,.3);font-weight:600;padding-top:5pt}
.commit{font:500 9.4pt/1.3 var(--serif)}
.commit .sha{font:600 7.4pt var(--mono);color:var(--cobalt);margin-right:5pt}
.out .mono{font:400 6.8pt/1.45 var(--mono)}
.tick{display:flex;align-items:center;gap:5pt;font-weight:600}
.box{width:8.5pt;height:8.5pt;border:1.2pt solid var(--ink);background:#fff;flex:none}
.crate{margin-top:6pt;padding-top:6pt;border-top:1px solid var(--rule);font:400 6.6pt/1.55 var(--mono)}
figcaption{margin:8pt 0 0;font-size:8.2pt;line-height:1.45;color:var(--slate)}
figcaption b{color:var(--ink)}
"""

MEASURE_JS = """
document.fonts.ready.then(function () {
  document.querySelectorAll('[data-u]').forEach(function (unit) {
    unit.setAttribute('data-h', unit.getBoundingClientRect().height.toFixed(2));
  });
});
"""

# How far each page's last block runs past the bottom margin, in CSS pixels.
CHECK_JS = """
document.fonts.ready.then(function () {
  document.querySelectorAll('.page').forEach(function (page) {
    var last = page.querySelector('.flow').lastElementChild.getBoundingClientRect().bottom;
    var edge = page.getBoundingClientRect().bottom - __BOTTOM__ * 96;
    page.setAttribute('data-over', (last - edge).toFixed(1));
  });
});
""".replace("__BOTTOM__", f"{BOTTOM}")


def chrome(page, *args):
    TMP.write_text(page)
    try:
        return subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=9000", *args, TMP.as_uri()],
            check=True, capture_output=True, text=True,
        ).stdout
    finally:
        TMP.unlink()


def main():
    front, items = units()
    title = front["h1"]

    for size in SIZES:
        dom = chrome(document(title, measuring_page(items), size, MEASURE_JS), "--dump-dom")
        heights = [float(h) for h in re.findall(r'data-h="([\d.]+)"', dom)]
        if len(heights) != len(items):
            sys.exit(f"measured {len(heights)} blocks, expected {len(items)}")
        for unit, h in zip(items, heights):
            unit["h"] = h
        if len(paginate(items)) <= MAX_PAGES:
            break
    else:
        sys.exit(f"the proposal does not fit in {MAX_PAGES} pages even at {SIZES[-1]}pt: cut text")

    pages = balance(items)
    final = final_pages(front, pages)
    over = [float(x) for x in re.findall(r'data-over="(-?[\d.]+)"', chrome(document(title, final, size, CHECK_JS), "--dump-dom"))]
    chrome(document(title, final, size, ""), f"--print-to-pdf={OUT}")

    info = subprocess.run(["pdfinfo", str(OUT)], check=True, capture_output=True, text=True).stdout
    count = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    site.DIST.mkdir(exist_ok=True)
    shutil.copyfile(OUT, COPY)
    share = ", ".join(f"{f:.0%}" for f in fills(pages))
    print(f"wrote {OUT}\ncopied to {COPY}\n{count} pages at {size}pt, filled {share}")
    if count > MAX_PAGES:
        sys.exit(f"{count} pages is over the fund's limit of {MAX_PAGES}")
    if count != len(pages) or len(over) != len(pages):
        sys.exit(f"laid out {len(pages)} pages but the PDF has {count}")
    if max(over) > 1:
        sys.exit(f"text runs {max(over):.0f}px past the bottom margin on page {over.index(max(over)) + 1}")


if __name__ == "__main__":
    main()
