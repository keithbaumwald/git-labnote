"""Build the git-labnote showcase site.

    python3 build.py

Writes dist/: index.html, styles.css, site.js, favicon.svg, og-template.html,
robots.txt, sitemap.xml and _headers, then renders og.png, favicon-32.png and
apple-touch-icon.png from them with headless Chrome. The stylesheet and the
page script are kept as real files in src/ and stamped with the palette and
the figure geometry from this file.

Everything in the interactive artifact is read at build time from ../examples:
the three raw sample transcripts and the files git-labnote generated from them.
Sensitive spans are found with the tool's own redaction patterns, and the build
stops if the spans it marks disagree with the redaction audit the tool
recorded, or if a committed file contains a leak. The roadmap is parsed from
the proposal Markdown and the README.

build_pdf.py and build_video_frames.py import the loaders, the palette, the
mark and the wireframe figure from this file so the three outputs cannot drift.
"""

import hashlib
import html
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

SITE = Path(__file__).resolve().parent
REPO = SITE.parent
EXAMPLES = REPO / "examples"
DIST = SITE / "dist"

_env_local = SITE / ".env.local"
if _env_local.is_file():
    for _line in _env_local.read_text().splitlines():
        _stripped = _line.strip()
        if not _stripped or _stripped.startswith("#") or "=" not in _stripped:
            continue
        _k, _v = _stripped.split("=", 1)
        os.environ.setdefault(_k.strip(), _v.strip())

_posthog_env = os.environ.get("LABNOTE_POSTHOG", "").strip()
POSTHOG = Path(_posthog_env) if _posthog_env else None
PROPOSAL_MD = Path(os.environ.get("LABNOTE_PROPOSAL_MD") or (REPO / "docs" / "proposal.md"))
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
ORIGIN = "https://git-labnote.org"
REPO_URL = "https://github.com/keithbaumwald/git-labnote"

sys.path.insert(0, str(REPO))
from labnote.adapters import load_session  # noqa: E402
from labnote.redact import (  # noqa: E402
    EMAIL_PATTERN,
    GPS_COORDS_PATTERN,
    HOME_PATH_PATTERNS,
    IPV4_PATTERN,
    IPV6_CANDIDATE_PATTERN,
    MATRIX_HANDLE_PATTERN,
    MESSENGER_LABELED_PATTERN,
    ONION_PATTERN,
    PGP_GROUPED_PATTERN,
    PGP_LABELED_PATTERN,
    PHONE_E164_PATTERN,
    PRIVATE_KEY_HEADER_PATTERN,
    SECRET_PATTERNS,
    _is_redactable_ipv4,
    _is_redactable_ipv6,
    load_ignore_patterns,
    redact_text,
    scan_leaks,
)

DEMOS = [
    {"key": "climate", "field": "Climate", "agent": "Claude Code", "session": "sample_claude_session.jsonl", "out": "out-climate"},
    {"key": "bio", "field": "Bioinformatics", "agent": "Codex CLI", "session": "sample_codex_rnaseq.jsonl", "out": "out-bio"},
    {"key": "econ", "field": "Economics", "agent": "Cursor", "session": "sample_cursor_econ.md", "out": "out-econ"},
]
SHIELD_DEMO = {
    "key": "shield",
    "field": "Investigative Desk",
    "agent": "Claude Code",
    "session": "sample_press_osint.jsonl",
    "out": "out-shield",
    "profile": "shield",
}
KINDS = ["secrets", "emails", "paths", "ips", "custom"]
SHIELD_KINDS = ["opsec", "secrets", "emails", "paths", "ips", "custom"]
QUICKSTART = ["labnote init --repo . --hook", "labnote capture --repo .", "labnote verify --repo ."]
SHIELD_QUICKSTART = [
    "labnote init --repo . --profile shield --pre-commit",
    "labnote capture --repo .",
    "labnote verify --repo .",
    "labnote audit-logs --repo .",
]
SHIELD_TICKER = [
    "0 B uploaded",
    "Tor .onion redactor",
    "PGP & Signal scrubber",
    "GPS & IPv6 leak gate",
    "Blocking pre-commit hook",
    "Local transcript purge",
    "Python stdlib only",
    "Apache 2.0",
]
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
TICKER = [
    "0 B uploaded",
    "Deterministic local redactor",
    "RO-Crate 1.1 JSON-LD",
    "CITATION.cff 1.2.0",
    "FAIR4RS",
    "JOSS checklist",
    "Python stdlib only",
    "Apache 2.0",
]
TITLE = "git-labnote: keep the lab notebook when AI writes the analysis code"
DESCRIPTION = (
    "A local-first CLI that turns AI coding sessions into a privacy-scrubbed lab notebook in your repository: "
    "PROVENANCE.md, RO-Crate 1.1 metadata and a journal-ready AI disclosure."
)
OG_ALT = (
    "git-labnote: AI session to lab notebook. A local-first CLI that turns AI coding sessions into a redacted "
    "PROVENANCE.md entry and RO-Crate 1.1 metadata."
)

# Reject em dashes in generated output.
FORBIDDEN = re.compile(r"\u2014")
FORBIDDEN_CORE = FORBIDDEN

INK, PAPER, VERM, WELL, WELL_INK = "#111315", "#F3F4F1", "#E8371F", "#181715", "#ECE8DE"

FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com" />\n'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />\n'
    '<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,100..900'
    "&family=Martian+Mono:wdth,wght@75..112.5,300..700"
    '&family=Source+Serif+4:ital,opsz,wght@0,8..60,400..700;1,8..60,400..700&display=swap" rel="stylesheet" />'
)

# The palette. styles.css, the proposal PDF and the video slides all start from this block.
TOKENS = """:root {
  /* Enamel surface */
  --paper: #F3F4F1;
  --paper-2: #EAEBE6;
  --paper-3: #DDDFD8;
  --rule: #C6C9C2;
  --rule-soft: #DCDED8;
  --ink: #111315;
  --ink-2: #3A3E42;
  --muted: #62666A;

  /* Brand accent: fills, discs, rules and index squares, never small text */
  --verm: #E8371F;
  --on-verm: #0A0B0C;
  --amber: #F0B44C;

  /* Inspection well */
  --well: #181715;
  --well-2: #211F1C;
  --well-3: #302D29;
  --well-hover: #3D3A35;
  --well-rule: #3B3833;
  --well-ink: #ECE8DE;
  --well-muted: #A9A397;

  /* Run data: structure cobalt, exposure vermilion, live values amber */
  --pre: #2B62E3;
  --post: #C8341F;
  --pre-lit: #8DB4FF;
  --post-lit: #FF917E;
  --std-lit: #F0B44C;

  /* Verdicts */
  --pass: #2C7A4B;
  --fail: #BF2F1D;
  --pass-lit: #84CDA0;

  --font-ui: "Archivo", "Helvetica Neue", Helvetica, Arial, sans-serif;
  --font-mono: "Martian Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --font-report: "Source Serif 4", Georgia, "Times New Roman", serif;
}
"""


def esc(text):
    return html.escape(str(text), quote=True)


def guard(text, where, pattern=FORBIDDEN):
    """Stop the build if generated output names another project or uses an em dash."""
    hit = pattern.search(text)
    if hit:
        sys.exit(f"{where}: forbidden term {hit.group(0)!r} near {text[max(0, hit.start() - 40):hit.end() + 40]!r}")
    return text


# ---------------------------------------------------------------- mark and figure


def mark(size=26, ink="currentColor", verm=VERM):
    """The git-labnote mark: a notebook page frame, its top corner taken by a flat disc."""
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 26 26" fill="none" aria-hidden="true">'
        f'<path d="M12.6 4.7H4.7V21.3H21.3V13.4" stroke="{ink}" stroke-width="3.4" />'
        f'<path d="M9.4 13H13.4M9.4 16.8H16.8" stroke="{ink}" stroke-width="1.7" />'
        f'<circle cx="19.3" cy="6.7" r="4.4" fill="{verm}" /></svg>'
    )


FAVICON = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <rect width="32" height="32" fill="{INK}"/>
  <path d="M15.4 7.2H7.2V24.8H24.8V16.6" fill="none" stroke="{PAPER}" stroke-width="3.6"/>
  <circle cx="22.6" cy="9.4" r="4.7" fill="{VERM}"/>
</svg>
"""


def prism():
    """The hero figure: a record cube nested in a repository cube, threaded on a commit line.

    P holds the points, B the structure (drawn heavier), E the detail and N the
    commit nodes as (point, filled). site.js rotates the same data on a canvas.
    """
    P, B, E, N = [], [], [], []

    def p(x, y, z):
        P.append([round(x, 3), round(y, 3), round(z, 3)])
        return len(P) - 1

    def cube(h, into):
        q = [p(sx * h, sy * h, sz * h) for sy in (-1, 1) for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for i in range(4):
            into.append([q[i], q[(i + 1) % 4]])
            into.append([q[4 + i], q[4 + (i + 1) % 4]])
            into.append([q[i], q[4 + i]])
        return q

    outer, inner = cube(1.7, B), cube(0.82, B)
    for i in range(8):
        E.append([outer[i], inner[i]])
    # the outer posts stand proud of both end plates
    for i in range(4):
        b, t = P[outer[i]], P[outer[4 + i]]
        B.append([outer[i], p(b[0], b[1] - 0.2, b[2])])
        B.append([outer[4 + i], p(t[0], t[1] + 0.2, t[2])])
    # ruled notebook lines on the front and back faces of the record
    for z in (0.82, -0.82):
        for y, x1 in ((0.42, 0.56), (0.14, 0.56), (-0.14, 0.56), (-0.42, 0.12)):
            E.append([p(-0.56, y, z), p(x1, y, z)])
    # commit line through the record: parent, this commit, child
    B.append([p(0, -3.05, 0), p(0, 3.05, 0)])
    N.extend([[p(0, -2.6, 0), 0], [p(0, 0, 0), 1], [p(0, 2.6, 0), 0]])
    return {"P": P, "B": B, "E": E, "N": N}


PRISM = prism()


def rot(v, ry, rx, rz):
    x, y, z = v
    c, s = math.cos(ry), math.sin(ry)
    x1, z1 = x * c + z * s, -x * s + z * c
    c, s = math.cos(rx), math.sin(rx)
    y2, z2 = y * c - z1 * s, y * s + z1 * c
    c, s = math.cos(rz), math.sin(rz)
    return x1 * c - y2 * s, x1 * s + y2 * c, z2


def _n(value):
    return f"{value:.1f}"


def _track(cx, cy, u, r, rx, rz, spin):
    d = []
    for rr in (r, r * 1.05):
        for i in range(121):
            a = i / 120 * math.tau
            v = rot((math.cos(a) * rr, 0, math.sin(a) * rr), 0, rx, rz)
            d.append(f'{"L" if i else "M"}{_n(cx + v[0] * u)} {_n(cy + v[1] * u)}')
    for i in range(72):
        a = i / 72 * math.tau + spin
        v = rot((math.cos(a) * r, 0, math.sin(a) * r), 0, rx, rz)
        w = rot((math.cos(a) * r * 1.05, 0, math.sin(a) * r * 1.05), 0, rx, rz)
        d.append(f"M{_n(cx + v[0] * u)} {_n(cy + v[1] * u)}L{_n(cx + w[0] * u)} {_n(cy + w[1] * u)}")
    return "".join(d)


def figure_svg(cx, cy, u, t=14.0, ink=INK, verm=VERM, ground=PAPER, disc=None, weight=1.0):
    """One still of the hero figure as SVG: disc, two telemetry rings, marker and the prism."""
    out = []
    if disc:
        out.append(f'<circle cx="{_n(disc[0])}" cy="{_n(disc[1])}" r="{_n(disc[2])}" fill="{verm}" />')
    out.append(f'<path d="{_track(cx, cy, u, 3.55, 1.22, -0.34, t * 0.11)}" fill="none" stroke="{verm}" stroke-width="{weight}" />')
    out.append(f'<path d="{_track(cx, cy, u, 4.15, 1.05, 0.42, -t * 0.08)}" fill="none" stroke="{ink}" stroke-width="{weight}" />')
    m = rot((math.cos(t * 0.32) * 4.25, 0, math.sin(t * 0.32) * 4.25), 0, 1.05, 0.42)
    out.append(f'<circle cx="{_n(cx + m[0] * u)}" cy="{_n(cy + m[1] * u)}" r="{_n(max(3.5, u * 0.13))}" fill="{ink}" />')
    pts = []
    for v in PRISM["P"]:
        q = rot(v, t * 0.2, 0.36, 0.27)
        k = 1 + q[2] * 0.03
        pts.append((cx + q[0] * u * k, cy - q[1] * u * k))
    for edges, width in ((PRISM["E"], weight), (PRISM["B"], weight * 1.7)):
        d = "".join(f"M{_n(pts[a][0])} {_n(pts[a][1])}L{_n(pts[b][0])} {_n(pts[b][1])}" for a, b in edges)
        out.append(f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="{width:.2f}" stroke-linecap="round" stroke-linejoin="round" />')
    for index, filled in PRISM["N"]:
        x, y = pts[index]
        out.append(
            f'<circle cx="{_n(x)}" cy="{_n(y)}" r="{_n(u * 0.2)}" fill="{ink if filled else ground}" stroke="{ink}" stroke-width="{weight * 1.7:.2f}" />'
        )
    return "".join(out)


def mesh_svg(width, height, t=14.0, horizon=0.43, rows=22, rgb="17,19,21", alpha=0.27, coarse=3.0):
    """A still of the hero's perspective ground mesh, coarser than the live canvas."""

    def ground(x, z):
        return (
            0.62 * math.sin(x * 0.21 + t * 0.34) * math.cos(z * 0.16 - t * 0.26)
            + 0.4 * math.sin(x * 0.09 - z * 0.11 + t * 0.17)
            + 0.95 * math.sin(z * 0.07 + 1.3 + t * 0.05) * math.cos(x * 0.045)
        )

    cam = 3.0
    f = max(width, 900) * 0.9
    hz = height * horizon
    zn = f * cam / ((height - hz) * 1.2)
    zr = 11 ** (1 / rows)
    dx = 0.1 * zn / 0.9 * coarse
    half = math.ceil(((zn * 11 * (width / 2)) / f) / dx) + 2
    out, prev, z = [], None, zn
    for k in range(rows + 1):
        u = k / rows
        s = f / z
        row = [(width / 2 + s * ((c - half + 0.5) * dx), hz + s * (cam - ground((c - half + 0.5) * dx, z))) for c in range(half * 2 + 1)]
        a = alpha * (1 - u) ** 0.75 * (0.6 + 0.4 * min(1, u * 5))
        if a > 0.004:
            d = "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in row)
            if prev:
                for (px, py), (qx, qy) in zip(prev, row):
                    if (px < -40 and qx < -40) or (px > width + 40 and qx > width + 40):
                        continue
                    d += f"M{_n(px)} {_n(py)}L{_n(qx)} {_n(qy)}"
            out.append(f'<path d="{d}" fill="none" stroke="rgba({rgb},{a:.3f})" stroke-width="1" />')
        prev = row
        z *= zr
    return "".join(out)


