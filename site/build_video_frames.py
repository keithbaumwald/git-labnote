"""Build the nine captioned storyboard slides for the 55-second walkthrough.

    python3 build_video_frames.py

Writes .video_frames/slide_01.html to slide_09.html, each a self-contained
1280x720 page in the same lab-notebook look as the site. Everything shown is
read at build time from the climate example in ../examples: the raw sample
transcript, records.json, PROVENANCE.md, ro-crate-metadata.json and
disclosure.txt. The leak-gate slide runs the real `labnote verify`, once on the
example and once on a throwaway copy with an email address planted in it.

The video has no audio, so each slide carries a large caption bar that still
reads at thumbnail size.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import build as site

OUT = site.SITE / ".video_frames"
PLANTED = "bob@secret.org"
AGENTS = ["Claude Code", "Codex CLI", "Cursor", "GitHub Copilot", "Gemini CLI"]
KIND_LABELS = {"secrets": "secret", "emails": "email", "paths": "home path", "ips": "IP address", "custom": "custom pattern"}

CSS = """
html,body{margin:0}
body{width:1280px;height:720px;overflow:hidden;background:var(--paper);color:var(--ink);font:400 19px/1.5 var(--sans);-webkit-font-smoothing:antialiased}
code{font-family:var(--mono);font-size:.92em}
.slide{position:relative;width:1280px;height:720px;overflow:hidden;display:grid;grid-template-rows:60px minmax(0,1fr) 128px}
.topbar{display:flex;align-items:center;justify-content:space-between;padding:0 56px;border-bottom:1px solid var(--rule)}
.wordmark{display:flex;align-items:center;gap:10px;font:600 17px/1 var(--mono);letter-spacing:-.01em}
.where{display:flex;align-items:baseline;gap:22px;font:400 14px/1 var(--mono);color:var(--slate)}
.where .chapter{letter-spacing:.07em;text-transform:uppercase}
.where b{color:var(--ink);font-weight:600}
.content{position:relative;min-height:0;padding:30px 56px;display:flex;flex-direction:column;justify-content:center}
.caption{position:relative;display:flex;align-items:center;padding:0 56px 14px;background:var(--ink);color:var(--paper)}
.caption p{margin:0;font:600 31px/1.24 var(--sans);letter-spacing:-.006em;text-wrap:balance}
.progress{position:absolute;left:56px;right:56px;bottom:16px;height:3px;display:grid;grid-template-columns:repeat(9,1fr);gap:4px}
.progress i{background:rgba(250,248,243,.26)}
.progress i.on{background:var(--paper)}

.label{font:400 13px/1.3 var(--mono);letter-spacing:.07em;text-transform:uppercase;color:var(--slate)}
.sheet{background:var(--sheet);border:1px solid var(--rule)}
.sheet-head{display:flex;justify-content:space-between;align-items:center;gap:16px;padding:11px 20px;border-bottom:1px solid var(--rule);background:var(--paper);font:400 14px/1.3 var(--mono);color:var(--slate)}
.sheet-head b{color:var(--ink);font-weight:600}
.sq{display:inline-block;width:10px;height:10px;margin-right:9px}
.sq.crimson{background:var(--crimson)}.sq.green{background:var(--green)}
.turn{display:grid;grid-template-columns:118px minmax(0,1fr);border-top:1px solid var(--rule)}
.sheet-head+.turn{border-top:0}
.turn .who{padding:17px 0 0 20px;font:600 12px/1.5 var(--mono);letter-spacing:.06em;text-transform:uppercase}
.turn .say{padding:13px 22px 15px 18px;border-left:1px solid var(--rule);overflow-wrap:anywhere}
.cut{color:var(--slate)}
.cols{display:grid;gap:28px;align-items:stretch}

.margin{position:absolute;top:0;bottom:0;left:112px;width:1px;background:var(--rule)}
.big{margin:0 0 0 88px;font:500 66px/1.12 var(--serif);letter-spacing:-.018em}
.big span{display:block}
.big .dim{color:var(--slate)}
.big em{font-weight:400;text-decoration:underline;text-decoration-color:var(--crimson);text-decoration-thickness:4px;text-underline-offset:9px}

