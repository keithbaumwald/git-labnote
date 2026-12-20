"""Build the nine captioned slides for the interactive walkthrough, and the video itself.

    python3 build_video_frames.py            slides, frames, dist/demo.mp4, dist/demo-poster.png
    python3 build_video_frames.py --slides   slides only

Writes .video_frames/slide_01.html to slide_09.html, each a self-contained
1280x720 page in the same enamel, jet and vermilion look as the site, with the
enamel ground and the dark inspection well taking turns. Everything shown is
read at build time from the climate example in ../examples: the raw sample
transcript, records.json, PROVENANCE.md, ro-crate-metadata.json and
disclosure.txt. The leak-gate slide runs the real `labnote verify`, once on the
example and once on a throwaway copy with an email address planted in it.

The video has no audio, so each slide carries a large caption bar that still
reads at thumbnail size. The build stops if any slide's content runs past its
1280x720 frame.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import build as site

OUT = site.SITE / ".video_frames"
PLANTED = "bob@secret.org"
KIND_LABELS = {"secrets": "secret", "emails": "email", "paths": "home path", "ips": "IP address", "custom": "custom pattern"}
DARK = {2, 4, 6, 8}  # slides set in the inspection well
SECONDS = [4.5, 7.5, 9.0, 9.0, 6.5, 7.5, 10.5, 9.0, 5.0]  # 68.5 seconds in all
FADE = 0.4

CSS = """
*,*::before,*::after{box-sizing:border-box}
html,body{margin:0}
body{width:1280px;height:720px;overflow:hidden;background:var(--paper);color:var(--ink);font:400 19px/1.5 var(--font-ui);-webkit-font-smoothing:antialiased}
p,h1,h2,dl,dd,ol,ul,pre{margin:0}
ol,ul{padding:0;list-style:none}
code,.mono{font-family:var(--font-mono);font-stretch:82%;letter-spacing:-.01em}
code{font-size:.86em}
.slide{position:relative;width:1280px;height:720px;overflow:hidden;display:grid;grid-template-rows:58px minmax(0,1fr) 132px;background:var(--paper)}
.slide.dark{background:var(--well);color:var(--well-ink)}
.topbar{position:relative;z-index:2;display:flex;align-items:center;justify-content:space-between;padding:0 56px;border-bottom:1px solid var(--rule)}
.dark .topbar{border-bottom-color:var(--well-rule)}
.wordmark{display:flex;align-items:center;gap:11px;font:900 19px/1 var(--font-ui);font-stretch:112%;letter-spacing:.02em}
.where{display:flex;align-items:baseline;gap:22px;font:500 13px/1 var(--font-mono);font-stretch:80%;letter-spacing:.09em;text-transform:uppercase;color:var(--ink-2)}
.dark .where{color:var(--well-muted)}
.where b{font-weight:600;color:var(--ink)}
.dark .where b{color:var(--well-ink)}
.content{position:relative;min-height:0;padding:26px 56px;display:flex;flex-direction:column;justify-content:center}
.content>svg.art{position:absolute;inset:0;width:100%;height:100%}
.caption{position:relative;z-index:2;display:flex;align-items:center;gap:22px;padding:8px 56px 0;background:var(--ink);color:var(--paper)}
.caption::before{content:"";flex:none;width:14px;height:14px;background:var(--verm)}
.caption p{font:700 30px/1.2 var(--font-ui);letter-spacing:-.012em;text-wrap:balance}
.progress{position:absolute;left:0;right:0;top:0;height:6px;display:grid;grid-template-columns:repeat(9,1fr);gap:3px;background:var(--ink)}
.progress i{background:#3A3E42}
.progress i.done{background:var(--paper)}
.progress i.on{background:var(--verm)}

.lab{font:500 12.5px/1.4 var(--font-mono);font-stretch:80%;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-2)}
.dark .lab{color:var(--well-muted)}
.legend{font:600 12px/1.25 var(--font-ui);font-stretch:88%;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
.dark .legend{color:var(--well-muted)}
.cols{display:grid;gap:28px;align-items:stretch}
.panel{background:var(--well-2);color:var(--well-ink)}
.panel-head{display:flex;justify-content:space-between;align-items:center;gap:16px;padding:11px 18px;border-bottom:1px solid var(--well-rule);font:500 12.5px/1.3 var(--font-mono);font-stretch:80%;letter-spacing:.08em;text-transform:uppercase;color:var(--well-muted)}
.panel-head b{font-weight:600;color:var(--well-ink)}
.sq{display:inline-block;width:10px;height:10px;margin-right:10px}
.sq.exposed{background:var(--post-lit)}.sq.clear{background:var(--pass-lit)}
.turn{display:grid;grid-template-columns:124px minmax(0,1fr);border-top:1px solid var(--well-rule)}
.panel-head+.turn{border-top:0}
.turn .who{padding:17px 0 0 18px;font:600 11.5px/1.5 var(--font-mono);font-stretch:80%;letter-spacing:.07em;text-transform:uppercase;color:var(--well-muted)}
.turn .say{padding:13px 20px 15px 16px;border-left:1px solid var(--well-rule);overflow-wrap:anywhere}
.cut{color:var(--well-muted)}
.leak{padding:1px 4px;background:rgba(255,145,126,.13);color:var(--post-lit);font-family:var(--font-mono);font-stretch:82%;font-size:.84em;font-weight:500;box-shadow:inset 0 -2px 0 var(--post-lit);-webkit-box-decoration-break:clone;box-decoration-break:clone}
.leak.is-red{padding:2px 7px;background:var(--well-ink);color:var(--well);font-weight:600;white-space:nowrap;box-shadow:none}
.rx{padding:1px 6px;background:#1D1B17;color:#FEFDFA;font-family:var(--font-mono);font-stretch:82%;font-size:.78em;font-weight:600;white-space:nowrap}
.dark .panel .rx{background:var(--well-ink);color:var(--well)}

/* 1 and 9: monumental type on the enamel */
.big{position:relative;font:900 70px/.92 var(--font-ui);letter-spacing:-.028em;text-transform:uppercase}
.big span{display:block;width:max-content;white-space:nowrap}
.big .dim{margin:.16em 0;font-size:.5em;font-weight:300;letter-spacing:0;display:flex;align-items:center;gap:.4em;padding-right:.4em;background:var(--paper)}
.big .dim i{width:2em;height:2px;background:var(--ink)}
.big .out{color:var(--paper);letter-spacing:-.006em;-webkit-text-stroke:.034em var(--ink);paint-order:stroke fill}

/* 2: what one session holds */
.found .n{font:900 150px/.8 var(--font-ui);letter-spacing:-.04em;color:var(--post-lit)}
.found .n+div{margin:16px 0 16px;font:700 20px/1.25 var(--font-ui);letter-spacing:-.01em}
.found ol{border-top:2px solid var(--well-ink)}
.found li{display:grid;grid-template-columns:108px minmax(0,1fr);gap:12px;padding:9px 10px;border-bottom:1px solid var(--well-rule);font:500 13.5px/1.4 var(--font-mono);font-stretch:82%}
.found li span:first-child{color:var(--well-muted);text-transform:uppercase;letter-spacing:.06em;font-size:11.5px;line-height:1.7}
.found li span:last-child{color:var(--post-lit);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

/* 3 and 7: the terminal, a jet block on the enamel */
.term{position:relative;background:var(--ink);color:var(--paper)}
.term-head{display:flex;justify-content:space-between;padding:12px 24px;border-bottom:1px solid rgba(243,244,241,.22);font:500 12.5px/1.3 var(--font-mono);font-stretch:80%;letter-spacing:.08em;text-transform:uppercase;color:#B7BAB4}
.term pre{padding:20px 24px 24px;font:400 18.5px/1.66 var(--font-mono);font-stretch:82%;white-space:pre-wrap;overflow-wrap:anywhere}
.term .p{color:#B7BAB4}
.term .cmd{font-weight:600}
.term .o{color:#D9DBD6}
.tag{margin-right:4px;padding:2px 9px;font-weight:700;color:#FDFCF8}
.tag.ok{background:var(--pass)}.tag.fail{background:var(--post)}
.facts{position:relative;display:grid;grid-template-columns:repeat(3,1fr);gap:0 28px;margin-top:26px}
.facts div{padding-top:12px;border-top:2px solid var(--ink)}
.facts b{display:block;margin-top:6px;font:900 44px/1 var(--font-ui);letter-spacing:-.03em}

/* 4 and 8: shared action bar */
.act-bar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:14px;padding:7px 10px 7px 18px;background:var(--well-2);border:1px solid var(--well-rule)}
.act-cmd{font:500 12.5px/1.3 var(--font-mono);font-stretch:80%;letter-spacing:.06em;color:var(--well-muted)}
.act-cmd b{font-weight:600;color:var(--well-ink)}
.act-btn{display:inline-flex;align-items:center;justify-content:center;gap:9px;width:256px;flex:none;height:34px;padding:0 14px;border:0;background:var(--verm);color:#FEFDFA;font:700 12px/1 var(--font-mono);font-stretch:84%;letter-spacing:.08em;text-transform:uppercase;cursor:pointer;transition:background-color .22s ease,transform .14s ease,box-shadow .22s ease}
.act-btn .ic-ok{display:none}
.act-btn.is-done{background:var(--pass)}
.act-btn.is-done .ic-run{display:none}
.act-btn.is-done .ic-ok{display:block}
.act-ic{display:inline-flex;align-items:center;justify-content:center;width:12px;height:12px;flex:none}

/* 4: before and after the redactor */
.arrow{align-self:center;width:44px;color:#ECE8DE}
.tally{display:grid;grid-template-columns:repeat(5,1fr);margin-top:20px;border-top:1px solid var(--well-rule);border-bottom:1px solid var(--well-rule)}
.tally div{padding:11px 0 12px 20px;border-left:1px solid var(--well-rule)}
.tally div:first-child{border-left:0;padding-left:0}
.tally b{display:block;font:900 38px/1 var(--font-ui);letter-spacing:-.03em;color:var(--pass-lit)}
.tally .legend{display:block;margin-top:5px}

/* 5 and 8: a sheet of paper */
.sheet{background:#FEFDFA;color:#1D1B17;font-family:var(--font-report)}
.slide:not(.dark) .sheet{border-top:3px solid var(--ink)}
.sheet .legend{color:#6C675E}
.prov{padding:22px 28px 24px}
.prov-hdr{display:flex;justify-content:space-between;gap:16px;padding-bottom:9px;border-bottom:1px solid #1D1B17;font:500 12.5px/1.3 var(--font-mono);font-stretch:80%;color:#6C675E}
.prov-hdr b{color:#1D1B17;font-weight:600}
.prov h2{margin-top:15px;font:700 27px/1.25 var(--font-report)}
.prov .sha{margin-right:12px;padding:3px 8px;background:#1D1B17;color:#FEFDFA;font:600 .6em var(--font-mono);font-stretch:82%;vertical-align:.2em}
.prov .cols{grid-template-columns:1fr 1fr;gap:34px;margin-top:14px;padding-top:14px;border-top:1px solid #CFCABF;font-size:16.5px;line-height:1.46}
.prov .legend{margin:0 0 5px}
.prov .legend:not(:first-child){margin-top:14px}
.prov li{position:relative;padding-left:17px}
.prov li+li{margin-top:6px}
.prov li::before{content:"";position:absolute;left:0;top:.56em;width:6px;height:6px;background:#1D1B17}
.prov .more{margin-top:6px;padding-left:17px;color:#6C675E}
.tick{display:flex;align-items:center;gap:14px;margin-top:14px;padding:13px 16px;background:#1D1B17;color:#FEFDFA;font:700 17px/1.3 var(--font-ui)}
.box{width:24px;height:24px;flex:none;border:2px solid #FEFDFA}
.disc{padding:20px 26px 22px;font:400 20.5px/1.48 var(--font-report)}
.side{display:flex;flex-direction:column;gap:14px;min-width:0}
.cff{padding:13px 16px;font:400 13px/1.55 var(--font-mono);font-stretch:82%;white-space:pre-wrap;overflow-wrap:anywhere}
.checks{padding:12px 16px 14px;display:grid;gap:7px;font:400 13px/1.4 var(--font-mono);font-stretch:82%}
.checks li{display:grid;grid-template-columns:24px minmax(0,1fr);align-items:center}
.checks li span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.checks i{width:12px;height:12px;border:1.5px solid var(--well-muted)}
.checks .is-on i{border-color:var(--pass-lit);background:var(--pass-lit)}

/* 6: the RO-Crate record */
.json{padding:14px 0 16px;font:400 15px/1.58 var(--font-mono);font-stretch:82%}
.jl{padding:1px 20px 1px calc(20px + var(--i)*2ch);overflow-wrap:anywhere;transition:background-color .24s ease,box-shadow .24s ease}
.jk{color:var(--pre-lit)}.jk.kw{color:var(--well-ink);font-weight:600}.js{color:var(--well-ink)}.jp{color:var(--well-muted)}
.graph{display:flex;flex-direction:column;justify-content:center}
.node{padding:11px 16px 12px;background:var(--well-2);box-shadow:inset 3px 0 0 var(--well-muted);transition:background-color .26s ease,box-shadow .26s ease,opacity .32s ease,transform .32s cubic-bezier(.22,1,.36,1)}
.node.main{box-shadow:inset 3px 0 0 var(--std-lit)}
.node-role{margin-bottom:3px;font:500 11px/1.3 var(--font-mono);font-stretch:80%;letter-spacing:.08em;text-transform:uppercase;color:var(--well-muted)}
.node.main .node-role{color:var(--std-lit)}
.node b{display:block;font:600 17.5px/1.3 var(--font-mono);font-stretch:82%;color:var(--pre-lit)}
.node span{display:block;margin-top:2px;font-size:15.5px;line-height:1.38;overflow-wrap:anywhere}
.branches{position:relative;margin-left:20px;padding:14px 0 0 24px;display:flex;flex-direction:column;gap:14px}
.branch{position:relative;transition:opacity .32s ease,transform .32s cubic-bezier(.22,1,.36,1)}
.branch::before{content:"";position:absolute;left:-24px;top:-14px;bottom:-14px;width:2px;background:var(--well-rule);transition:background-color .24s ease}
.branch:last-child::before{bottom:50%}
.branch::after{content:"";position:absolute;left:-24px;top:50%;width:24px;height:2px;margin-top:-1px;background:var(--well-rule);transition:background-color .24s ease}
.zenodo{margin-top:16px;padding-top:12px;border-top:2px solid var(--well-ink);font:700 17.5px/1.35 var(--font-ui);transition:opacity .32s ease,transform .32s cubic-bezier(.22,1,.36,1)}
.zenodo span{display:block;margin-top:2px;font:400 13px/1.5 var(--font-mono);font-stretch:82%;color:var(--well-muted)}

/* 9: the close */
.end{position:relative}
.end .big{font-size:84px}
.end dl{display:grid;grid-template-columns:170px minmax(0,1fr);margin-top:34px;max-width:760px;border-top:2px solid var(--ink);background:var(--paper)}
.end dt{padding:14px 0 12px;border-bottom:1px solid var(--rule);font:500 12.5px/1.7 var(--font-mono);font-stretch:80%;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-2)}
.end dd{padding:11px 0 12px;border-bottom:1px solid var(--rule);font:800 21px/1.4 var(--font-ui);letter-spacing:-.012em}
"""

ARROW = '<svg class="arrow" viewBox="0 0 44 20" aria-hidden="true"><path d="M0 10h40M31 2l9 8-9 8" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>'
ACT_ICONS = (
    '<span class="act-ic" aria-hidden="true">'
    '<svg class="ic-run" width="11" height="11" viewBox="0 0 12 12" fill="currentColor"><path d="M2.5 1.5L10.5 6L2.5 10.5Z"/></svg>'
    '<svg class="ic-ok" width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="square"><path d="M2 6.5L4.8 9.2L10 3"/></svg>'
    '</span>'
)


def action_bar(cmd, note, idle, run, done):
    return (
        f'<div class="act-bar">'
        f'<span class="act-cmd"><b>{site.esc(cmd)}</b> · {site.esc(note)}</span>'
        f'<button type="button" class="act-btn is-done" data-idle="{site.esc(idle)}" data-run="{site.esc(run)}" data-done="{site.esc(done)}">'
        f'{ACT_ICONS}<span class="act-lbl">{site.esc(done)}</span>'
        f'</button></div>'
    )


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


def terminal(title, note, lines):
    """lines: ('$', command) or ('', output)."""
    rows = []
    for prompt, text in lines:
        if prompt:
            rows.append(f'<span class="tline" data-kind="cmd"><span class="p">$ </span><span class="cmd">{site.esc(text)}</span></span>')
        else:
            rows.append(f'<span class="tline" data-kind="out"><span class="o">{tagged(text)}</span></span>')
    return f'<div class="term"><div class="term-head"><span>{site.esc(title)}</span><span>{site.esc(note)}</span></div><pre>{chr(10).join(rows)}</pre></div>'


def action_json(action):
    """The CreateAction entity, with one-key references kept on one line."""
    keys = ["@id", "@type", "name", "startTime", "endTime", "actionStatus", "instrument", "result"]
    lines = [(0, '<span class="jp">{</span>', "")]

    def scalar(value):
        return f'<span class="js">{site.esc(json.dumps(value))}</span>'

    def ref(value):
        return f'<span class="jp">{{</span><span class="jk kw">"@id"</span><span class="jp">: </span>{scalar(value["@id"])}<span class="jp">}}</span>'

    present = [k for k in keys if k in action]
    for n, key in enumerate(present):
        comma = '<span class="jp">,</span>' if n < len(present) - 1 else ""
        head = f'<span class="jk{" kw" if key.startswith("@") else ""}">"{key}"</span><span class="jp">: </span>'
        value = action[key]
        part = "root" if key in ("@id", "@type", "name") else key if key in ("instrument", "result") else ""
        if isinstance(value, list):
            lines.append((1, f'{head}<span class="jp">[</span>', part))
            for m, item in enumerate(value):
                lines.append((2, ref(item) + ('<span class="jp">,</span>' if m < len(value) - 1 else ""), part))
            lines.append((1, f'<span class="jp">]</span>{comma}', part))
        else:
            lines.append((1, head + (ref(value) if isinstance(value, dict) else scalar(value)) + comma, part))
    lines.append((0, '<span class="jp">}</span>', ""))
    return "".join(
        f'<div class="jl"{f" data-part={chr(34)}{part}{chr(34)}" if part else ""} style="--i:{depth}">{line}</div>'
        for depth, line, part in lines
    )


def art(figure=None, crosses=()):
    """The enamel slides' backdrop: the hero's ground mesh, registration crosses and, if asked, the figure."""
    marks = "".join(site.cross(x, y, 4.5 if hot else 3.5, site.VERM if hot else "#8A8D89", 1.3 if hot else 1) for x, y, hot in crosses)
    return (
        '<svg class="art" viewBox="0 0 1280 530" preserveAspectRatio="xMidYMid slice" aria-hidden="true">'
        + site.mesh_svg(1280, 530, t=14, horizon=0.52, rows=20, alpha=0.22)
        + marks
        + (figure or "")
        + "</svg>"
    )


def slides():
    d = site.load_demo(site.DEMOS[0])
    r, counts, total = d["record"], d["counts"], d["total"]
    repo = site.redact_text(d["session_obj"].cwd or d["repo_name"])[0]
    graph = d["crate"]["@graph"]
    action = next(e for e in graph if e.get("@type") == "CreateAction")
    app = next(e for e in graph if e.get("@type") == "SoftwareApplication")
    sources = [e for e in graph if "SoftwareSourceCode" in e.get("@type", [])]
    para, checks, cff = site.split_disclosure(d["disclosure"])
    checklist = ""
    if checks:
        rows = "".join(
            f'<li class="{"is-on" if line.startswith("[x]") else ""}"><i></i><span>{site.esc(line[3:].strip())}</span></li>' for line in checks[1]
        )
        checklist = f'<div class="panel"><div class="panel-head"><b>Reviewer checklist</b><span>{len(checks[1])} lines</span></div><ul class="checks">{rows}</ul></div>'
    clean, dirty, dirty_code = gate(d)
    leaks = [s for _, segments in d["turns"] for s in segments if s[0]]

    found = "".join(f"<li><span>{KIND_LABELS[kind]}</span><span>{site.esc(raw)}</span></li>" for kind, raw, _ in leaks)
    cells = "".join(f'<div><b>{counts[k]}</b><span class="legend">{k}</span></div>' for k in site.KINDS)

    def more(values, shown):
        left = len(values) - shown
        return f'<p class="more">and {left} more in PROVENANCE.md</p>' if left > 0 else ""

    def items(values):
        return "<ul>" + "".join(f"<li>{site.bars(v)}</li>" for v in values) + "</ul>"

    return [
        (
            art(site.figure_svg(1010, 232, 40, t=13.2, disc=(1136, 126, 112)), [(520, 60, 0), (700, 36, 0), (604, 150, 1), (1236, 420, 0)])
            + '<h1 class="big"><span>AI writes the</span><span>analysis code.</span>'
            '<span class="dim"><i></i>The terminal closes.</span><span class="out">The reasoning</span><span class="out">vanishes.</span></h1>',
            "AI agents write research code in minutes. The reasoning behind it is never written down.",
        ),
        (
            f"""<div class="cols" style="grid-template-columns:minmax(0,1fr) 330px;align-items:center">
<div class="panel"><div class="panel-head"><span><span class="sq exposed"></span><b>{site.esc(d["session"])}</b></span><span>raw local session</span></div>{turns_html(d, False)}</div>
<div class="found"><div class="n">{total}</div><div>sensitive items in one prompt and one reply</div><ol>{found}</ol></div>
</div>""",
            f"One real session transcript holds {total} things a lab could never publish.",
        ),
        (
            art(crosses=[(1190, 40, 1), (90, 470, 0)])
            + terminal(
                repo,
                "local, offline",
                [
                    ("$", site.QUICKSTART[0]),
                    ("", f"Initialized git-labnote in {repo}. Installed post-commit hook at .git/hooks/post-commit."),
                    ("$", site.QUICKSTART[1]),
                    ("", f"Captured entry {r['id']} ({r['commit_sha']}): {len(r['key_decisions'])} decisions, {len(r['alternatives_rejected'])} rejected, {total} redacted."),
                    ("", "Wrote PROVENANCE.md and ro-crate-metadata.json"),
                ],
            )
            + '<div class="facts"><div><span class="lab">Runtime dependencies</span><b>0</b></div><div><span class="lab">Offline, no API calls</span><b>100%</b></div><div><span class="lab">Opt-in post-commit hook</span><b>1</b></div></div>',
            "Two commands. Zero dependencies, 100% offline. The raw transcript stays on your machine.",
        ),
        (
            action_bar("$ labnote capture", "local redactor", "Run local redactor", f"Redacting {total} items...", f"Redacted {total} items")
            + f"""<div class="cols" style="grid-template-columns:minmax(0,1fr) 44px minmax(0,1fr);gap:16px;font-size:17px">
<div class="panel"><div class="panel-head"><span><span class="sq exposed"></span><b>Raw transcript</b></span><span>local only</span></div>{turns_html(d, False)}</div>
{ARROW}
<div class="panel"><div class="panel-head"><span><span class="sq clear"></span><b>After the local redactor</b></span><span>safe to commit</span></div>{turns_html(d, True)}</div>
</div>
<div class="tally">{cells}</div>""",
            f"A deterministic local redactor blacks out all {total} before anything is written to disk.",
        ),
        (
            art(crosses=[(1226, 30, 1)])
            + f"""<div class="sheet prov" style="position:relative">
<div class="prov-hdr"><b>PROVENANCE.md</b><span>{site.esc(", ".join(r["agents"]))} · {site.esc(", ".join(r["models"]))} · {len(r["files_changed"])} files changed</span></div>
<h2><span class="sha">{site.esc(r["commit_sha"])}</span>{site.esc(r["commit_subject"])}</h2>
<div class="cols">
<div><p class="legend">Intent</p><p>{site.bars(r["intent_summary"])}</p><p class="legend">Key decisions</p>{items(r["key_decisions"][-1:])}{more(r["key_decisions"], 1)}</div>
<div><p class="legend">Alternatives rejected</p>{items(r["alternatives_rejected"][:2])}{more(r["alternatives_rejected"], 2)}
<div class="tick"><span class="box"></span>Human verified scientific logic and outputs</div></div>
</div></div>""",
            "Each AI-assisted commit gets a notebook entry, with a sign-off box only a person can tick.",
        ),
        (
            f"""<div class="cols" style="grid-template-columns:minmax(0,1.32fr) minmax(0,1fr)">
<div class="panel"><div class="panel-head"><b>ro-crate-metadata.json</b><span>RO-Crate 1.1 JSON-LD</span></div><div class="json">{action_json(action)}</div></div>
<div class="graph">
<div class="node main" data-part="root"><div class="node-role">root record · commit</div><b>CreateAction</b><span>{site.esc(action["name"])}</span></div>
<div class="branches">
<div class="branch" data-part="instrument"><div class="node"><div class="node-role">instrument · AI agent used</div><b>SoftwareApplication</b><span>{site.esc(app["name"])}</span></div></div>
<div class="branch" data-part="result"><div class="node"><div class="node-role">result · code files written</div><b>SoftwareSourceCode</b><span>{site.esc(", ".join(Path(s["name"]).name for s in sources))}</span></div></div>
</div>
<div class="zenodo" data-part="zenodo">Ready for a Zenodo deposit<span>{len(graph)} linked entities, W3C PROV and Schema.org terms</span></div>
</div>
</div>""",
            "The same record exports as RO-Crate 1.1 JSON-LD, ready to archive on Zenodo.",
        ),
        (
            art(crosses=[(1190, 40, 1), (90, 470, 0)])
            + terminal(
                "CI leak gate",
                "labnote verify",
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
            action_bar("$ labnote disclosure", "methods + citation + checklist", "Generate disclosure", "Generating...", "Ready to paste")
            + f"""<div class="cols" style="grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);align-items:start">
<div class="sheet"><div class="prov-hdr" style="margin:0 26px;padding-top:16px"><b>Methods paragraph</b><span>copy to manuscript</span></div><div class="disc">{site.esc(para)}</div></div>
<div class="side"><div class="panel"><div class="panel-head"><b>CITATION.cff</b><span>snippet</span></div><div class="cff">{site.esc(cff)}</div></div>{checklist}</div>
</div>""",
            "One command prints the AI disclosure paragraph a journal asks for.",
        ),
        (
            art(site.figure_svg(1010, 250, 40, t=15.4, disc=(1136, 144, 112)), [(560, 50, 0), (760, 96, 1), (1236, 440, 0)])
            + f"""<div class="end">
<h1 class="big"><span>Keep the</span><span class="out">lab notebook.</span></h1>
<dl><dt>Open</dt><dd>Apache 2.0 · CC BY 4.0 · CC0</dd><dt>Today (v0.1)</dt><dd>Claude Code · Codex CLI · Cursor / JSON / Markdown</dd><dt>Next (v0.2)</dt><dd>GitHub Copilot · Gemini CLI</dd></dl>
</div>""",
            "git-labnote: open source, local-first provenance for AI-assisted research code.",
        ),
    ]


def page(n, total, chapter, body, caption):
    progress = "".join(f'<i class="{"on" if i == n - 1 else "done" if i < n else ""}"></i>' for i in range(total))
    dark = n in DARK
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1280">
<title>git-labnote walkthrough {n:02d} / {total:02d}</title>
{site.FONTS}
<style>{site.TOKENS}{CSS}</style></head>
<body><main class="slide{" dark" if dark else ""}">
<header class="topbar"><div class="wordmark">{site.mark(24, site.WELL_INK if dark else site.INK)}<span>GIT-LABNOTE</span></div><div class="where"><span class="chapter">{site.esc(chapter)}</span><span><b>{n:02d}</b> / {total:02d}</span></div></header>
<div class="content">{body}</div>
<footer class="caption"><div class="progress">{progress}</div><p>{site.esc(caption)}</p></footer>
</main></body></html>
"""


# Reports, per slide, how far the content runs past its frame and how far anything runs past the slide.
FIT_JS = """<script>document.fonts.ready.then(function () {
  var slide = document.querySelector('.slide'), content = document.querySelector('.content');
  var box = content.getBoundingClientRect(), over = 0;
  content.querySelectorAll('*:not(svg.art):not(svg.art *)').forEach(function (node) {
    var r = node.getBoundingClientRect();
    if (!r.width || !r.height) return;
    over = Math.max(over, r.bottom - box.bottom, box.top - r.top, r.right - box.right, box.left - r.left);
  });
  var cap = document.querySelector('.caption'), text = cap.querySelector('p').getBoundingClientRect(), bar = cap.getBoundingClientRect();
  over = Math.max(over, text.bottom - bar.bottom, text.right - bar.right);
  slide.setAttribute('data-over', over.toFixed(1));
  slide.setAttribute('data-scroll', Math.max(document.documentElement.scrollWidth - 1280, document.documentElement.scrollHeight - 720));
});</script>"""


def chrome(*args):
    return subprocess.run(
        [site.CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1", "--window-size=1280,720", "--virtual-time-budget=9000", *args],
        check=True, capture_output=True, text=True,
    ).stdout


def check_fit(paths):
    """Stop the build if a slide's content does not sit inside its 1280x720 frame."""
    for path in paths:
        probe = path.with_suffix(".probe.html")
        probe.write_text(path.read_text().replace("</body>", FIT_JS + "</body>"))
        try:
            dom = chrome("--dump-dom", probe.as_uri())
        finally:
            probe.unlink()
        over, scroll = re.search(r'data-over="(-?[\d.]+)"', dom), re.search(r'data-scroll="(-?[\d.]+)"', dom)
        if not over or not scroll:
            sys.exit(f"{path.name}: the fit check did not run")
        if float(over.group(1)) > 1 or float(scroll.group(1)) > 0:
            sys.exit(f"{path.name}: content runs {over.group(1)}px past its frame (page overflow {scroll.group(1)}px)")
    print(f"all {len(paths)} slides fit inside 1280x720")


def render_video(paths):
    """Screenshot each slide and cut dist/demo.mp4 (crossfaded, silent) and dist/demo-poster.png."""
    frames = []
    for path in paths:
        frame = path.with_suffix(".png")
        chrome(f"--screenshot={frame}", path.as_uri())
        frames.append(frame)
    inputs, chain, at, last = [], [], 0.0, "0:v"
    for i, (frame, seconds) in enumerate(zip(frames, SECONDS)):
        hold = seconds + (FADE if i < len(frames) - 1 else 0)
        inputs += ["-loop", "1", "-t", f"{hold}", "-i", str(frame)]
        if i:
            at += SECONDS[i - 1]
            chain.append(f"[{last}][{i}:v]xfade=transition=fade:duration={FADE}:offset={at:.2f}[v{i}]")
            last = f"v{i}"
    site.DIST.mkdir(exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(chain), "-map", f"[{last}]",
         "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", "-t", f"{sum(SECONDS)}",
         str(site.DIST / "demo.mp4")],
        check=True,
    )
    shutil.copyfile(frames[0], site.DIST / "demo-poster.png")
    print(f"wrote {site.DIST / 'demo.mp4'} ({sum(SECONDS):.0f}s) and {site.DIST / 'demo-poster.png'}")


def main():
    built = slides()
    if len(built) != len(site.CHAPTERS):
        sys.exit(f"{len(built)} slides but {len(site.CHAPTERS)} chapter names in build.py")
    OUT.mkdir(exist_ok=True)
    paths = []
    for n, ((body, caption), chapter) in enumerate(zip(built, site.CHAPTERS), 1):
        path = OUT / f"slide_{n:02d}.html"
        path.write_text(site.guard(page(n, len(built), chapter, body, caption), path.name))
        paths.append(path)
    print(f"wrote {len(built)} slides to {OUT}")
    if not Path(site.CHROME).exists():
        print("Chrome not found: the fit check and the video were skipped")
        return
    check_fit(paths)
    if "--slides" not in sys.argv and shutil.which("ffmpeg"):
        render_video(paths)


if __name__ == "__main__":
    main()