def cross(x, y, r=4.5, color=INK, width=1.2):
    return f'<path d="M{x - r} {y - r}l{2 * r} {2 * r}M{x + r} {y - r}l{-2 * r} {2 * r}" stroke="{color}" stroke-width="{width}" fill="none" />'


# ---------------------------------------------------------------- redaction

_OPEN, _CLOSE, _BASE = "", "", 0xE100


def mark_leaks(text, extra=(), profile="default"):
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
    if profile == "shield":
        out = PRIVATE_KEY_HEADER_PATTERN.sub(lambda m: stash("opsec", m.group(0), "[REDACTED_PRIVATE_KEY]"), out)
        out = ONION_PATTERN.sub(lambda m: stash("opsec", m.group(0), "[REDACTED_ONION]"), out)
        out = PGP_GROUPED_PATTERN.sub(lambda m: stash("opsec", m.group(0), "[REDACTED_PGP]"), out)
        out = PGP_LABELED_PATTERN.sub(
            lambda m: m.group(1) + m.group(2) + stash("opsec", m.group(3), "[REDACTED_PGP]"), out
        )
        out = MATRIX_HANDLE_PATTERN.sub(lambda m: stash("opsec", m.group(0), "[REDACTED_HANDLE]"), out)
        out = MESSENGER_LABELED_PATTERN.sub(
            lambda m: m.group(0)
            if m.group(3).startswith((_OPEN, "[REDACTED"))
            else m.group(1) + m.group(2) + stash("opsec", m.group(3), "[REDACTED_HANDLE]"),
            out,
        )
        out = PHONE_E164_PATTERN.sub(lambda m: stash("opsec", m.group(0), "[REDACTED_PHONE]"), out)
        out = GPS_COORDS_PATTERN.sub(lambda m: stash("opsec", m.group(0), "[REDACTED_COORDS]"), out)
        out = IPV6_CANDIDATE_PATTERN.sub(
            lambda m: stash("ips", m.group(1), "[REDACTED_IP]") if _is_redactable_ipv6(m.group(1)) else m.group(0), out
        )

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
    if "".join(s[2] for s in segments) != redact_text(text, list(extra), profile=profile)[0]:
        sys.exit(f"marked spans disagree with labnote.redact ({profile}) for: {text[:60]!r}")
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
    """Escape committed text and draw each [REDACTED_X] marker as a solid redaction block."""
    return re.sub(r"\[REDACTED_[A-Z_]+\]", lambda m: f'<span class="rx">{m.group(0)}</span>', esc(text))


def count_kinds(turns, kinds=KINDS):
    return {k: sum(1 for _, segs in turns for s in segs if s[0] == k) for k in kinds}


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
    profile = cfg.get("profile", "default")
    kinds = SHIELD_KINDS if profile == "shield" else KINDS
    extra = load_ignore_patterns(out)
    session = load_session(EXAMPLES / cfg["session"])
    records = json.loads((out / ".labnote" / "records.json").read_text())
    crate_text = (out / "ro-crate-metadata.json").read_text()
    provenance = (out / "PROVENANCE.md").read_text()
    settings = json.loads((out / ".labnote.json").read_text())
    record = records[-1]
    turns = [(t, mark_leaks(t.text, extra, profile=profile)) for t in session.turns if t.text.strip()]

    counts = count_kinds(turns, kinds=kinds)
    if counts != record["redaction_counts"]:
        sys.exit(f"{cfg['out']}: marked {counts}, but the recorded audit says {record['redaction_counts']}")
    leaks = scan_leaks(provenance, extra, profile=profile) + scan_leaks(crate_text, extra, profile=profile)
    if leaks:
        sys.exit(f"{cfg['out']}: committed files leak: {leaks}")
    if record["commit_sha"] not in provenance:
        sys.exit(f"{cfg['out']}: PROVENANCE.md and records.json disagree on the commit")

    return {
        **cfg,
        "profile": profile,
        "kinds": kinds,
        "session_obj": session,
        "turns": turns,
        "counts": counts,
        "total": sum(counts.values()),
        "record": record,
        "records": records,
        "crate": json.loads(crate_text),
        "provenance": provenance,
        "disclosure": (out / "disclosure.txt").read_text(),
        "cff": (out / "CITATION.cff").read_text().strip(),
        "repo_name": settings["repo_name"],
        "version": settings["version"],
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
NUMBER_WORDS = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"]


def proposal_list(pattern, what):
    """The first bullet list in the proposal whose every item matches `pattern`.

    The lists are found by what they contain, not by their heading, because
    the proposal's headings and wording are still being edited.
    """
    for kind, payload in proposal_blocks():
        if kind == "ul" and all(re.search(pattern, item) for item in payload):
            return payload
    sys.exit(f"the proposal has no {what}")


def readme():
    return (REPO / "README.md").read_text()


def comparison():
    """The README's comparison table as {tool: {column: cell}}."""
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in readme().splitlines() if line.startswith("|")]
    head, body = rows[0], rows[2:]
    return {row[0].strip("`"): dict(zip(head[1:], row[1:])) for row in body}


def readme_artifacts():
    """The three files the README says the tool writes, as (name, description)."""
    found = re.findall(r"^- `(.+?)`: (.+)$", readme(), flags=re.M)
    if len(found) < 3:
        sys.exit("the README no longer lists the generated artifacts as '- `name`: description'")
    return found


def readme_runtime():
    """The README's one-line statement of what the tool needs to run."""
    line = re.search(r"^(Pure Python[^\n]+)$", readme(), flags=re.M)
    if not line:
        sys.exit("the README no longer states its runtime in a line starting 'Pure Python'")
    return line.group(1).strip()


# ---------------------------------------------------------------- JSON-LD view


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


def posthog_snippet():
    """Return optional PostHog analytics snippet with JS comment lines removed."""
    if POSTHOG is None or not POSTHOG.exists():
        return ""
    lines = [ln for ln in POSTHOG.read_text().splitlines() if not ln.lstrip().startswith("//")]
    snippet = "\n".join(lines)
    if "phc_" not in snippet:
        sys.exit(f"{POSTHOG} has no PostHog project key")
    return snippet


def quickstart_html(commands=QUICKSTART):
    lines = []
    for cmd in commands:
        prog, sub, *flags = cmd.split(" ")
        lines.append(
            f'<span class="p">$ </span><span class="c">{prog}</span> <span class="s">{sub}</span> <span class="f">{esc(" ".join(flags))}</span>'
        )
    return "\n".join(lines)


def turn_html(turn, segments, agent):
    who = "User" if turn.role == "user" else agent
    time = f"<span>{turn.timestamp[11:16]} UTC</span>" if turn.timestamp else ""
    return f'<div class="turn"><div class="who"><b>{esc(who)}</b>{time}</div><div class="say">{segments_html(segments)}</div></div>'


def audit_text(record, kinds=KINDS):
    return ", ".join(f"{k}={record['redaction_counts'][k]}" for k in kinds if k in record["redaction_counts"])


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

    def items(values):
        return "<ul>" + "".join(f"<li>{bars(v)}</li>" for v in values) + "</ul>"

    checked = " checked" if r["human_verified"] else ""
    kinds = d.get("kinds", KINDS)
    if d.get("profile") == "shield":
        signoff_title = "Human verified investigative logic and source safety"
        signoff_sub = "The line the tool never fills in. Tick it once an editor checks the methodology and redactions."
    else:
        signoff_title = "Human verified scientific logic and outputs"
        signoff_sub = "The one line the tool never fills in. Tick it and the RO-Crate record and the journal disclosure change with it."
    return f"""<article class="sheet">
<header class="rpt-hdr"><strong>PROVENANCE.md</strong><span class="mono">{esc(d["repo_name"])} · git-labnote v{esc(d["version"])}</span></header>
<h4>{esc(title)}</h4>
<p class="rpt-note">{inline_md(note)}</p>
<dl class="metrics">{"".join(metrics)}</dl>
<h5 class="entry-head"><span class="sha mono">{esc(r["commit_sha"])}</span>{esc(r["commit_subject"])}</h5>
<dl class="rows">
<dt>Recorded</dt><dd><code>{esc(r["recorded_at"])}</code></dd>
<dt>Agents</dt><dd>{esc(", ".join(r["agents"]))}</dd>
<dt>Models</dt><dd>{esc(", ".join(r["models"]))}</dd>
<dt>Files changed</dt><dd>{files}</dd>
<dt>Intent</dt><dd>{bars(r["intent_summary"])}</dd>
<dt>Key decisions</dt><dd>{items(r["key_decisions"])}</dd>
<dt>Alternatives rejected</dt><dd>{items(r["alternatives_rejected"])}</dd>
</dl>
<label class="signoff"><input type="checkbox"{checked} /><span><strong>{signoff_title}</strong>
<small>{signoff_sub}</small></span></label>
<footer class="rpt-ftr"><span class="mono">Redaction audit: {esc(audit_text(r, kinds=kinds))}</span><span class="ok">{d["leaks_found"]} leaks in committed files</span></footer>
</article>"""


def disclosure_html(d):
    k = d["key"]
    para, checks, _ = split_disclosure(d["disclosure"])
    para_html, n = re.subn(r"(marked )(\d+)( of \d+)", r'\1<b data-live="count">\2</b>\3', esc(para))
    if n != 1:
        sys.exit(f"{d['out']}: disclosure.txt has no 'marked X of N' sentence")
    cff_html = re.sub(r"(recorded on )(\d+)( of \d+)", r'\1<b data-live="count">\2</b>\3', esc(d["cff"]))
    checklist = ""
    if checks:
        rows = []
        for line in checks[1]:
            done, text = line.startswith("[x]"), esc(line[3:].strip())
            text, live = re.subn(r"\((\d+)(/\d+ entries signed off\))", r'(<b data-live="count">\1</b>\2', text)
            rows.append(
                f'<li class="ck{" is-on" if done else ""}"{" data-live-box" if live else ""}>'
                f'<i class="ck-box" aria-hidden="true"></i><span class="ck-state">{"Done" if done else "Open"}: </span><span>{text}</span></li>'
            )
        checklist = f'<p class="legend disc-label">{esc(checks[0])}</p>\n<ul class="checks mono">{"".join(rows)}</ul>'
    return f"""<div class="disc">
<div class="disc-head"><p class="legend">Manuscript methods paragraph</p><button type="button" class="key" data-copy-from="{k}-para">Copy</button></div>
<p class="disc-para" id="{k}-para">{para_html}</p>
{checklist}
<div class="disc-head"><p class="legend">CITATION.cff</p><button type="button" class="key" data-copy-from="{k}-cff">Copy</button></div>
<pre class="cff mono" id="{k}-cff" tabindex="0">{cff_html}</pre>
</div>"""