.found{display:flex;flex-direction:column}
.found .n{font:500 104px/.9 var(--serif);color:var(--crimson);letter-spacing:-.03em}
.found .n+div{margin:10px 0 18px;font:600 20px/1.3 var(--sans)}
.found ol{margin:0;padding:0;list-style:none;border-top:1px solid var(--ink)}
.found li{display:grid;grid-template-columns:108px minmax(0,1fr);gap:12px;padding:9px 0;border-bottom:1px solid var(--rule);font:400 15px/1.4 var(--mono)}
.found li span:first-child{color:var(--slate)}
.found li span:last-child{color:var(--crimson);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

.term{background:var(--ink);color:var(--paper);border:1px solid var(--ink)}
.term-head{padding:12px 24px;border-bottom:1px solid rgba(250,248,243,.24);font:400 14px/1.3 var(--mono);color:rgba(250,248,243,.78)}
.term pre{margin:0;padding:20px 24px 24px;font:400 19px/1.62 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere}
.term .p{color:rgba(250,248,243,.62)}
.term .cmd{font-weight:600}
.term .o{color:rgba(250,248,243,.86)}
.tag{padding:1px 8px;font-weight:700;color:#fff}
.tag.ok{background:var(--green)}.tag.fail{background:var(--crimson)}
.facts{display:grid;grid-template-columns:repeat(3,1fr);margin-top:22px;border-top:1px solid var(--ink);border-bottom:1px solid var(--rule)}
.facts div{padding:14px 0 15px 22px;border-left:1px solid var(--rule)}
.facts div:first-child{border-left:0;padding-left:0}
.facts b{display:block;font:500 40px/1 var(--serif)}
.facts span{font:400 15px/1.4 var(--mono);color:var(--slate)}

.arrow{align-self:center;width:44px}
.audit{display:grid;grid-template-columns:repeat(5,1fr);margin-top:20px;background:var(--sheet);border:1px solid var(--rule)}
.audit div{padding:11px 0 12px 20px;border-left:1px solid var(--rule)}
.audit div:first-child{border-left:0}
.audit b{display:block;font:500 34px/1.05 var(--serif)}
.audit span{font:400 14px/1.2 var(--mono);color:var(--slate)}

.prov{padding:22px 28px 24px}
.prov h2{margin:0;font:500 27px/1.25 var(--serif)}
.prov .sha{font:600 .72em var(--mono);color:var(--cobalt);text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:5px;margin-right:12px}
.prov .meta{margin:7px 0 0;font:400 14.5px/1.4 var(--mono);color:var(--slate)}
.prov .cols{grid-template-columns:1fr 1fr;gap:34px;margin-top:16px;padding-top:15px;border-top:1px solid var(--rule);font-size:16.5px;line-height:1.46}
.prov .label{margin:0 0 5px}
.prov .label:not(:first-child){margin-top:14px}
.prov p{margin:0}
.prov ul{margin:0;padding:0;list-style:none}
.prov li{position:relative;padding-left:17px}
.prov li+li{margin-top:6px}
.prov li::before{content:"";position:absolute;left:0;top:.56em;width:6px;height:6px;background:var(--ink)}
.prov .more{margin-top:6px;padding-left:17px;color:var(--slate)}
.tick{display:flex;align-items:center;gap:13px;margin-top:14px;padding:12px 14px;border:1px solid var(--ink);background:var(--paper);font:600 17.5px/1.3 var(--sans)}
.box{width:22px;height:22px;flex:none;border:2px solid var(--ink);background:#fff}

.json{padding:18px 24px 20px;font:400 15.5px/1.58 var(--mono)}
.jl{padding-left:calc(var(--i)*2ch);overflow-wrap:anywhere}
.graph{display:flex;flex-direction:column;justify-content:center}
.node{padding:13px 18px 14px;background:var(--sheet);border:1px solid var(--rule)}
.node.main{border-color:var(--ink)}
.node b{display:block;font:600 19px/1.3 var(--mono);color:var(--cobalt)}
.node span{display:block;margin-top:3px;font-size:16px;line-height:1.4;overflow-wrap:anywhere}
.link{display:flex;align-items:center;gap:12px;height:38px;margin-left:30px;padding-left:16px;border-left:2px solid var(--ink);font:400 14px/1 var(--mono);color:var(--slate)}
.zenodo{margin-top:18px;padding-top:13px;border-top:1px solid var(--ink);font:600 17px/1.4 var(--sans)}
.zenodo span{display:block;font:400 14px/1.5 var(--mono);color:var(--slate)}

.disc{padding:24px 30px 28px;font:400 23px/1.5 var(--serif)}
.side{display:flex;flex-direction:column;gap:18px;min-width:0}
.cff{padding:16px 22px;font:400 14.5px/1.62 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere}
.checks{padding:14px 22px 16px;font:400 14.5px/1.85 var(--mono)}
.checks div{white-space:pre;overflow:hidden;text-overflow:ellipsis}

.end{margin-left:88px}
.end .wm{display:flex;align-items:center;gap:22px;font:600 68px/1 var(--mono);letter-spacing:-.03em}
.end .wm svg{width:64px;height:64px}
.end .line{margin:20px 0 0;font:400 italic 42px/1.2 var(--serif)}
.end dl{display:grid;grid-template-columns:150px 1fr;gap:0;margin:34px 0 0;max-width:980px;border-top:1px solid var(--ink)}
.end dt{padding:13px 0;border-bottom:1px solid var(--rule);font:400 14px/1.7 var(--mono);letter-spacing:.07em;text-transform:uppercase;color:var(--slate)}
.end dd{margin:0;padding:12px 0;border-bottom:1px solid var(--rule);font:500 20px/1.4 var(--sans)}
"""

ARROW = '<svg class="arrow" viewBox="0 0 44 20" aria-hidden="true"><path d="M0 10h40M31 2l9 8-9 8" fill="none" stroke="#16181D" stroke-width="2.2"/></svg>'


def run_verify(repo):
    """Run the real leak gate. Returns (printed line, exit code)."""
    done = subprocess.run(
        [sys.executable, "-m", "labnote.cli", "verify", "--repo", str(repo)],
        cwd=site.REPO, capture_output=True, text=True,
    )
    return (done.stdout + done.stderr).strip(), done.returncode


def gate(d):
    """`labnote verify` on the real example, then on a copy with an email planted in it."""
    source = site.EXAMPLES / d["out"]
    clean, clean_code = run_verify(source)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / d["repo_name"]
        shutil.copytree(source, copy)
        with (copy / "PROVENANCE.md").open("a") as fh:
            fh.write(f"\nContact {PLANTED}\n")
        dirty, dirty_code = run_verify(copy)
    if clean_code != 0 or not clean.startswith("OK") or dirty_code != 1 or PLANTED not in dirty:
        sys.exit(f"labnote verify did not behave as the slide says: {clean!r} / {dirty!r}")
    return clean, dirty, dirty_code


def turns_html(d, redacted, only_leaky=True):
    out = []
    shown_any = False
    for turn, segments in d["turns"]:
        if only_leaky and not any(s[0] for s in segments):
            continue
        shown = segments if not shown_any else site.tail_from_leak(segments)
        cut = '<span class="cut">[...]</span> ' if shown is not segments else ""
        who = "User" if turn.role == "user" else d["agent"]
        out.append(f'<div class="turn"><div class="who">{who}</div><div class="say">{cut}{site.segments_html(shown, redacted)}</div></div>')
        shown_any = True
    return "".join(out)


def tagged(line):
    for word, cls in (("OK", "ok"), ("FAIL", "fail")):
        if line.startswith(word):
            return f'<span class="tag {cls}">{word}</span>{site.esc(line[len(word):])}'
    return site.esc(line)


def terminal(title, lines):
    """lines: ('$', command) or ('', output)."""
    rows = []
    for prompt, text in lines:
        if prompt:
            rows.append(f'<span class="p">$ </span><span class="cmd">{site.esc(text)}</span>')
        else:
            rows.append(f'<span class="o">{tagged(text)}</span>')
    return f'<div class="term"><div class="term-head">{site.esc(title)}</div><pre>{chr(10).join(rows)}</pre></div>'


def action_json(action):
    """The CreateAction entity, with one-key references kept on one line."""
    keys = ["@id", "@type", "name", "startTime", "endTime", "actionStatus", "instrument", "result"]
    lines = [(0, '<span class="jp">{</span>')]

    def scalar(value):
        return f'<span class="js">{site.esc(json.dumps(value))}</span>'

    def ref(value):
        return f'<span class="jp">{{</span><span class="jk kw">"@id"</span><span class="jp">: </span>{scalar(value["@id"])}<span class="jp">}}</span>'

    present = [k for k in keys if k in action]
    for n, key in enumerate(present):
        comma = '<span class="jp">,</span>' if n < len(present) - 1 else ""
        head = f'<span class="jk{" kw" if key.startswith("@") else ""}">"{key}"</span><span class="jp">: </span>'
        value = action[key]
        if isinstance(value, list):
            lines.append((1, f'{head}<span class="jp">[</span>'))
            for m, item in enumerate(value):
                lines.append((2, ref(item) + ('<span class="jp">,</span>' if m < len(value) - 1 else "")))
            lines.append((1, f'<span class="jp">]</span>{comma}'))
        else:
            lines.append((1, head + (ref(value) if isinstance(value, dict) else scalar(value)) + comma))
    lines.append((0, '<span class="jp">}</span>'))
    return "".join(f'<div class="jl" style="--i:{depth}">{line}</div>' for depth, line in lines)


def slides():
    d = site.load_demo(site.DEMOS[0])
    r, counts, total = d["record"], d["counts"], d["total"]
    audit = ", ".join(f"{k}={r['redaction_counts'][k]}" for k in site.KINDS)
    repo = site.redact_text(d["session_obj"].cwd or d["repo_name"])[0]
    graph = d["crate"]["@graph"]
    action = next(e for e in graph if e.get("@type") == "CreateAction")
    app = next(e for e in graph if e.get("@type") == "SoftwareApplication")
    sources = [e for e in graph if "SoftwareSourceCode" in e.get("@type", [])]
    para, checks, cff = site.split_disclosure(d["disclosure"])
    checklist = ""
    if checks:
        rows = "".join(f"<div>{site.esc(line)}</div>" for line in checks[1])
        checklist = f'<div class="sheet"><div class="sheet-head"><b>Reviewer checklist</b><span>{len(checks[1])} lines</span></div><div class="checks">{rows}</div></div>'
    clean, dirty, dirty_code = gate(d)
    leaks = [s for _, segments in d["turns"] for s in segments if s[0]]

    found = "".join(f"<li><span>{KIND_LABELS[kind]}</span><span>{site.esc(raw)}</span></li>" for kind, raw, _ in leaks)
    cells = "".join(f"<div><b>{counts[k]}</b><span>{k}</span></div>" for k in site.KINDS)
    def more(values, shown):
        left = len(values) - shown
        return f'<p class="more">and {left} more in PROVENANCE.md</p>' if left > 0 else ""

    def items(values):
        return "<ul>" + "".join(f"<li>{site.bars(v)}</li>" for v in values) + "</ul>"

    return [
        (
            f"""<div class="margin"></div><h1 class="big"><span>AI writes the analysis code.</span><span class="dim">The terminal closes.</span><span>The scientific reasoning <em>vanishes.</em></span></h1>""",
            "AI agents write research code in minutes. The reasoning behind it is never written down.",
        ),
        (
            f"""<div class="cols" style="grid-template-columns:minmax(0,1fr) 330px;align-items:center">
<div class="sheet"><div class="sheet-head"><span><span class="sq crimson"></span><b>{site.esc(d["session"])}</b></span><span>raw local session</span></div>{turns_html(d, False)}</div>
<div class="found"><div class="n">{total}</div><div>sensitive items in one prompt and one reply</div><ol>{found}</ol></div>
</div>""",
            f"One real session transcript holds {total} things a lab could never publish.",
        ),
        (
            terminal(
                repo,
                [
                    ("$", site.QUICKSTART[0]),
                    ("", f"Initialized git-labnote in {repo}. Installed post-commit hook at .git/hooks/post-commit."),
                    ("$", site.QUICKSTART[1]),
                    ("", f"Captured entry {r['id']} ({r['commit_sha']}): {len(r['key_decisions'])} decisions, {len(r['alternatives_rejected'])} rejected, {total} redacted."),
                    ("", "Wrote PROVENANCE.md and ro-crate-metadata.json"),
                ],
            )
            + '<div class="facts"><div><b>0</b><span>runtime dependencies</span></div><div><b>100%</b><span>offline, no API calls</span></div><div><b>1</b><span>opt-in post-commit hook</span></div></div>',
            "Two commands. Zero dependencies, 100% offline. The raw transcript stays on your machine.",
        ),
        (
            f"""<div class="cols" style="grid-template-columns:minmax(0,1fr) 44px minmax(0,1fr);gap:16px;font-size:17px">
<div class="sheet"><div class="sheet-head"><span><span class="sq crimson"></span><b>Raw transcript</b></span><span>local only</span></div>{turns_html(d, False)}</div>
{ARROW}
<div class="sheet"><div class="sheet-head"><span><span class="sq green"></span><b>After the local redactor</b></span><span>safe to commit</span></div>{turns_html(d, True)}</div>
</div>
<div class="audit">{cells}</div>""",
            f"A deterministic local redactor blacks out all {total} before anything is written to disk.",
        ),
        (
            f"""<div class="sheet prov">
<h2><span class="sha">{site.esc(r["commit_sha"])}</span>{site.esc(r["commit_subject"])}</h2>
<p class="meta">PROVENANCE.md · {site.esc(", ".join(r["agents"]))} · {site.esc(", ".join(r["models"]))} · {len(r["files_changed"])} files changed</p>
<div class="cols">
<div><div class="label">Intent</div><p>{site.bars(r["intent_summary"])}</p><div class="label">Key decisions</div>{items(r["key_decisions"][-1:])}{more(r["key_decisions"], 1)}</div>
<div><div class="label">Alternatives rejected</div>{items(r["alternatives_rejected"][:2])}{more(r["alternatives_rejected"], 2)}
<div class="tick"><span class="box"></span>Human verified scientific logic and outputs</div></div>
</div></div>""",
            "Each AI-assisted commit gets a notebook entry, with a sign-off box only a person can tick.",
        ),
        (
            f"""<div class="cols" style="grid-template-columns:minmax(0,1.32fr) minmax(0,1fr)">
<div class="sheet"><div class="sheet-head"><b>ro-crate-metadata.json</b><span>RO-Crate 1.1 JSON-LD</span></div><div class="json">{action_json(action)}</div></div>
<div class="graph">
<div class="node main"><b>CreateAction</b><span>{site.esc(action["name"])}</span></div>
<div class="link">instrument</div>
<div class="node"><b>SoftwareApplication</b><span>{site.esc(app["name"])}</span></div>
<div class="link">result</div>
<div class="node"><b>SoftwareSourceCode</b><span>{site.esc(", ".join(Path(s["name"]).name for s in sources))}</span></div>
<div class="zenodo">Ready for a Zenodo deposit<span>{len(graph)} linked entities, W3C PROV and Schema.org terms</span></div>
</div>
</div>""",
            "The same record exports as RO-Crate 1.1 JSON-LD, ready to archive on Zenodo.",
        ),
        (
            terminal(
                "CI leak gate",
                [
                    ("$", site.QUICKSTART[2]),
                    ("", clean),
                    ("$", f'echo "Contact {PLANTED}" >> PROVENANCE.md'),
                    ("$", site.QUICKSTART[2]),
                    ("", dirty),
                    ("$", "echo $?"),
                    ("", str(dirty_code)),
                ],
            ),
            "A CI leak gate fails the build if a secret or an email ever slips into the record.",
        ),
        (
            f"""<div class="cols" style="grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);align-items:start">
<div class="sheet"><div class="sheet-head"><b>$ labnote disclosure</b><span>methods paragraph</span></div><div class="disc">{site.esc(para)}</div></div>
<div class="side"><div class="sheet"><div class="sheet-head"><b>CITATION.cff</b><span>snippet</span></div><div class="cff">{site.esc(cff)}</div></div>{checklist}</div>
</div>""",
            "One command prints the AI disclosure paragraph a journal asks for.",
        ),
        (
            f"""<div class="margin"></div><div class="end">
<div class="wm">{site.MARK}git-labnote</div>
<p class="line">Keep the lab notebook.</p>
<dl><dt>Open</dt><dd>Apache 2.0 · CC BY 4.0 · CC0</dd><dt>Today (v0.1)</dt><dd>Claude Code · Codex CLI · Cursor / JSON / Markdown</dd><dt>Next (v0.2)</dt><dd>GitHub Copilot · Gemini CLI</dd></dl>
</div>""",
            "git-labnote: open source, local-first provenance for AI-assisted research code.",
        ),
    ]


def page(n, total, chapter, body, caption):
    progress = "".join(f'<i class="{"on" if i < n else ""}"></i>' for i in range(total))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1280">
<title>git-labnote walkthrough {n:02d} / {total:02d}</title>
{site.FONTS}
<style>{site.TOKENS}{CSS}</style></head>
<body><main class="slide">
<header class="topbar"><div class="wordmark">{site.MARK}git-labnote</div><div class="where"><span class="chapter">{site.esc(chapter)}</span><span><b>{n:02d}</b> / {total:02d}</span></div></header>
<div class="content">{body}</div>
<footer class="caption"><div class="progress">{progress}</div><p>{site.esc(caption)}</p></footer>
</main></body></html>
"""


def main():
    built = slides()
    if len(built) != len(site.CHAPTERS):
        sys.exit(f"{len(built)} slides but {len(site.CHAPTERS)} chapter names in build.py")
    OUT.mkdir(exist_ok=True)
    for n, ((body, caption), chapter) in enumerate(zip(built, site.CHAPTERS), 1):
        text = page(n, len(built), chapter, body, caption)
        if chr(0x2014) in text:
            sys.exit(f"slide {n} contains an em dash")
        (OUT / f"slide_{n:02d}.html").write_text(text)
    print(f"wrote {len(built)} slides to {OUT}")


if __name__ == "__main__":
    main()