def demo_html(d, first):
    k, r = d["key"], d["record"]
    kinds = d.get("kinds", KINDS)
    turns = "".join(turn_html(t, segs, d["agent"]) for t, segs in d["turns"])
    cells = "".join(f'<div><b data-count="{kind}">0</b><span class="legend">{kind}</span></div>' for kind in kinds)
    tally_cls = "tally tally-6" if len(kinds) == 6 else "tally"
    models = ", ".join(r["models"])
    meta = [
        ("Session file", d["session"]),
        ("Agent and model", f'{d["agent"]} · {models}'),
        ("Commit", f'{r["commit_sha"]} · {r["commit_subject"]}'),
    ]
    is_shield = d.get("profile") == "shield"
    step2_title = "Committed methodology log" if is_shield else "Committed lab notebook"
    step2_sub = (
        "Saved to git as PROVENANCE.md. Tick the box once an editor verifies the logic and redactions."
        if is_shield
        else "Saved to git as PROVENANCE.md. Tick the box once a human checks the code."
    )
    step3_title = "Signed provenance manifest" if is_shield else "Archive metadata"
    step3_sub = (
        "Structured JSON-LD manifest ready for offline Ed25519 or OpenPGP verification by partner desks."
        if is_shield
        else "RO-Crate 1.1 JSON-LD linking the AI model to each edited file for Zenodo."
    )
    step4_title = "Editorial disclosure" if is_shield else "Journal disclosure"
    step4_sub = (
        "Plain-English methodology note for readers, fact-checkers, and legal review, with zero source leaks."
        if is_shield
        else "Journals ask authors to declare AI use. Copy straight into your Methods section."
    )
    return f"""<div class="demo" id="demo-{k}" data-demo="{k}" data-file="{esc(d["session"])}" data-meta="{esc(json.dumps(meta))}" data-others="{sum(x["human_verified"] for x in d["records"][:-1])}" data-total="{len(d["records"])}"{"" if first else " hidden"}>
<div class="bench">
<div class="bench-col">
<section class="cell cell-raw" aria-label="Raw local transcript">
<header class="cell-head">
<div class="cell-kicker"><p class="step-label">Step 1</p><h3 class="cell-title">Raw local transcript</h3><p class="cell-sub">Stays on your laptop. Red marks are stripped before git ever sees it.</p></div>
<button type="button" class="btn btn-paper toggle" aria-pressed="false"><span>Apply local redactor</span></button>
</header>
<div class="{tally_cls}" aria-label="Redaction audit counts">{cells}</div>
<div class="transcript">{turns}</div>
</section>
<section class="cell cell-crate" aria-label="{step3_title}">
<header class="cell-head">
<div class="cell-kicker"><p class="step-label">Step 3</p><h3 class="cell-title">{step3_title}</h3><p class="cell-sub">{step3_sub}</p></div>
</header>
<p class="readout mono"><span>actionStatus <b data-live="status">PotentialActionStatus</b></span><span>humanVerified <b data-live="verified">false</b></span></p>
<div class="json mono" tabindex="0" aria-label="ro-crate-metadata.json">{json_html(d["crate"])}</div>
</section>
</div>
<div class="bench-col">
<section class="cell cell-prov" aria-label="{step2_title}">
<header class="cell-head">
<div class="cell-kicker"><p class="step-label">Step 2</p><h3 class="cell-title">{step2_title}</h3><p class="cell-sub">{step2_sub}</p></div>
</header>
{provenance_html(d)}
</section>
<section class="cell cell-disc" aria-label="{step4_title}">
<header class="cell-head">
<div class="cell-kicker"><p class="step-label">Step 4</p><h3 class="cell-title">{step4_title}</h3><p class="cell-sub">{step4_sub}</p></div>
</header>
{disclosure_html(d)}
</section>
</div>
</div>
</div>"""


def strip_html():
    """The three tools from the README table: what each one leaves in the repository."""
    table = comparison()
    cells = [
        ("git-ai", "Line blame only", False),
        ("SpecStory", "Raw chat dump", False),
        ("git-labnote", "Redacted decision log + RO-Crate", True),
    ]
    out = []
    for tool, value, ours in cells:
        if tool not in table:
            sys.exit(f"the README comparison table no longer has a row for {tool}")
        row = table[tool]
        sub = f'{row["What it captures"]}. Raw transcript exposure: {row["Raw transcript exposure"][0].lower()}{row["Raw transcript exposure"][1:]}.'
        out.append(
            f'<div class="strip-cell{" is-ours" if ours else ""}"><dt class="lab">{esc(tool)}</dt>'
            f'<dd class="strip-val">{esc(value)}</dd><dd class="strip-sub">{inline_md(sub)}</dd></div>'
        )
    return f'<dl class="strip">{"".join(out)}</dl>'


def roadmap():
    """(months, deliverables, period) from the proposal's schedule and its list of licensed deliverables."""
    schedule = [re.match(MONTH, item).groups() for item in proposal_list(MONTH, "dated schedule")]
    deliverables = proposal_list(LICENCE, "list of licensed deliverables")
    period = f"{schedule[0][0]} to {schedule[-1][0]} {schedule[-1][1]}"
    return schedule, deliverables, period


LOGO_APACHE = '<svg class="brand-ic" width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M15.529 0h-.05c-1.64 0-1.933 2.879-2.675 2.2-1.292-1.18-2.107-.903-2.522-.431a1.45 1.45 0 0 0-.304.548c-.41 1.48 1.05 3.269-.126 2.616-.98-.545-3.185-1.737-4.026-.552-.168.237-.283.567-.322 1.018C5.3 7.825 7.8 9.619 7.302 9.948c-.66.434-1.973-1.042-2.49-.104a1.2 1.2 0 0 0-.097.232c-.482 1.564 2.925 3.67 2.46 4.125-.417.414-.96-.53-1.632-.14a1 1 0 0 0-.225.175c-.76.778-.012 3.02 2.142 4.216A128 128 0 0 0 5.967 24c.178-.062.39-.125.443-.292.08-.327.57-2.316 1.369-5.014 0 0 .145-.553.412-1.463.246-.842.597-1.99 1.032-3.296a76 76 0 0 1 1.61-4.395c.619-1.527 1.307-3.05 2.046-4.4.716-1.31 1.48-2.455 2.27-3.28 0 0-.79 1.14-1.916 3.425a57 57 0 0 0-1.96 4.47 71 71 0 0 0-1.56 4.424 80 80 0 0 0-1.322 4.673c2.486.82 4.775.002 4.853-1.013v-.022c.058-1.075-1.552-.479-1.514-1.125.038-.65 2.812-.004 3.67-1.4a1.6 1.6 0 0 0 .14-.292c.35-.953-.963-1.046-1.07-1.81-.083-.59 3.46.497 4.6-1.652a3 3 0 0 0 .14-.31c.71-1.85-1.855-2.091-3.057-2.52-1.267-.452 1.324-1.664 2.164-2.95.107-.163.218-.376.25-.6.065-.491-.266-1.032-1.913-1.213-1.076-.118 1.29-2.57-.424-3.73a2 2 0 0 0-.163-.1 2 2 0 0 0-.54-.114"/></svg>'
LOGO_GITHUB = '<svg class="brand-ic" width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12"/></svg>'
LOGO_CC = '<svg class="brand-ic" width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M11.983 0c-3.292 0-6.19 1.217-8.428 3.485C1.25 5.819 0 8.844 0 12c0 3.189 1.217 6.148 3.522 8.45C5.827 22.75 8.822 24 11.983 24c3.16 0 6.222-1.25 8.593-3.583C22.815 18.214 24 15.287 24 12c0-3.255-1.186-6.214-3.458-8.483C18.238 1.217 15.275 0 11.983 0zm.033 2.17c2.7 0 5.103 1.02 6.98 2.893 1.843 1.841 2.83 4.274 2.83 6.937 0 2.696-.954 5.063-2.798 6.872-1.943 1.906-4.444 2.926-7.012 2.926-2.601 0-5.038-1.019-6.914-2.893-1.877-1.875-2.93-4.34-2.93-6.905 0-2.597 1.053-5.063 2.93-6.97 1.844-1.874 4.214-2.86 6.914-2.86zM8.68 8.278C6.723 8.278 5.165 9.66 5.165 12c0 2.38 1.465 3.722 3.581 3.722 1.358 0 2.516-.744 3.155-1.874l-1.491-.758c-.333.798-.839 1.037-1.478 1.037-1.105 0-1.61-.917-1.61-2.126 0-1.21.426-2.127 1.61-2.127.32 0 .96.173 1.332.97l1.597-.838c-.68-1.236-1.837-1.728-3.181-1.728zm6.932 0c-1.957 0-3.514 1.382-3.514 3.722 0 2.38 1.464 3.722 3.58 3.722 1.359 0 2.516-.744 3.155-1.874l-1.49-.758c-.333.798-.84 1.037-1.478 1.037-1.105 0-1.611-.917-1.611-2.126 0-1.21.426-2.127 1.61-2.127.32 0 .96.173 1.332.97l1.597-.838c-.68-1.236-1.837-1.728-3.181-1.728z"/></svg>'
LOGO_ZENODO = '<svg class="brand-ic brand-zenodo" width="38" height="14" viewBox="0 7.8 24 8.4" fill="currentColor" aria-hidden="true"><path d="M23.82698 11.163a2.2419 2.2419 0 00-.46698-.68697 2.1499 2.1499 0 00-1.52393-.62697 2.10991 2.10991 0 00-1.20695.36499 2.2469 2.2469 0 00-.49498.45398c-.06.075-.125.17499-.163.23599a2.68689 2.68689 0 00-.20498.46398c.006-.27.046-.67197.20499-.89797V8.52212a.42698.42698 0 00-.137-.32199.44298.44298 0 00-.31698-.132.43998.43998 0 00-.32299.132.43998.43998 0 00-.13.32199v1.73292a2.3699 2.3699 0 00-.59197-.29898 2.1239 2.1239 0 00-1.49994.06 2.1599 2.1599 0 00-1.15295 1.14695l-.024.06a2.2419 2.2419 0 00-.48997-.74697 2.1529 2.1529 0 00-1.52394-.62698 2.10991 2.10991 0 00-.84296.167 2.2299 2.2299 0 00-.68697.45998 2.10591 2.10591 0 00-.46598.68697l-.023.056-.023-.056a2.1549 2.1549 0 00-1.98992-1.31395c-.30098 0-.58197.056-.84196.167a2.2299 2.2299 0 00-.68597.45998c-.2.19599-.35499.42398-.46698.68697l-.02.053-.022-.053a2.2429 2.2429 0 00-.46698-.68698 2.1479 2.1479 0 00-1.52293-.62697 2.10991 2.10991 0 00-.84197.167 2.2289 2.2289 0 00-.64197.41798v-.072a.46298.46298 0 00-.46198-.46298H.53398a.46298.46298 0 000 .92596h2.54889L.091 14.84985a.46198.46198 0 00-.091.27499v.30198c0 .256.207.46298.46298.46298h3.44985a.46198.46198 0 00.46198-.42998 2.1689 2.1689 0 001.34695.47198c.44598 0 .84396-.12 1.19494-.35998.283-.192.50698-.43098.66998-.71997v.62597c0 .127.043.235.13.32199a.43598.43598 0 00.32398.132c.12 0 .22399-.044.31598-.132a.42698.42698 0 00.138-.32199V13.8579h-.002l.002-.003H7.36069a.43998.43998 0 00-.41799.28699l-.074.152a1.23395 1.23395 0 01-.45997.53197 1.23395 1.23395 0 01-.68697.197c-.168 0-.32999-.031-.48498-.095a1.17495 1.17495 0 01-.39999-.27 1.38194 1.38194 0 01-.26998-.39998 1.16495 1.16495 0 01-.1-.47698v-.40598h4.02783v-1.37494a1.23695 1.23695 0 01.36498-.87796 1.23995 1.23995 0 01.88996-.36499c.167 0 .32899.032.48398.095.155.065.289.154.39999.27.112.11499.19999.24898.26898.39997.067.151.102.311.102.47798v3.47686c0 .12799.043.23599.13.32298a.43798.43798 0 00.32398.132c.12 0 .224-.044.31599-.132a.43098.43098 0 00.137-.32299v-.62297a2.1439 2.1439 0 001.86791 1.07795c.29399 0 .57398-.056.83697-.168.26199-.11099.49298-.26398.69297-.45997a2.11191 2.11191 0 00.48398-.73297l.018.047c.111.26199.26699.48998.46598.68697.19999.195.42798.34799.68697.45998.25799.11.53997.167.84296.167a2.1469 2.1469 0 001.52294-.62698c.19499-.196.35098-.42498.46698-.68697l.024-.06.024.06c.115.26199.26998.48998.46598.68697a2.1439 2.1439 0 001.52393.62697c.29398 0 .57397-.056.83696-.168a2.2199 2.2199 0 00.69297-.45997 2.11691 2.11691 0 00.63498-1.52194v-1.78192a2.07991 2.07991 0 00-.173-.83696zM1.15995 14.96485l2.4199-3.25886c-.012.096-.02.194-.02.29399v1.77992c0 .296.058.57398.174.83797.05399.123.11799.23899.18998.34698zm5.81775-2.49989H4.4678v-.46498a1.24195 1.24195 0 01.76498-1.14695c.15199-.064.31498-.096.48998-.096.16799 0 .32998.032.48398.095.15599.065.28998.154.39998.26999.112.115.19999.24899.26999.39998.068.151.1.31099.1.47798zm8.05766 1.31594a1.24895 1.24895 0 01-1.25395 1.24295c-.168 0-.32898-.032-.48498-.096a1.16795 1.16795 0 01-.39998-.26999 1.37594 1.37594 0 01-.26899-.39998 1.15895 1.15895 0 01-.1-.47698v-1.78092a1.23995 1.23995 0 011.25495-1.24295c.16599 0 .32798.032.48198.095.15599.065.28998.154.39998.26999.112.115.201.24899.26999.39998.067.152.101.31099.101.47798zm4.02783 0c0 .167-.033.32599-.1.47798a1.37994 1.37994 0 01-.27.39999 1.15995 1.15995 0 01-.39998.26998 1.25995 1.25995 0 01-.48397.094 1.23195 1.23195 0 01-.88997-.36398 1.24195 1.24195 0 01-.36598-.87796v-1.78093c0-.16699.035-.32598.102-.47798a1.39994 1.39994 0 01.26998-.39998 1.15995 1.15995 0 01.39999-.26999 1.26995 1.26995 0 01.48398-.095 1.24995 1.24995 0 01.88996.36499 1.24995 1.24995 0 01.36398.87796zm4.02782 0a1.22395 1.22395 0 01-.36398.87797c-.116.116-.24999.20499-.39998.26998a1.24995 1.24995 0 01-.48998.094 1.26995 1.26995 0 01-.48498-.095 1.16895 1.16895 0 01-.39999-.26998 1.37994 1.37994 0 01-.26998-.39999 1.15695 1.15695 0 01-.1-.47698v-1.78092a1.23995 1.23995 0 011.25494-1.24295c.167 0 .32799.032.48298.095.156.065.29.154.39999.27.112.11499.20099.24898.26998.39997.067.152.1.311.1.47798v1.77993z"/></svg>'


def deliverable_marks(item):
    """Return official monochrome marks matching the license and host named in a deliverable."""
    marks = []
    if re.search(r"Apache 2\.0", item):
        marks.append(f'<span title="Apache 2.0">{LOGO_APACHE}</span>')
    if re.search(r"GitHub", item):
        marks.append(f'<span title="GitHub">{LOGO_GITHUB}</span>')
    if re.search(r"\bCC(?:\s+BY|\s*0)\b", item):
        marks.append(f'<span title="Creative Commons">{LOGO_CC}</span>')
    if re.search(r"Zenodo", item):
        marks.append(f'<span title="Zenodo">{LOGO_ZENODO}</span>')
    return "".join(marks)


def roadmap_html(schedule, deliverables, period):
    total = len(schedule)
    months = []
    for n, (month, year, text) in enumerate(schedule, 1):
        cls = " is-first" if n == 1 else " is-last" if n == total else ""
        months.append(
            f'<li class="tl-step{cls}">'
            f'<div class="tl-top"><span class="tl-n mono">{n:02d}</span>'
            f'<h4 class="tl-m">{esc(month)} <span>{esc(year)}</span></h4></div>'
            f'<div class="tl-rail" aria-hidden="true"><i class="tl-dot"></i></div>'
            f'<p class="tl-p">{inline_md(text)}</p></li>'
        )
    cards = []
    for n, item in enumerate(deliverables, 1):
        licence = re.search(LICENCE, item).group(0)
        marks = deliverable_marks(item)
        cards.append(
            f'<li class="deliv">'
            f'<div class="deliv-top"><div class="deliv-id"><span class="deliv-n mono">D{n}</span>'
            f'<span class="lab deliv-lic">{esc(licence)}</span></div>'
            f'<div class="deliv-marks">{marks}</div></div>'
            f'<p class="deliv-p">{inline_md(item)}</p></li>'
        )
    artifacts = "".join(f"<div><dt><code>{esc(name)}</code></dt><dd>{inline_md(text[0].upper() + text[1:])}</dd></div>" for name, text in readme_artifacts())
    return f"""<div class="road-block">
<div class="road-head"><h3 class="sub-h">Schedule</h3><p class="lab">{esc(period)}</p></div>
<ol class="tl">{"".join(months)}</ol>
</div>
<div class="road-block">
<div class="road-head"><h3 class="sub-h">What exists at the end</h3><p class="lab">Open licenses &amp; DOI archives</p></div>
<ol class="deliv-grid">{"".join(cards)}</ol>
</div>
<div class="rd">
<p class="lab">Running today, v{esc(json.loads((EXAMPLES / DEMOS[0]["out"] / ".labnote.json").read_text())["version"])}</p>
<h3 class="rd-h">{inline_md(readme_runtime())} Three files land in your repository.</h3>
<dl class="ship-list">{artifacts}</dl>
</div>"""


# Blueprint diagrams for the three pipeline cells, on a 240 x 110 grid.
# Motion lives in styles.css (.pcell-fig): every figure is complete without it.
# Beads are short round dashes on a pathLength="100" copy of a track.
FIG_CAPTURE = """<svg class="pfig-capture" viewBox="0 0 240 110" fill="none">
<g class="ln">
<rect x="6.5" y="8.5" width="52" height="26" /><rect x="6.5" y="42.5" width="52" height="26" /><rect x="6.5" y="76.5" width="52" height="26" />
<path d="M58.5 21.5H92.5V55.5H116M58.5 55.5H116M58.5 89.5H92.5V55.5M122 55.5H131" />
<path d="M138.5 10V100" />
<path d="M138.5 30.5H178M138.5 55.5H178M138.5 80.5H178" class="dash thin" />
<circle cx="138.5" cy="30.5" r="6" class="node" /><circle cx="138.5" cy="80.5" r="6" class="node" />
</g>
<circle cx="138.5" cy="55.5" r="7.5" class="fill-ink" />
<g class="bead">
<path pathLength="100" d="M58.5 21.5H92.5V55.5H138.5" />
<path pathLength="100" d="M58.5 55.5H138.5" class="b2" />
<path pathLength="100" d="M58.5 89.5H92.5V55.5H138.5" class="b3" />
</g>
<rect x="114" y="51.5" width="8" height="8" class="fill" />
<g class="lbl">
<text x="32.5" y="25">.jsonl</text><text x="32.5" y="59">.json</text><text x="32.5" y="93">.md</text>
<text x="183" y="33.5" class="start">a41c0de</text><text x="183" y="58.5" class="start">post-commit</text><text x="183" y="83.5" class="start">9f02b17</text>
</g>
</svg>"""

# The two chips rest on the right sheet. In motion they leave the raw spans and
# cross the scrubber line at x 112.5: vermilion is clipped before it, ink after it.
FIG_REDACT = """<svg class="pfig-redact" viewBox="0 0 240 110" fill="none">
<defs>
<clipPath id="pfig-raw"><rect width="112.5" height="110" /></clipPath>
<clipPath id="pfig-ink"><rect x="112.5" width="127.5" height="110" /></clipPath>
</defs>
<g class="ln">
<rect x="6.5" y="8.5" width="96" height="94" /><rect x="137.5" y="8.5" width="96" height="94" />
<path d="M16 24.5H92M16 38.5H44M72 38.5H92M16 52.5H92M16 66.5H30M62 66.5H92M16 80.5H92M16 94.5H58" class="thin" />
<path d="M147 24.5H223M147 38.5H175M203 38.5H223M147 52.5H223M147 66.5H161M193 66.5H223M147 80.5H223M147 94.5H189" class="thin" />
<path d="M102.5 55.5H128M122 49.5L128 55.5L122 61.5" />
<path d="M112.5 8.5V102.5" class="dash thin" />
</g>
<rect x="46" y="34" width="24" height="9" class="fill" /><rect x="32" y="62" width="28" height="9" class="fill" />
<g clip-path="url(#pfig-raw)"><rect x="177" y="34" width="24" height="9" class="fill chip" /><rect x="163" y="62" width="28" height="9" class="fill chip c2" /></g>
<g clip-path="url(#pfig-ink)"><rect x="177" y="34" width="24" height="9" class="fill-ink chip" /><rect x="163" y="62" width="28" height="9" class="fill-ink chip c2" /></g>
<g class="lbl"><text x="54.5" y="6">RAW</text><text x="185.5" y="6">COMMITTED</text></g>
</svg>"""

FIG_ARCHIVE = """<svg class="pfig-archive" viewBox="0 0 240 110" fill="none">
<g class="ln">
<rect x="6.5" y="8.5" width="92" height="94" />
<path d="M16 22.5H66M16 34.5H88M16 46.5H88M16 58.5H74M16 70.5H88" class="thin" />
<rect x="16.5" y="82.5" width="10" height="10" /><path d="M32 87.5H80" class="thin" />
<path d="M98.5 55.5H134" />
<rect x="136.5" y="42.5" width="44" height="26" />
<path d="M180.5 55.5H192.5V21.5H202M192.5 55.5V89.5H202" />
<rect x="202.5" y="10.5" width="31" height="22" /><rect x="202.5" y="78.5" width="31" height="22" />
</g>
<g class="bead">
<path pathLength="100" d="M98.5 55.5H134" />
<path pathLength="100" d="M180.5 55.5H192.5V21.5H202.5" class="b2" />
<path pathLength="100" d="M180.5 55.5H192.5V89.5H202.5" class="b2" />
</g>
<rect x="130" y="51.5" width="8" height="8" class="fill" />
<path pathLength="1" d="M18.5 87.5L21 90L25 84.5" class="tick" />
<g class="lbl"><text x="158.5" y="59">ACTION</text><text x="218" y="25">APP</text><text x="218" y="93">CODE</text><text x="52.5" y="6">PROVENANCE.md</text><text x="170" y="6">RO-CRATE 1.1</text></g>
</svg>"""


def pipeline_html():
    cells = [
        (
            "A / Capture", "Agent logs · post-commit hook", FIG_CAPTURE, "Session capture at commit time",
            "Reads the session logs your agents already keep on disk: Claude Code and Codex CLI <span class=\"mono\">.jsonl</span>, "
            "generic <span class=\"mono\">.json</span>, and Cursor or Markdown exports. An opt-in <span class=\"mono\">post-commit</span> "
            "hook links recent sessions to the files each commit changed.",
        ),
        (
            "B / Redact", "Fixed patterns · offline", FIG_REDACT, "Deterministic local redaction",
            "Every prompt and summary passes through a fixed-pattern scrubber before anything is written: API keys, bearer tokens, "
            "emails, home paths, non-loopback IPv4 addresses, and your own regexes in <span class=\"mono\">.labnoteignore</span>. "
            "It records a count of what it removed.",
        ),
        (
            "C / Archive", "PROVENANCE.md · RO-Crate 1.1", FIG_ARCHIVE, "Notebook entry and archive record",
            "Appends a short, editable <span class=\"mono\">PROVENANCE.md</span> entry and writes valid RO-Crate 1.1 JSON-LD for a "
            "Zenodo deposit. <span class=\"mono\">labnote verify</span> fails CI if a matching pattern ever appears in the committed files.",
        ),
    ]
    out = []
    for label, spec, fig, title, text in cells:
        out.append(
            f'<li class="pcell"><div class="pcell-top"><p class="lab">{label}</p><p class="lab">{spec}</p></div>'
            f'<div class="pcell-fig" aria-hidden="true"><i class="dot"></i><i class="x"></i>{fig}</div>'
            f'<h3 class="pcell-h">{title}</h3><p class="pcell-p">{text}</p></li>'
        )
    return f'<ol class="cells">{"".join(out)}</ol>'


def ticker_html(items=TICKER):
    return "".join(f'<li>{esc(item)}<i class="x" aria-hidden="true"></i></li>' for item in items)


def json_ld(version):
    graph = [
        {
            "@type": "WebSite",
            "@id": f"{ORIGIN}/#website",
            "url": f"{ORIGIN}/",
            "name": "git-labnote",
            "description": DESCRIPTION,
            "inLanguage": "en",
        },
        {
            "@type": "SoftwareApplication",
            "@id": f"{ORIGIN}/#software",
            "name": "git-labnote",
            "url": f"{ORIGIN}/",
            "description": DESCRIPTION,
            "applicationCategory": "DeveloperApplication",
            "operatingSystem": "macOS, Linux, Windows (Python 3.10+)",
            "softwareVersion": version,
            "softwareRequirements": "Python 3.10 or newer, standard library only",
            "license": "https://spdx.org/licenses/Apache-2.0",
            "codeRepository": REPO_URL,
            "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
            "image": f"{ORIGIN}/og.png",
            "creator": {"@type": "Person", "@id": f"{ORIGIN}/#creator", "name": "Keith Baumwald"},
        },
    ]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, indent=2)


DECK_SHADOW_CSS = """
:host{display:block;width:100%;height:100%;font:400 19px/1.5 var(--font-ui);color:var(--ink);-webkit-font-smoothing:antialiased}
.deck-stage{position:relative;width:1280px;height:720px;overflow:hidden;transform-origin:0 0;background:var(--paper)}
.slide{position:absolute;inset:0;opacity:0;pointer-events:none;transition:opacity .28s ease}
.slide.is-on{opacity:1;pointer-events:auto;z-index:1}
.caption{padding-top:0}
@keyframes d-rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@keyframes d-blink{50%{opacity:0}}
@keyframes d-wipe{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0)}}
@keyframes d-check{from{opacity:0;transform:rotate(-45deg) scale(.6)}to{opacity:1;transform:rotate(-45deg) scale(1)}}
@keyframes d-pop{0%{transform:scale(1)}45%{transform:scale(1.12)}100%{transform:scale(1)}}
@keyframes d-nudge{0%,100%{transform:translateX(0)}50%{transform:translateX(6px)}}
.slide.is-on .big span{animation:d-rise .38s cubic-bezier(.22,1,.36,1) both}
.slide.is-on .big span:nth-child(2){animation-delay:.08s}
.slide.is-on .big span:nth-child(3){animation-delay:.2s}
.slide.is-on .big span:nth-child(4){animation-delay:.32s}
.slide.is-on .big span:nth-child(5){animation-delay:.42s}
.slide.is-on .end dl{animation:d-rise .42s cubic-bezier(.22,1,.36,1) .48s both}
.slide[data-slide="1"] .leak{transition:background-color .24s ease,color .24s ease,box-shadow .24s ease}
.slide[data-slide="1"] .leak.is-dim{background:transparent;color:var(--well-ink);box-shadow:none}
.slide[data-slide="1"] .leak.is-active{background:var(--verm);color:#FEFDFA;box-shadow:0 0 0 2px var(--verm)}
.slide[data-slide="1"] .found li{transition:opacity .28s ease,transform .28s cubic-bezier(.22,1,.36,1),background-color .24s ease,box-shadow .24s ease}
.slide[data-slide="1"] .found li.is-wait{opacity:0;transform:translateX(10px)}
.slide[data-slide="1"] .found li.is-active{background:rgba(232,55,31,.18);box-shadow:inset 3px 0 0 var(--verm)}
.slide[data-slide="1"] .found li.is-active span:last-child{color:#FEFDFA}
.slide[data-slide="1"] .found .n.is-bump{animation:d-pop .24s ease}
.act-btn.is-pressing{transform:translateY(2px) scale(.96);box-shadow:0 0 0 4px rgba(232,55,31,.38)}
.act-btn.is-running{background:var(--ink);box-shadow:inset 0 0 0 1.5px var(--verm)}
.act-btn:hover{filter:brightness(1.06)}
.tline.is-wait{visibility:hidden}
.caret{display:inline-block;width:9px;height:1.05em;margin-left:2px;vertical-align:-.14em;background:var(--verm);animation:d-blink .7s steps(2) infinite}
.facts > div{transition:opacity .32s ease,transform .32s cubic-bezier(.22,1,.36,1)}
.facts > div.is-wait{opacity:0;transform:translateY(10px)}
.slide[data-slide="3"] .panel{transition:opacity .3s ease}
.slide[data-slide="3"] .panel.is-pending{opacity:.42}
.slide[data-slide="3"] .panel:first-child .leak{transition:background-color .22s ease,color .22s ease,box-shadow .22s ease}
.slide[data-slide="3"] .panel:first-child .leak.is-active{background:var(--verm);color:#FEFDFA;box-shadow:0 0 0 2px var(--verm)}
.slide[data-slide="3"] .arrow{color:var(--well-muted);transition:color .24s ease}
.slide[data-slide="3"] .arrow.is-flow{color:var(--verm);animation:d-nudge .65s ease-in-out infinite}
.slide[data-slide="3"] .arrow.is-done{color:var(--pass-lit);animation:none}
.slide[data-slide="3"] .leak.is-red{animation:d-wipe .22s cubic-bezier(.22,1,.36,1) both}
.slide[data-slide="3"] .tally b{transition:color .2s ease,transform .2s ease}
.slide[data-slide="3"] .tally b.is-zero{color:var(--well-muted)}
.slide[data-slide="3"] .tally b.is-bump{animation:d-pop .24s ease}
.slide[data-slide="4"] .tick{transition:background-color .35s ease}
.slide[data-slide="4"] .box{position:relative;transition:background-color .24s ease,border-color .24s ease}
.slide[data-slide="4"] .tick.is-ticked{background:var(--pass)}
.slide[data-slide="4"] .tick.is-ticked .box{background:#FEFDFA;border-color:#FEFDFA}
.slide[data-slide="4"] .tick.is-ticked .box::after{content:"";position:absolute;left:4.5px;top:5px;width:11px;height:6px;border-left:2.6px solid var(--pass);border-bottom:2.6px solid var(--pass);transform:rotate(-45deg);animation:d-check .24s cubic-bezier(.22,1,.36,1) both}
.slide[data-slide="5"] .jl.is-hi{background:rgba(130,178,255,.15);box-shadow:inset 3px 0 0 var(--pre-lit)}
.slide[data-slide="5"] .jl[data-part="root"].is-hi{background:rgba(255,214,102,.13);box-shadow:inset 3px 0 0 var(--std-lit)}
.slide[data-slide="5"] .node.is-wait,.slide[data-slide="5"] .branch.is-wait,.slide[data-slide="5"] .zenodo.is-wait{opacity:0;transform:translateY(10px)}
.slide[data-slide="5"] .node.is-active{background:#23262A;box-shadow:inset 3px 0 0 var(--std-lit)}
.slide[data-slide="5"] .branch.is-active .node{background:#23262A;box-shadow:inset 3px 0 0 var(--pre-lit)}
.slide[data-slide="5"] .branch.is-active::before,.slide[data-slide="5"] .branch.is-active::after{background:var(--pre-lit)}
.slide[data-slide="7"] .sheet,.slide[data-slide="7"] .side .panel,.slide[data-slide="7"] .checks li{transition:opacity .34s ease,transform .34s cubic-bezier(.22,1,.36,1)}
.slide[data-slide="7"] .sheet.is-wait,.slide[data-slide="7"] .side .panel.is-wait{opacity:0;transform:translateY(12px)}
.slide[data-slide="7"] .checks li.is-wait{opacity:0;transform:translateX(8px)}
@media (prefers-reduced-motion:reduce){
  .slide,.slide *{animation:none!important;transition:none!important}
  .tline.is-wait,.facts > div.is-wait,.found li.is-wait,.slide[data-slide="5"] .node.is-wait,.slide[data-slide="5"] .branch.is-wait,.slide[data-slide="5"] .zenodo.is-wait,.slide[data-slide="7"] .sheet.is-wait,.slide[data-slide="7"] .side .panel.is-wait,.slide[data-slide="7"] .checks li.is-wait{visibility:visible!important;opacity:1!important;transform:none!important}
  .slide[data-slide="3"] .panel.is-pending{opacity:1!important}
  .slide[data-slide="1"] .leak.is-dim{background:rgba(255,145,126,.13);color:var(--post-lit);box-shadow:inset 0 -2px 0 var(--post-lit)}
}
"""


def walkthrough_html():
    """Render the 9-slide walkthrough as a native Shadow DOM deck with interactive bar tooltips."""
    if str(SITE) not in sys.path:
        sys.path.insert(0, str(SITE))
    sys.modules.setdefault("build", sys.modules[__name__])
    import build_video_frames as vf  # noqa: E402

    built = vf.slides()
    total = len(built)
    slides_markup = []
    bars_markup = []
    for i, ((body, caption), chapter, sec) in enumerate(zip(built, CHAPTERS, vf.SECONDS)):
        n = i + 1
        dark = n in vf.DARK
        on = " is-on" if i == 0 else ""
        slides_markup.append(
            f'<article class="slide{" dark" if dark else ""}{on}" data-slide="{i}">'
            f'<header class="topbar"><div class="wordmark">{mark(24, WELL_INK if dark else INK)}<span>GIT-LABNOTE</span></div>'
            f'<div class="where"><span class="chapter">{esc(chapter)}</span><span><b>{n:02d}</b> / {total:02d}</span></div></header>'
            f'<div class="content">{body}</div>'
            f'<footer class="caption"><p>{esc(caption)}</p></footer>'
            f"</article>"
        )
        tip_align = " tip-left" if i <= 1 else " tip-right" if i >= total - 2 else ""
        bars_markup.append(
            f'<button type="button" class="deck-seg{" is-on" if i == 0 else ""}" role="tab" '
            f'aria-selected="{"true" if i == 0 else "false"}" aria-label="Step {n}: {esc(chapter)}" '
            f'data-slide="{i}" data-chapter="{esc(chapter)}" data-sec="{sec}">'
            f'<span class="deck-track"><span class="deck-fill"></span></span>'
            f'<span class="deck-tip{tip_align}" role="tooltip">'
            f'<span class="deck-tip-head mono">{n:02d} / {esc(chapter)}</span>'
            f'<span class="deck-tip-body">{esc(caption)}</span>'
            f"</span></button>"
        )

    return f"""<div class="deck" id="deck">
<div class="deck-viewport" id="deckViewport" aria-live="polite" aria-label="Interactive 9-step walkthrough"></div>
<template id="deckTemplate"><style>{TOKENS}{vf.CSS}{DECK_SHADOW_CSS}</style><div class="deck-stage">{"".join(slides_markup)}</div></template>
<div class="deck-bars" role="tablist" aria-label="Walkthrough steps">{"".join(bars_markup)}</div>
<div class="deck-bar">
<div class="deck-ctl">
<button type="button" class="deck-btn" id="deckPlay" aria-pressed="true" aria-label="Pause walkthrough">
<svg class="ic-pause" width="12" height="12" viewBox="0 0 12 12" fill="currentColor" aria-hidden="true"><rect x="2" y="1.5" width="3" height="9"/><rect x="7" y="1.5" width="3" height="9"/></svg>
<svg class="ic-play" width="12" height="12" viewBox="0 0 12 12" fill="currentColor" aria-hidden="true"><path d="M2.5 1.5L10.5 6L2.5 10.5Z"/></svg>
<span class="deck-play-lbl">Pause</span>
</button>
<button type="button" class="deck-btn deck-sq" id="deckPrev" aria-label="Previous slide"><svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M8 2L4 6L8 10"/></svg></button>
<button type="button" class="deck-btn deck-sq" id="deckNext" aria-label="Next slide"><svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M4 2L8 6L4 10"/></svg></button>
</div>
<p class="deck-now mono" id="deckNow">01 / {total:02d} · {esc(CHAPTERS[0])}</p>
</div>
</div>"""


def page():
    demos = [load_demo(cfg) for cfg in DEMOS]
    first = demos[0]
    schedule, deliverables, period = roadmap()
    months, count = NUMBER_WORDS[len(schedule)], NUMBER_WORDS[len(deliverables)].lower()
    pdf_ver = hashlib.sha256(PROPOSAL_MD.read_bytes() + (SITE / "build_pdf.py").read_bytes()).hexdigest()[:8]
    css_ver = hashlib.sha256((SITE / "src" / "styles.css").read_bytes()).hexdigest()[:8]
    js_ver = hashlib.sha256((SITE / "src" / "site.js").read_bytes()).hexdigest()[:8]
    keys = "".join(
        f'<button type="button" class="camp-key" data-demo="{d["key"]}" aria-controls="demo-{d["key"]}" aria-pressed="{str(i == 0).lower()}">'
        f'<span class="ck-name">{d["field"]}</span><span class="ck-spec mono">{d["agent"]} · {esc(Path(d["session"]).suffix)}</span></button>'
        for i, d in enumerate(demos)
    )
    steps = "".join(
        f'<li><button type="button" class="step-btn{" is-on" if i == 0 else ""}" data-slide="{i}"><span class="mono">{i + 1:02d}</span><span>{esc(c)}</span></button></li>'
        for i, c in enumerate(CHAPTERS)
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{TITLE}</title>
  <meta name="description" content="{DESCRIPTION}" />
  <meta name="author" content="Keith Baumwald" />
  <meta name="theme-color" content="{PAPER}" />
  <link rel="canonical" href="{ORIGIN}/" />
  <meta property="og:locale" content="en_US" />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="git-labnote" />
  <meta property="og:title" content="{TITLE}" />
  <meta property="og:description" content="{DESCRIPTION}" />
  <meta property="og:url" content="{ORIGIN}/" />
  <meta property="og:image" content="{ORIGIN}/og.png" />
  <meta property="og:image:type" content="image/png" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:image:alt" content="{OG_ALT}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{TITLE}" />
  <meta name="twitter:description" content="{DESCRIPTION}" />
  <meta name="twitter:image" content="{ORIGIN}/og.png" />
  <meta name="twitter:image:alt" content="{OG_ALT}" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="icon" href="/favicon-32.png" type="image/png" sizes="32x32" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" sizes="180x180" />
  <script type="application/ld+json">
{json_ld(first["version"])}
  </script>
{posthog_snippet()}
{FONTS}
  <link rel="stylesheet" href="./styles.css?v={css_ver}" />
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>

  <header class="bar">
    <div class="plate bar-in">
      <a class="wordmark" href="#top" aria-label="git-labnote home">{mark()}<span>GIT-LABNOTE</span></a>
      <nav class="bar-nav" aria-label="Sections">
        <a href="#video">Tour</a>
        <a href="#demo">Demo</a>
        <a href="#roadmap">Roadmap</a>
        <a href="#extensions">Extensions</a>
        <a href="{REPO_URL}" target="_blank" rel="noopener">GitHub</a>
        <a href="/proposal.pdf?v={pdf_ver}" target="_blank" rel="noopener">PDF</a>
      </nav>
      <p class="bar-tele" aria-hidden="true"><span id="utc"></span><span class="tele-loc">Apache 2.0 · RO-Crate&nbsp;1.1</span></p>
    </div>
  </header>

  <main id="main">
    <section class="hero" id="top">
      <canvas class="hero-canvas" id="heroMesh" aria-hidden="true"></canvas>
      <div class="plate hero-in">
        <p class="lab hero-fig">Fig. 01 / Local-first provenance CLI, v{esc(first["version"])}</p>
        <div class="hero-obj" id="heroObj">
          <div class="hero-spin" id="heroSpin" role="img" tabindex="0" aria-label="Interactive commit cube. Drag or use arrow keys to spin."></div>
          <p class="lab hero-figb">Fig. 01B / Commit {esc(first["record"]["commit_sha"])}. One AI session, kept as a redacted notebook entry and an RO-Crate record.</p>
        </div>
        <h1 class="hero-h">
          <span class="hl">AI session</span>
          <span class="hl hl-to"><i aria-hidden="true"></i>to</span>
          <span class="hl hl-out">Lab notebook</span>
        </h1>
        <div class="hero-foot">
          <div class="hero-say">
            <p class="hero-lede">AI writes the analysis code. Keep the lab notebook.</p>
            <p class="hero-sub">git-labnote turns local AI coding sessions into a short, privacy-scrubbed notebook entry in your repository: what was asked, what was decided, what was rejected, and what a human checked.</p>
            <div class="hero-acts">
              <a class="btn" href="#video">Interactive tour</a>
              <a class="btn btn-soft" href="#demo">Inspect live demo</a>
              <a class="btn btn-soft" href="/proposal.pdf?v={pdf_ver}" target="_blank" rel="noopener">Read 5-page PDF</a>
            </div>
          </div>
          <div class="hero-side">
            <div class="qs">
              <div class="qs-head"><p class="lab">Quickstart</p><span class="mono qs-tag">Python 3.10+ · Offline</span></div>
              <pre class="mono">{quickstart_html()}</pre>
              <div class="qs-foot">
                <p class="mono">Runs offline. Raw transcripts never leave your machine.</p>
                <button type="button" class="key key-icon key-paper" data-copy="{esc(chr(10).join(QUICKSTART))}" aria-label="Copy quickstart commands" title="Copy quickstart commands">
                  <svg class="ic-copy" width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                    <rect x="5.5" y="5.5" width="8.5" height="8.5" stroke="currentColor" stroke-width="1.5" />
                    <path d="M10.5 5.5V2H2V10.5H5.5" stroke="currentColor" stroke-width="1.5" />
                  </svg>
                  <svg class="ic-ok" width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                    <path d="M3 8.5L6.5 12L13.5 4.5" stroke="currentColor" stroke-width="1.8" />
                  </svg>
                </button>
              </div>
            </div>
            <dl class="hero-spec" aria-label="git-labnote at a glance">
              <div><dt class="lab">Uploaded</dt><dd>0 bytes</dd></div>
              <div><dt class="lab">Dependencies</dt><dd>0</dd></div>
              <div><dt class="lab">Metadata</dt><dd>RO-Crate 1.1</dd></div>
            </dl>
          </div>
        </div>
      </div>
    </section>

    <div class="ticker" id="ticker" aria-label="git-labnote at a glance">
      <div class="ticker-track">
        <ul class="ticker-set">{ticker_html()}</ul>
      </div>
    </div>

    <section class="sec" id="gap" aria-labelledby="gapTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">00 / The gap</p>
          <h2 class="rail-h" id="gapTitle"><span>The code is committed.</span> <span class="ho">The reasoning is gone.</span></h2>
        </header>

        <div class="pain">
          <p class="manifesto">
            <b>A short prompt can produce a working analysis script in two minutes.</b>
            <span>It can also pick an outlier cutoff, a baseline window and a library, and throw away two methods on the way. When the terminal closes, that reasoning goes with it.</span>
            <b>git-labnote writes it down before the commit lands.</b>
          </p>

          <figure class="dial">
            <svg viewBox="0 0 440 440" role="img" aria-label="git-labnote at the centre of four open standards: RO-Crate 1.1, CITATION.cff, FAIR4RS and JOSS">
              <circle class="ring" cx="220" cy="220" r="200" />
              <circle class="dots" cx="220" cy="220" r="172" />
              <g class="sweep">
                <line class="hand" x1="220" y1="220" x2="420" y2="220" />
                <circle class="tip" cx="392" cy="220" r="5" />
              </g>
              <g class="sway" style="--d:13s;--a:-7deg;--b:9deg">
                <path class="arc arc-verm" id="arcCrate" d="M237.4 419.2A200 200 0 0 0 413.2 271.8" />
                <text dy="3.8"><textPath href="#arcCrate" startOffset="50%" text-anchor="middle">RO-CRATE 1.1</textPath></text>
              </g>
              <g class="sway" style="--d:17s;--a:8deg;--b:-10deg">
                <path class="arc arc-ink" id="arcCff" d="M79 182.2A146 146 0 0 1 245.3 76.2" />
                <text class="on-ink" dy="3.8"><textPath href="#arcCff" startOffset="50%" text-anchor="middle">CITATION.CFF</textPath></text>
              </g>
              <g class="sway" style="--d:11s;--a:-8deg;--b:8deg">
                <path class="arc arc-amber" id="arcFair" d="M108.4 210.2A112 112 0 0 0 210.2 331.6" />
                <text dy="3.8"><textPath href="#arcFair" startOffset="50%" text-anchor="middle">FAIR4RS</textPath></text>
              </g>
              <g class="sway" style="--d:15s;--a:7deg;--b:-9deg">
                <path class="arc arc-ink" id="arcJoss" d="M258.3 114.8A112 112 0 0 1 317 276" />
                <text class="on-ink" dy="3.8"><textPath href="#arcJoss" startOffset="50%" text-anchor="middle">JOSS</textPath></text>
              </g>
              <circle class="hub" cx="220" cy="220" r="52" />
              <text class="hub-t" x="220" y="225" text-anchor="middle">LABNOTE</text>
              <path class="reg" d="M50 62l12 12M62 62l-12 12" />
              <path class="reg" d="M58 366l12 12M70 366l-12 12" />
              <path class="reg reg-v" d="M384 40l12 12M396 40l-12 12" />
            </svg>
            <figcaption class="lab dial-cap">Fig. 02 / Four open standards, one local record</figcaption>
          </figure>
        </div>

        {strip_html()}
      </div>
    </section>

    <section class="sec sec-tight" id="video" aria-labelledby="videoTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">01 / Interactive walkthrough</p>
          <h2 class="rail-h" id="videoTitle"><span>The whole loop,</span> <span>step by step.</span></h2>
        </header>
        <div class="intro">
          <p>One climate-science session, from the raw transcript to the paragraph a journal asks for.</p>
        </div>
        <figure class="film">
          <div class="film-frame">
            <i class="x" aria-hidden="true"></i><i class="x" aria-hidden="true"></i><i class="x" aria-hidden="true"></i><i class="x" aria-hidden="true"></i>
            {walkthrough_html()}
          </div>
          <figcaption class="film-cap">
            <p class="lab">Fig. 03 / 9 interactive steps · hover any bar or click to jump</p>
            <ol class="steps">{steps}</ol>
          </figcaption>
        </figure>
      </div>
    </section>

    <section class="sec sec-tight" id="pipeline" aria-labelledby="howTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">02 / Deterministic pipeline</p>
          <h2 class="rail-h" id="howTitle"><span>Three steps.</span> <span>Zero uploads.</span></h2>
        </header>
        <div class="intro">
          <p>The redactor is fixed patterns in the Python standard library, with no network calls. Pulling decisions out of a messy chat is heuristic and will miss nuance, so the entry is plain Markdown you are meant to correct before a release.</p>
        </div>
        {pipeline_html()}
      </div>
    </section>

    <section class="well" id="demo" aria-labelledby="demoTitle">
      <div class="plate">
        <header class="rail">
          <p class="lab rail-n">03 / Live provenance artifact</p>
          <h2 class="rail-h" id="demoTitle"><span>Real sessions.</span> <span>Real output.</span></h2>
        </header>
        <div class="intro">
          <p class="lab">Fig. 04 / Live, in your browser</p>
          <p>Three sample sessions from three agents. Apply the redactor to the local transcript, then tick the sign-off box on the committed notebook entry. The RO-Crate record and the journal disclosure change with it.</p>
        </div>

        <div class="camp-rail">
          <div class="camp-keys" role="group" aria-label="Discipline">{keys}</div>
          <dl class="camp-meta" id="campMeta"></dl>
        </div>

        {"".join(demo_html(d, i == 0) for i, d in enumerate(demos))}

        <footer class="well-foot mono">
          <span class="proof">0 B uploaded</span>
          <span>Every redaction, RO-Crate graph, and checklist on this page comes from a real git-labnote CLI run.</span>
        </footer>
      </div>
    </section>

    <section class="sec" id="roadmap" aria-labelledby="roadTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">04 / {months}-month roadmap &amp; deliverables</p>
          <h2 class="rail-h" id="roadTitle"><span>{months} months.</span> <span>{count.capitalize()} open deliverables.</span></h2>
        </header>
        <div class="intro">
          <p>Proposed to the Research Software Catalyst Fund for {period}. Everything ships open: <a href="{REPO_URL}" target="_blank" rel="noopener">Apache 2.0 on GitHub</a>, CC BY 4.0 and CC0 on Zenodo.</p>
        </div>
        {roadmap_html(schedule, deliverables, period)}
      </div>
    </section>

    <section class="sec sec-tight" id="extensions" aria-labelledby="extTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">05 / Domain extensions</p>
          <h2 class="rail-h" id="extTitle"><span>One open core.</span> <span class="ho">Focused profiles.</span></h2>
        </header>
        <div class="intro">
          <p>The core CLI stays minimal and dependency-free. Specialized open-source profiles build on the same local redaction engine for communities with stricter threat models or distinct workflows.</p>
        </div>
        <div class="ext-grid">
          <a class="ext-card" href="/shield/">
            <div>
              <div class="ext-top"><span class="lab ext-tag">Active prototype · Apache 2.0</span><span class="mono lab">v{esc(first["version"])}</span></div>
              <h3 class="ext-h">git-labnote Shield</h3>
              <p class="ext-p">Source protection, OPSEC redaction (Tor .onion, PGP fingerprints, Signal and Matrix handles, GPS coordinates, IPv6), blocking pre-commit leak gates, and local transcript purge for investigative journalists and human-rights researchers.</p>
            </div>
            <div class="ext-foot"><code class="ext-cmd">labnote init --profile shield --pre-commit</code><span class="ext-go">Open Shield</span></div>
          </a>
          <div class="ext-card is-soon">
            <div>
              <div class="ext-top"><span class="lab ext-tag">Planned · Open standards</span><span class="mono lab">2027</span></div>
              <h3 class="ext-h">Domain ecosystem profiles</h3>
              <p class="ext-p">Upcoming community extensions built on the same local engine: native R and Quarto bindings for biostatistics and agricultural trials, plus geofence-scrubbing conservation profiles for field ecology teams.</p>
            </div>
            <div class="ext-foot"><code class="ext-cmd">Apache 2.0 · Zero telemetry</code><span class="lab">Roadmap</span></div>
          </div>
        </div>
      </div>
    </section>
  </main>

  <footer class="base" id="open">
    <div class="plate base-in">
      <p class="lab">06 / Open by default</p>
      <p class="base-h"><span>Keep the <i class="base-disc" id="baseDisc" aria-hidden="true"></i></span> <span class="fo">lab notebook.</span></p>
      <div class="base-row">
        <a class="base-site" href="{ORIGIN}/">git-labnote.org</a>
        <a class="btn btn-paper" href="/proposal.pdf?v={pdf_ver}" target="_blank" rel="noopener">Read 5-page PDF</a>
        <a class="btn btn-paper btn-gh" href="{REPO_URL}" target="_blank" rel="noopener"><svg class="gh-mark" width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8"/></svg>View on GitHub</a>
        <p class="lab base-note">The full plan, budget and schedule are in the five-page proposal.</p>
      </div>
      <dl class="entity">
        <div class="entity-row"><dt class="lab">Software</dt><dd>Apache 2.0 <span class="entity-note">CLI, git hook, CI leak gate</span></dd></div>
        <div class="entity-row"><dt class="lab">Profile and report</dt><dd>CC BY 4.0 <span class="entity-note">Zenodo, with DOI</span></dd></div>
        <div class="entity-row"><dt class="lab">Redaction test corpus</dt><dd>CC0 <span class="entity-note">Zenodo, with DOI</span></dd></div>
        <div class="entity-row"><dt class="lab">Author</dt><dd>Keith Baumwald <span class="entity-note">Applying as an individual</span></dd></div>
      </dl>
    </div>
  </footer>

  <script src="./site.js?v={js_ver}"></script>
</body>
</html>
"""


def shield_pipeline_html():
    cells = [
        (
            "A / OPSEC Redact", "Shield profile · offline", FIG_REDACT, "Source-protection redaction",
            "Extends the deterministic local scrubber to catch Tor <span class=\"mono\">.onion</span> URLs, PGP fingerprints, "
            "Signal and Matrix handles, E.164 phone numbers, high-precision GPS coordinates, SSH keys, IPv6 relays, and custom "
            "case aliases in <span class=\"mono\">.labnoteignore</span>.",
        ),
        (
            "B / Block Leaks", "Pre-commit hook · CI gate", FIG_CAPTURE, "Hard pre-commit leak gate",
            "Installs a blocking <span class=\"mono\">pre-commit</span> hook via <span class=\"mono\">labnote init --profile shield --pre-commit</span>. "
            "Commits abort immediately if any protected pattern or raw agent transcript folder (<span class=\"mono\">.specstory</span>, "
            "<span class=\"mono\">.claude</span>, <span class=\"mono\">.cursor</span>) enters the repository tree.",
        ),
        (
            "C / Purge &amp; Verify", "audit-logs · Signed manifest", FIG_ARCHIVE, "Local log hygiene and audit trail",
            "Inventories residual local AI session transcripts with <span class=\"mono\">labnote audit-logs</span> so reporters can "
            "purge raw chats after distilling the safe methodology record, shrinking forensic exposure at border checks while keeping "
            "a verifiable, human-signed audit trail.",
        ),
    ]
    out = []
    for label, spec, fig, title, text in cells:
        out.append(
            f'<li class="pcell"><div class="pcell-top"><p class="lab">{label}</p><p class="lab">{spec}</p></div>'
            f'<div class="pcell-fig" aria-hidden="true"><i class="dot"></i><i class="x"></i>{fig}</div>'
            f'<h3 class="pcell-h">{title}</h3><p class="pcell-p">{text}</p></li>'
        )
    return f'<ol class="cells">{"".join(out)}</ol>'


def shield_strip_html():
    cells = [
        (
            "SpecStory",
            "Raw chat dump",
            "Archives full AI transcripts into .specstory/ inside the repository. Raw transcript exposure: high (leaks source handles, paths, and tokens).",
            False,
        ),
        (
            "gitleaks / trufflehog",
            "Cloud API keys only",
            "Catches standard cloud credentials in commits. Does not parse AI session logs, scrub .onion/PGP/Signal/GPS metadata, or purge local agent caches.",
            False,
        ),
        (
            "git-labnote Shield",
            "OPSEC scrubber + log purge",
            "Deterministic source-protection redaction, blocking pre-commit leak gate, residual local transcript purge, and verifiable editorial sign-off.",
            True,
        ),
    ]
    out = []
    for tool, value, sub, ours in cells:
        out.append(
            f'<div class="strip-cell{" is-ours" if ours else ""}"><dt class="lab">{esc(tool)}</dt>'
            f'<dd class="strip-val">{esc(value)}</dd><dd class="strip-sub">{inline_md(sub)}</dd></div>'
        )
    return f'<dl class="strip">{"".join(out)}</dl>'


def shield_page():
    demo = load_demo(SHIELD_DEMO)
    css_ver = hashlib.sha256((SITE / "src" / "styles.css").read_bytes()).hexdigest()[:8]
    js_ver = hashlib.sha256((SITE / "src" / "site.js").read_bytes()).hexdigest()[:8]
    title = "git-labnote Shield: source-safe AI provenance for investigative journalism and human rights"
    desc = (
        "An offline, open-source git-labnote extension that strips Tor .onion URLs, PGP fingerprints, Signal/Matrix handles, "
        "GPS coordinates, and case aliases from AI coding transcripts, blocks leaks pre-commit, and purges residual local logs."
    )
    milestones = [
        (
            "Months 1 to 3",
            "M1",
            "Expand --profile shield across five coding agents with Cyrillic, Arabic, Farsi, and Spanish alias rules; harden blocking pre-commit hooks and cross-OS labnote audit-logs --purge; publish synthetic OPSEC Test Corpus v1.0.",
        ),
        (
            "Months 4 to 5",
            "M2",
            "Ship offline Ed25519 and OpenPGP signed methodology manifests with SHA-256 script hashes, plus offline-first OPSEC and local-LLM pairing guides translated into Russian, Arabic, Farsi, and Spanish.",
        ),
        (
            "Months 6 to 8",
            "M3",
            "Run paid three-week field pilots with four independent investigative journalism or HRD data teams operating in repressive contexts, alongside an independent digital-security and local-forensics red-team audit.",
        ),
        (
            "Month 9",
            "M4",
            "Remediate all security audit findings and field usability issues, ship signed reproducible v1.0 releases under Apache 2.0, and distribute through GIJN, Access Now Helpline, and digital-security trainer networks.",
        ),
    ]
    tl_items = []
    for n, (when, tag, text) in enumerate(milestones, 1):
        cls = " is-first" if n == 1 else " is-last" if n == len(milestones) else ""
        tl_items.append(
            f'<li class="tl-step{cls}">'
            f'<div class="tl-top"><span class="tl-n mono">{tag}</span>'
            f'<h4 class="tl-m">{esc(when)}</h4></div>'
            f'<div class="tl-rail" aria-hidden="true"><i class="tl-dot"></i></div>'
            f'<p class="tl-p">{esc(text)}</p></li>'
        )
    deliverables = [
        ("Apache 2.0 on GitHub", "git-labnote Shield v1.0: hardened OPSEC redactor across 5 coding agents, blocking pre-commit leak gate, cross-OS local transcript purge, and signed methodology manifests."),
        ("CC0", "Synthetic OPSEC Redaction Test Corpus v1.0 seeded with fake whistleblower handles, .onion drops, PGP keys, GPS fixes, and multilingual aliases so other tools can benchmark leak prevention safely."),
        ("CC BY 4.0", "Offline-first OPSEC and local-LLM pairing quickstarts in English, Russian, Arabic, Farsi, and Spanish for investigative desks and digital-security trainers."),
        ("CC BY 4.0", "Public field-pilot evaluation across four anonymized at-risk data teams plus the complete independent digital-security and local-forensics audit report."),
    ]
    deliv_cards = []
    for n, (lic, text) in enumerate(deliverables, 1):
        deliv_cards.append(
            f'<li class="deliv">'
            f'<div class="deliv-top"><div class="deliv-id"><span class="deliv-n mono">D{n}</span>'
            f'<span class="lab deliv-lic">{esc(lic)}</span></div>'
            f'<div class="deliv-marks">{deliverable_marks(lic)}</div></div>'
            f'<p class="deliv-p">{esc(text)}</p></li>'
        )
    budget_rows = [
        ("Software engineering, threat corpus, and documentation (90 days at $600/day)", "$54,000", False),
        ("Paid field pilots with 4 at-risk investigative journalism / HRD data teams ($4,500 each)", "$18,000", False),
        ("Independent digital-security and local-forensics red-team audit", "$15,000", False),
        ("Multilingual OPSEC guide localization (RU, AR, FA, ES) and cross-OS test harness", "$8,000", False),
        ("Indirect costs", "$0", False),
        ("Total (9 months, deliverable-gated payment-on-delivery milestones)", "$95,000", True),
    ]
    budget_html = "".join(
        f'<div{" class=\"is-total\"" if total else ""}><dt>{esc(label)}</dt><dd>{esc(amt)}</dd></div>'
        for label, amt, total in budget_rows
    )
    key_btn = (
        f'<button type="button" class="camp-key" data-demo="shield" aria-controls="demo-shield" aria-pressed="true">'
        f'<span class="ck-name">{esc(demo["field"])}</span>'
        f'<span class="ck-spec mono">{esc(demo["agent"])} · Shield profile</span></button>'
    )
    ld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": "git-labnote Shield",
            "url": f"{ORIGIN}/shield/",
            "description": desc,
            "applicationCategory": "SecurityApplication",
            "operatingSystem": "macOS, Linux, Windows (Python 3.10+)",
            "softwareVersion": demo["version"],
            "license": "https://spdx.org/licenses/Apache-2.0",
            "codeRepository": REPO_URL,
            "isAccessibleForFree": True,
            "creator": {"@type": "Person", "name": "Keith Baumwald"},
        },
        indent=2,
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(desc)}" />
  <meta name="author" content="Keith Baumwald" />
  <meta name="theme-color" content="{PAPER}" />
  <link rel="canonical" href="{ORIGIN}/shield/" />
  <meta property="og:locale" content="en_US" />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="git-labnote" />
  <meta property="og:title" content="{esc(title)}" />
  <meta property="og:description" content="{esc(desc)}" />
  <meta property="og:url" content="{ORIGIN}/shield/" />
  <meta property="og:image" content="{ORIGIN}/og.png" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{esc(title)}" />
  <meta name="twitter:description" content="{esc(desc)}" />
  <meta name="twitter:image" content="{ORIGIN}/og.png" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="icon" href="/favicon-32.png" type="image/png" sizes="32x32" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" sizes="180x180" />
  <script type="application/ld+json">
{ld}
  </script>
{posthog_snippet()}
{FONTS}
  <link rel="stylesheet" href="/styles.css?v={css_ver}" />
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>

  <header class="bar">
    <div class="plate bar-in">
      <a class="wordmark" href="/" aria-label="git-labnote home">{mark()}<span>GIT-LABNOTE</span></a>
      <nav class="bar-nav" aria-label="Sections">
        <a href="#threat">Threat</a>
        <a href="#defense">Defense</a>
        <a href="#demo">Demo</a>
        <a href="#roadmap">Roadmap</a>
        <a href="/">Core</a>
        <a href="{REPO_URL}" target="_blank" rel="noopener">GitHub</a>
      </nav>
      <p class="bar-tele" aria-hidden="true"><span id="utc"></span><span class="tele-loc">Shield Profile · Apache 2.0</span></p>
    </div>
  </header>

  <main id="main">
    <section class="hero" id="top">
      <canvas class="hero-canvas" id="heroMesh" aria-hidden="true"></canvas>
      <div class="plate hero-in">
        <p class="lab hero-fig">Fig. 01 / git-labnote Shield · OPSEC extension, v{esc(demo["version"])}</p>
        <div class="hero-obj" id="heroObj">
          <div class="hero-spin" id="heroSpin" role="img" tabindex="0" aria-label="Interactive commit cube. Drag or use arrow keys to spin."></div>
          <p class="lab hero-figb">Fig. 01B / Commit {esc(demo["record"]["commit_sha"])}. One investigative AI session, scrubbed of 11 OPSEC and source identifiers before commit.</p>
        </div>
        <h1 class="hero-h">
          <span class="hl">AI session</span>
          <span class="hl hl-to"><i aria-hidden="true"></i>to</span>
          <span class="hl hl-out">Source shield</span>
        </h1>
        <div class="hero-foot">
          <div class="hero-say">
            <p class="hero-lede">Verify AI-assisted investigations. Protect the sources behind them.</p>
            <p class="hero-sub">git-labnote Shield is an offline, zero-dependency profile built on git-labnote for investigative journalists, OSINT desks, and human-rights researchers. It strips whistleblower metadata before commit, blocks raw agent folders, and audits residual local transcripts for safe purge.</p>
            <div class="hero-acts">
              <a class="btn" href="#demo">Inspect live demo</a>
              <a class="btn btn-soft" href="#roadmap">9-month plan</a>
              <a class="btn btn-soft" href="/">Core tool</a>
            </div>
          </div>
          <div class="hero-side">
            <div class="qs">
              <div class="qs-head"><p class="lab">Shield quickstart</p><span class="mono qs-tag">Python 3.10+ · Air-gapped</span></div>
              <pre class="mono">{quickstart_html(SHIELD_QUICKSTART)}</pre>
              <div class="qs-foot">
                <p class="mono">Zero network calls. Zero third-party packages. Runs offline.</p>
                <button type="button" class="key key-icon key-paper" data-copy="{esc(chr(10).join(SHIELD_QUICKSTART))}" aria-label="Copy shield commands" title="Copy shield commands">
                  <svg class="ic-copy" width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                    <rect x="5.5" y="5.5" width="8.5" height="8.5" stroke="currentColor" stroke-width="1.5" />
                    <path d="M10.5 5.5V2H2V10.5H5.5" stroke="currentColor" stroke-width="1.5" />
                  </svg>
                  <svg class="ic-ok" width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                    <path d="M3 8.5L6.5 12L13.5 4.5" stroke="currentColor" stroke-width="1.8" />
                  </svg>
                </button>
              </div>
            </div>
            <dl class="hero-spec" aria-label="git-labnote Shield at a glance">
              <div><dt class="lab">Uploaded</dt><dd>0 bytes</dd></div>
              <div><dt class="lab">Dependencies</dt><dd>0</dd></div>
              <div><dt class="lab">Profile</dt><dd>Shield OPSEC</dd></div>
            </dl>
          </div>
        </div>
      </div>
    </section>

    <div class="ticker" id="ticker" aria-label="git-labnote Shield capabilities">
      <div class="ticker-track">
        <ul class="ticker-set">{ticker_html(SHIELD_TICKER)}</ul>
      </div>
    </div>

    <section class="sec" id="threat" aria-labelledby="threatTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">00 / The threat</p>
          <h2 class="rail-h" id="threatTitle"><span>Prove the method.</span> <span class="ho">Never leak the source.</span></h2>
        </header>

        <div class="pain">
          <p class="manifesto">
            <b>Small investigative desks now use coding agents on leaked registries, election tallies, and shipping logs.</b>
            <span>Raw agent transcripts quietly capture .onion drops, PGP keys, Signal handles, GPS fixes, and local usernames. Hide your code and hostile states call your story fabricated AI output; commit raw logs and sources are exposed.</span>
            <b>git-labnote Shield keeps the verifiable audit trail and strips the forensic footprint.</b>
          </p>

          <figure class="dial">
            <svg viewBox="0 0 440 440" role="img" aria-label="git-labnote Shield covering four defensive layers: OPSEC scrub, pre-commit gate, local purge, and signed audit">
              <circle class="ring" cx="220" cy="220" r="200" />
              <circle class="dots" cx="220" cy="220" r="172" />
              <g class="sweep">
                <line class="hand" x1="220" y1="220" x2="420" y2="220" />
                <circle class="tip" cx="392" cy="220" r="5" />
              </g>
              <g class="sway" style="--d:13s;--a:-7deg;--b:9deg">
                <path class="arc arc-verm" id="arcOpsec" d="M237.4 419.2A200 200 0 0 0 413.2 271.8" />
                <text dy="3.8"><textPath href="#arcOpsec" startOffset="50%" text-anchor="middle">OPSEC SCRUB</textPath></text>
              </g>
              <g class="sway" style="--d:17s;--a:8deg;--b:-10deg">
                <path class="arc arc-ink" id="arcGate" d="M79 182.2A146 146 0 0 1 245.3 76.2" />
                <text class="on-ink" dy="3.8"><textPath href="#arcGate" startOffset="50%" text-anchor="middle">PRE-COMMIT GATE</textPath></text>
              </g>
              <g class="sway" style="--d:11s;--a:-8deg;--b:8deg">
                <path class="arc arc-amber" id="arcPurge" d="M108.4 210.2A112 112 0 0 0 210.2 331.6" />
                <text dy="3.8"><textPath href="#arcPurge" startOffset="50%" text-anchor="middle">LOG PURGE</textPath></text>
              </g>
              <g class="sway" style="--d:15s;--a:7deg;--b:-9deg">
                <path class="arc arc-ink" id="arcSign" d="M258.3 114.8A112 112 0 0 1 317 276" />
                <text class="on-ink" dy="3.8"><textPath href="#arcSign" startOffset="50%" text-anchor="middle">SIGNED AUDIT</textPath></text>
              </g>
              <circle class="hub" cx="220" cy="220" r="52" />
              <text class="hub-t" x="220" y="225" text-anchor="middle">SHIELD</text>
              <path class="reg" d="M50 62l12 12M62 62l-12 12" />
              <path class="reg" d="M58 366l12 12M70 366l-12 12" />
              <path class="reg reg-v" d="M384 40l12 12M396 40l-12 12" />
            </svg>
            <figcaption class="lab dial-cap">Fig. 02 / Four local layers, zero telemetry</figcaption>
          </figure>
        </div>

        {shield_strip_html()}

        <div class="limits">
          <div>
            <p class="lab">What Shield mitigates</p>
            <h3>Deterministic local safety net</h3>
            <ul>
              <li>Strips Tor .onion addresses, PGP fingerprints, Signal/Matrix/Telegram handles, E.164 phone numbers, high-precision GPS coordinates, SSH key blocks, IPv4/IPv6 relays, API keys, emails, home paths, and custom case aliases.</li>
              <li>Aborts git commits if a leaked pattern or raw agent folder (.specstory, .claude, .cursor) enters the repository tree.</li>
              <li>Inventories and purges residual local agent logs tied to the repo so device seizures expose less forensic history.</li>
              <li>Pairs cleanly with MAT2 and Dangerzone in offline investigative workflows with zero third-party Python dependencies.</li>
            </ul>
          </div>
          <div class="lim-no">
            <p class="lab">Honest threat-model limits</p>
            <h3>What pattern scrubbing cannot do</h3>
            <ul>
              <li>Cannot detect novel natural-language paraphrases that indirectly identify a source without using a structured identifier or alias listed in .labnoteignore.</li>
              <li>Cannot protect prompts already sent to third-party cloud LLM APIs; our threat guides explicitly pair Shield with local models (Ollama, llama.cpp) or zero-retention endpoints.</li>
              <li>Never replaces human editorial review, which is why every entry ships unchecked until an editor signs off.</li>
            </ul>
          </div>
        </div>
      </div>
    </section>

    <section class="sec sec-tight" id="defense" aria-labelledby="defTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">01 / Deterministic defense</p>
          <h2 class="rail-h" id="defTitle"><span>Three gates.</span> <span>Zero uploads.</span></h2>
        </header>
        <div class="intro">
          <p>Built strictly on the Python 3.10+ standard library so digital-security trainers and auditors can read every line of code in an afternoon, with no network sockets and no external supply chain.</p>
        </div>
        {shield_pipeline_html()}
      </div>
    </section>

    <section class="well" id="demo" aria-labelledby="demoTitle">
      <div class="plate">
        <header class="rail">
          <p class="lab rail-n">02 / Live provenance artifact</p>
          <h2 class="rail-h" id="demoTitle"><span>Real OPSEC scrub.</span> <span>Live in browser.</span></h2>
        </header>
        <div class="intro">
          <p class="lab">Fig. 03 / Generated by labnote --profile shield</p>
          <p>A synthetic cross-border procurement investigation session seeded with realistic fake identifiers: a Tor .onion mirror, PGP fingerprint, Signal handle, Matrix ID, phone number, GPS coordinates, IPv6 relay, API key, email, local path, and custom source codename. Click Apply local redactor to watch all 11 items scrub locally.</p>
        </div>

        <div class="camp-rail">
          <div class="camp-keys" role="group" aria-label="Profile">{key_btn}</div>
          <dl class="camp-meta" id="campMeta"></dl>
        </div>

        {demo_html(demo, True)}

        <footer class="well-foot mono">
          <span class="proof">0 B uploaded</span>
          <span>Every redaction count and committed file above comes from an actual labnote --profile shield CLI run checked at build time.</span>
        </footer>
      </div>
    </section>

    <section class="sec" id="roadmap" aria-labelledby="roadTitle">
      <div class="plate sec-in">
        <header class="rail">
          <p class="lab rail-n">03 / 9-month roadmap &amp; deliverables</p>
          <h2 class="rail-h" id="roadTitle"><span>Nine months.</span> <span>Four milestones.</span></h2>
        </header>
        <div class="intro">
          <p>Proposed to the Open Technology Fund (Internet Freedom Fund, Technology Development) as a 9-month, deliverable-gated open-source project. Zero scope overlap with core academic archiving: OTF funds exclusively OPSEC redaction, blocking leak gates, local transcript purge, signed manifests, multilingual guides, paid pilots with four at-risk data teams, and an independent digital-security audit.</p>
        </div>
        <div class="road-block">
          <div class="road-head"><h3 class="sub-h">Payment-on-delivery milestones</h3><p class="lab">Targeted May 2027 to January 2028</p></div>
          <ol class="tl tl-4">{"".join(tl_items)}</ol>
        </div>
        <div class="road-block">
          <div class="road-head"><h3 class="sub-h">Open deliverables</h3><p class="lab">100% open source and openly audited</p></div>
          <ol class="deliv-grid">{"".join(deliv_cards)}</ol>
        </div>
        <div class="rd">
          <p class="lab">Estimated budget · $95,000 USD</p>
          <h3 class="rd-h">35% of the budget funds paid frontline pilots and an independent security audit.</h3>
          <dl class="budget-list">{budget_html}</dl>
        </div>
      </div>
    </section>
  </main>

  <footer class="base" id="open">
    <div class="plate base-in">
      <p class="lab">04 / Built on open foundations</p>
      <p class="base-h"><span>Protect the <i class="base-disc" id="baseDisc" aria-hidden="true"></i></span> <span class="fo">source trail.</span></p>
      <div class="base-row">
        <a class="base-site" href="{ORIGIN}/shield/">git-labnote.org/shield</a>
        <a class="btn btn-paper" href="/">Explore core tool</a>
        <a class="btn btn-paper btn-gh" href="{REPO_URL}" target="_blank" rel="noopener"><svg class="gh-mark" width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8"/></svg>View on GitHub</a>
        <p class="lab base-note">Core git-labnote and the Shield profile share one Apache 2.0 codebase with zero runtime dependencies.</p>
      </div>
      <dl class="entity">
        <div class="entity-row"><dt class="lab">Software</dt><dd>Apache 2.0 <span class="entity-note">Shield CLI, pre-commit gate, purge</span></dd></div>
        <div class="entity-row"><dt class="lab">OPSEC test corpus</dt><dd>CC0 <span class="entity-note">Public synthetic benchmark</span></dd></div>
        <div class="entity-row"><dt class="lab">Guides &amp; audit</dt><dd>CC BY 4.0 <span class="entity-note">RU, AR, FA, ES + security audit</span></dd></div>
        <div class="entity-row"><dt class="lab">Applicant</dt><dd>Keith Baumwald <span class="entity-note">First-time individual applicant</span></dd></div>
      </dl>
    </div>
  </footer>

  <script src="/site.js?v={js_ver}"></script>
</body>
</html>
"""


# ---------------------------------------------------------------- OG card


def og_template():
    """The 1200 x 630 social card. build.py screenshots it to og.png."""
    figure = figure_svg(975, 262, 35.5, t=13.2, disc=(1086, 188, 110))
    crosses = "".join(cross(x, y, 4, "#8A8D89", 1) for x, y in ((445, 100), (695, 86), (1115, 452))) + cross(603, 200, 4.5, VERM, 1.3)
    facts = "".join(f"<span>{esc(t)}</span>" for t in ("0 B uploaded", "RO-Crate 1.1", "CITATION.cff", "Apache 2.0"))
    facts = facts.replace("</span><span>", '</span><i class="x"></i><span>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="robots" content="noindex" />
<title>git-labnote social card</title>
{FONTS}
<style>
{TOKENS}
html, body {{ margin: 0; }}
body {{ width: 1200px; height: 630px; overflow: hidden; background: var(--paper); color: var(--ink); font-family: var(--font-ui); -webkit-font-smoothing: antialiased; }}
.card {{ position: relative; width: 1200px; height: 630px; overflow: hidden; }}
.card > svg {{ position: absolute; inset: 0; }}
.top {{ position: absolute; left: 56px; right: 56px; top: 34px; display: flex; justify-content: space-between; align-items: center; }}
.wm {{ display: flex; align-items: center; gap: 13px; font: 900 23px/1 var(--font-ui); font-stretch: 112%; letter-spacing: 0.02em; }}
.fig {{ font: 500 13.5px/1 var(--font-mono); font-stretch: 80%; letter-spacing: 0.09em; text-transform: uppercase; color: var(--ink-2); }}
h1 {{ position: absolute; left: 56px; top: 184px; margin: 0; font: 900 88px/0.9 var(--font-ui); font-stretch: 100%; letter-spacing: -0.028em; text-transform: uppercase; }}
h1 span {{ display: block; white-space: nowrap; }}
h1 .to {{ display: flex; align-items: center; gap: 0.36em; margin: 0.15em 0 0.16em; font-size: 0.46em; font-weight: 300; letter-spacing: 0; line-height: 1; }}
h1 .to i {{ width: 1.6em; height: 2px; background: var(--ink); }}
h1 .out {{ color: var(--paper); letter-spacing: -0.006em; -webkit-text-stroke: 0.034em var(--ink); paint-order: stroke fill; }}
.say {{ position: absolute; left: 56px; top: 408px; margin: 0; padding: 4px 10px 4px 0; background: var(--paper); font: 500 21px/1.3 var(--font-ui); letter-spacing: -0.012em; }}
.foot {{ position: absolute; left: 0; right: 0; bottom: 0; height: 50px; padding: 0 56px; display: flex; align-items: center; justify-content: space-between; background: var(--ink); color: var(--paper); font: 500 13.5px/1 var(--font-mono); font-stretch: 82%; letter-spacing: 0.09em; text-transform: uppercase; }}
.facts {{ display: flex; align-items: center; gap: 22px; }}
.foot .x {{ position: relative; width: 9px; height: 9px; color: var(--verm); }}
.foot .x::before, .foot .x::after {{ content: ""; position: absolute; left: 50%; top: -2px; width: 1.5px; height: 13px; margin-left: -0.75px; background: currentColor; transform: rotate(45deg); }}
.foot .x::after {{ transform: rotate(-45deg); }}
.foot .site {{ color: #B7BAB4; }}
</style>
</head>
<body>
<div class="card">
<svg width="1200" height="630" viewBox="0 0 1200 630" aria-hidden="true">{mesh_svg(1200, 580, t=14, horizon=0.6, rows=20, alpha=0.24)}{crosses}{figure}</svg>
<div class="top"><div class="wm">{mark(30, INK)}<span>GIT-LABNOTE</span></div><div class="fig">Fig. 01 / git-labnote.org</div></div>
<h1><span>AI session</span><span class="to"><i></i>to</span><span class="out">Lab notebook</span></h1>
<p class="say">AI coding sessions to a redacted decision log in your repository.</p>
<div class="foot"><div class="facts">{facts}</div><div class="site">Python stdlib only</div></div>
</div>
</body>
</html>
"""


# ---------------------------------------------------------------- static files

HEADERS = """/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()

/styles.css
  Cache-Control: public, max-age=0, must-revalidate

/site.js
  Cache-Control: public, max-age=0, must-revalidate

/demo.mp4
  Cache-Control: public, max-age=86400

/proposal.pdf
  Cache-Control: public, max-age=0, must-revalidate
  Content-Disposition: inline; filename="git-labnote-catalyst-proposal.pdf"

/og-template.html
  X-Robots-Tag: noindex
"""

ROBOTS = f"""User-agent: *
Allow: /
Disallow: /og-template.html

Sitemap: {ORIGIN}/sitemap.xml
"""


def sitemap():
    urls = "".join(f"  <url><loc>{ORIGIN}{path}</loc></url>\n" for path in ("/", "/shield/", "/proposal.pdf"))
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


def shoot(source, out, width, height):
    """Screenshot a local HTML file with headless Chrome."""
    subprocess.run(
        [
            CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
            f"--window-size={width},{height}", "--virtual-time-budget=9000", f"--screenshot={out}", Path(source).as_uri(),
        ],
        check=True, capture_output=True,
    )


def render_images():
    shoot(DIST / "og-template.html", DIST / "og.png", 1200, 630)
    with tempfile.TemporaryDirectory() as tmp:
        icon = Path(tmp) / "icon.html"
        sized = FAVICON.replace("<svg ", '<svg width="720" height="720" style="display:block" ', 1)
        icon.write_text(f'<!DOCTYPE html><html><body style="margin:0">{sized}</body></html>')
        big = Path(tmp) / "icon.png"
        shoot(icon, big, 720, 720)
        for name, size in (("favicon-32.png", 32), ("apple-touch-icon.png", 180)):
            subprocess.run(["sips", "-z", str(size), str(size), str(big), "--out", str(DIST / name)], check=True, capture_output=True)


def main():
    css = (SITE / "src" / "styles.css").read_text()
    js = (SITE / "src" / "site.js").read_text()
    DIST.mkdir(exist_ok=True)
    files = {
        "index.html": page(),
        "shield/index.html": shield_page(),
        "styles.css": CSS_HEAD + TOKENS + css,
        "site.js": js.replace("__PRISM__", json.dumps(PRISM, separators=(",", ":"))),
        "favicon.svg": FAVICON,
        "og-template.html": og_template(),
        "robots.txt": ROBOTS,
        "sitemap.xml": sitemap(),
        "_headers": HEADERS,
    }
    for name, text in files.items():
        target = DIST / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(guard(text, name))
        print(f"wrote dist/{name} ({len(text.encode()) / 1024:.1f} KB)")
    if Path(CHROME).exists():
        render_images()
        print("rendered dist/og.png, dist/favicon-32.png, dist/apple-touch-icon.png")
    else:
        print("Chrome not found: og.png and the favicon PNGs were not rendered")
    missing = [name for name in ("demo.mp4", "demo-poster.png", "proposal.pdf") if not (DIST / name).exists()]
    if missing:
        print(f"still missing from dist/: {', '.join(missing)} (run build_pdf.py and build_video_frames.py)")


CSS_HEAD = """/* git-labnote.org
   Crisp enamel ground, jet ink, and one vermilion used as a brand accent: flat discs,
   registration marks, index squares and active states. The live provenance artifact sits
   in a dark inspection well, where colour is reserved for run data and verdicts:
   structure cobalt, exposed spans vermilion, live values amber, pass green. */

"""

if __name__ == "__main__":
    main()
