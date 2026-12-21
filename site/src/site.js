// git-labnote.org page script: the UTC clock, the fact ticker, the copy keys, the live provenance
// artifact (discipline keys, local redactor, human sign-off) and the hero figure (a projected
// wireframe mesh with a commit prism, two telemetry rings and a flat disc). No dependencies.
(function () {
  "use strict";

  function $(id) {
    return document.getElementById(id);
  }

  function all(sel, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(sel));
  }

  function one(sel, root) {
    return (root || document).querySelector(sel);
  }

  var still = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };

  // ---------- UTC clock in the top bar ----------
  var utc = $("utc");
  if (utc) {
    var two = function (n) { return (n < 10 ? "0" : "") + n; };
    var tickClock = function () {
      var d = new Date();
      utc.textContent = "UTC " + two(d.getUTCHours()) + ":" + two(d.getUTCMinutes()) + ":" + two(d.getUTCSeconds());
    };
    tickClock();
    setInterval(tickClock, 1000);
  }

  // ---------- Ticker: repeat the fact set until it covers the bar, then loop by one set width ----------
  var ticker = $("ticker");
  function buildTicker() {
    if (!ticker || still.matches) return;
    var track = one(".ticker-track", ticker);
    var first = one(".ticker-set", track);
    all(".ticker-set", track).slice(1).forEach(function (n) { track.removeChild(n); });
    var w = first.getBoundingClientRect().width;
    if (!w) return;
    var copies = Math.ceil(ticker.clientWidth / w) + 1;
    for (var i = 0; i < copies; i++) {
      var clone = first.cloneNode(true);
      clone.setAttribute("aria-hidden", "true");
      track.appendChild(clone);
    }
    ticker.style.setProperty("--shift", -w + "px");
    ticker.style.setProperty("--dur", Math.round(w / 34) + "s");
    ticker.classList.add("is-run");
  }
  buildTicker();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(buildTicker);

  // ---------- Copy keys ----------
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(function () { return legacyCopy(text); });
    }
    return legacyCopy(text);
  }

  function legacyCopy(text) {
    return new Promise(function (resolve, reject) {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.cssText = "position:fixed;left:-999px;top:0;opacity:0";
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      if (ok) resolve(); else reject(new Error("copy failed"));
    });
  }

  all("[data-copy], [data-copy-from]").forEach(function (key) {
    var isIcon = key.classList.contains("key-icon");
    var idle = key.textContent;
    var idleAria = key.getAttribute("aria-label") || "";
    var timer = 0;
    key.addEventListener("click", function () {
      var from = key.getAttribute("data-copy-from");
      var text = from ? $(from).textContent : key.getAttribute("data-copy");
      var settle = function (label, done) {
        if (isIcon) {
          key.setAttribute("aria-label", label);
        } else {
          key.textContent = label;
        }
        key.classList.toggle("is-done", done);
        clearTimeout(timer);
        timer = setTimeout(function () {
          if (isIcon) {
            key.setAttribute("aria-label", idleAria);
          } else {
            key.textContent = idle;
          }
          key.classList.remove("is-done");
        }, 1800);
      };
      copyText(text.trim()).then(function () { settle("Copied", true); }, function () { settle("Select text", false); });
    });
  });

  // ---------- Live provenance artifact ----------
  var annunciator = $("annunciator");
  var annHead = $("annHead");
  var annDetail = $("annDetail");
  var campMeta = $("campMeta");
  var keys = all(".camp-key");
  var demos = {};
  var active = null;

  function announce(demo, swap) {
    if (!annunciator || demo !== active) return;
    var left = demo.leaks.length - demo.done;
    var signed = demo.others + (demo.box.checked ? 1 : 0);
    var sign = "Human sign-off: " + signed + " of " + demo.total + (demo.total === 1 ? " entry" : " entries");
    if (left === 0) {
      annHead.textContent = "0 leaks verified · " + demo.done + " redacted locally";
      annDetail.textContent = "Committed files pass the tool's own leak scan. " + sign;
    } else if (demo.done === 0) {
      annHead.textContent = left + " sensitive items exposed";
      annDetail.textContent = demo.file + " · raw local transcript, nothing redacted yet. " + sign;
    } else {
      annHead.textContent = demo.done + " redacted locally · " + left + " exposed";
      annDetail.textContent = demo.file + " · local redactor running. " + sign;
    }
    annunciator.classList.toggle("is-clear", left === 0);
    if (swap && !still.matches) {
      annunciator.classList.remove("is-swap");
      void annunciator.offsetWidth;
      annunciator.classList.add("is-swap");
    }
  }

  function showMeta(demo) {
    if (!campMeta) return;
    campMeta.textContent = "";
    demo.meta.forEach(function (pair) {
      var row = document.createElement("div");
      var dt = document.createElement("dt");
      var dd = document.createElement("dd");
      dt.className = "legend";
      dt.textContent = pair[0];
      dd.className = "mono";
      dd.textContent = pair[1];
      row.appendChild(dt);
      row.appendChild(dd);
      campMeta.appendChild(row);
    });
  }

  // Bring the two live RO-Crate lines into view inside their own scroll pane (never the page).
  function centreLive(demo) {
    var pane = one(".json", demo.root);
    var line = one(".jl.live", pane);
    if (!pane || !line || !pane.clientHeight) return;
    pane.scrollTop = Math.max(0, line.offsetTop - pane.offsetTop - pane.clientHeight / 2 + 40);
  }

  function select(key) {
    var demo = demos[key];
    if (!demo) return;
    active = demo;
    keys.forEach(function (k) { k.setAttribute("aria-pressed", String(k.getAttribute("data-demo") === key)); });
    Object.keys(demos).forEach(function (name) { demos[name].root.hidden = name !== key; });
    showMeta(demo);
    announce(demo, true);
    centreLive(demo);
  }

  all(".demo").forEach(function (root) {
    var demo = {
      root: root,
      file: root.getAttribute("data-file"),
      meta: JSON.parse(root.getAttribute("data-meta")),
      others: Number(root.getAttribute("data-others")) || 0,
      total: Number(root.getAttribute("data-total")) || 1,
      leaks: all(".leak", root),
      toggle: one(".toggle", root),
      box: one(".signoff input", root),
      done: 0,
      timers: [],
    };
    demos[root.getAttribute("data-demo")] = demo;

    function tally() {
      var red = demo.leaks.filter(function (leak) { return leak.classList.contains("is-red"); });
      demo.done = red.length;
      all("[data-count]", root).forEach(function (cell) {
        var kind = cell.getAttribute("data-count");
        var n = red.filter(function (leak) { return leak.getAttribute("data-kind") === kind; }).length;
        cell.textContent = n;
        cell.classList.toggle("is-hit", n > 0);
      });
      announce(demo, false);
    }

    // Blocks the spans out one after another, so the audit counts tick up as each one goes.
    function setRedacted(on) {
      demo.timers.forEach(clearTimeout);
      demo.timers = [];
      root.classList.toggle("is-redacted", on);
      one("span", demo.toggle).textContent = on ? "Show raw transcript" : "Apply local redactor";
      demo.toggle.setAttribute("aria-pressed", String(on));
      demo.leaks.forEach(function (leak, i) {
        var flip = function () {
          leak.textContent = leak.getAttribute(on ? "data-red" : "data-raw");
          leak.classList.toggle("is-red", on);
          tally();
        };
        if (on && !still.matches) demo.timers.push(setTimeout(flip, i * 120)); else flip();
      });
      tally();
    }

    function setVerified(on, flash) {
      var signed = demo.others + (on ? 1 : 0);
      root.classList.toggle("is-verified", on);
      all("[data-live]", root).forEach(function (node) {
        var what = node.getAttribute("data-live");
        if (what === "status") node.textContent = on ? "CompletedActionStatus" : "PotentialActionStatus";
        if (what === "verified") node.textContent = on ? "true" : "false";
        if (what === "count") node.textContent = signed;
        node.classList.toggle("on", on);
      });
      all("[data-live-box]", root).forEach(function (row) {
        var full = signed >= demo.total;
        row.classList.toggle("is-on", full);
        one(".ck-state", row).textContent = full ? "Done: " : "Open: ";
      });
      announce(demo, flash);
      if (!flash) return;
      centreLive(demo);
      all(".jl.live", root).forEach(function (row) {
        row.classList.remove("flash");
        void row.offsetWidth;
        row.classList.add("flash");
      });
    }

    demo.toggle.addEventListener("click", function () { setRedacted(!root.classList.contains("is-redacted")); });
    demo.box.addEventListener("change", function () { setVerified(demo.box.checked, true); });
    setVerified(demo.box.checked, false);
  });

  keys.forEach(function (key) {
    key.addEventListener("click", function () { select(key.getAttribute("data-demo")); });
  });
  if (keys.length) select(keys[0].getAttribute("data-demo"));

  // ---------- Interactive HTML walkthrough deck ----------
  var deckViewport = $("deckViewport");
  var deckTemplate = $("deckTemplate");
  if (deckViewport && deckTemplate && deckViewport.attachShadow) {
    var shadow = deckViewport.attachShadow({ mode: "open" });
    shadow.appendChild(deckTemplate.content.cloneNode(true));
    var stage = one(".deck-stage", shadow);
    var slideEls = all(".slide", shadow);
    var segs = all(".deck-seg");
    var stepBtns = all(".step-btn");
    var playBtn = $("deckPlay");
    var playLbl = one(".deck-play-lbl", playBtn);
    var prevBtn = $("deckPrev");
    var nextBtn = $("deckNext");
    var nowEl = $("deckNow");
    var barsWrap = one(".deck-bars");
    var tourSec = $("video");
    var totalSlides = slideEls.length;
    var deckIdx = 0;
    var deckPlaying = !still.matches;
    var deckInView = false;
    var deckHovered = false;
    var deckStarted = false;
    var deckElapsed = 0;
    var deckLast = 0;
    var deckRaf = 0;
    var slideTimers = [];

    all(".term .cmd", shadow).forEach(function (cmd) { cmd.setAttribute("data-full", cmd.textContent); });
    all(".tally b", shadow).forEach(function (b) { b.setAttribute("data-target", b.textContent); });

    var clearSlideTimers = function () {
      slideTimers.forEach(clearTimeout);
      slideTimers = [];
      all(".caret", shadow).forEach(function (c) { c.remove(); });
    };

    var later = function (fn, ms) {
      var id = setTimeout(fn, ms);
      slideTimers.push(id);
      return id;
    };

    var pulse = function (el, cls) {
      if (!el) return;
      el.classList.remove(cls);
      void el.offsetWidth;
      el.classList.add(cls);
    };

    var setActBtn = function (btn, state) {
      if (!btn) return;
      btn.classList.remove("is-pressing", "is-running", "is-done");
      var lbl = one(".act-lbl", btn);
      if (state === "pressing") {
        btn.classList.add("is-pressing");
        if (lbl) lbl.textContent = btn.getAttribute("data-idle") || "";
      } else if (state === "running") {
        btn.classList.add("is-running");
        if (lbl) lbl.textContent = btn.getAttribute("data-run") || "";
      } else if (state === "done") {
        btn.classList.add("is-done");
        if (lbl) lbl.textContent = btn.getAttribute("data-done") || "";
      } else if (lbl) {
        lbl.textContent = btn.getAttribute("data-idle") || "";
      }
    };

    var runTerminal = function (slideEl, opts, onDone) {
      var lines = all(".tline", slideEl);
      var speedMs = opts.speedMs || 34;
      var afterCmdMs = opts.afterCmdMs || 300;
      var afterOutMs = opts.afterOutMs || 1000;
      var betweenOutMs = opts.betweenOutMs || 360;
      var startMs = opts.startMs || 450;
      lines.forEach(function (ln) { ln.classList.add("is-wait"); });
      var step = function (i) {
        if (i >= lines.length) {
          if (onDone) onDone();
          return;
        }
        var ln = lines[i];
        var kind = ln.getAttribute("data-kind");
        if (kind === "cmd") {
          ln.classList.remove("is-wait");
          var cmd = one(".cmd", ln);
          var full = (cmd && cmd.getAttribute("data-full")) || "";
          if (!cmd) {
            later(function () { step(i + 1); }, afterCmdMs);
            return;
          }
          var caret = document.createElement("span");
          caret.className = "caret";
          cmd.textContent = "";
          ln.appendChild(caret);
          var ch = 0;
          var typeNext = function () {
            if (ch < full.length) {
              ch += 1;
              cmd.textContent = full.slice(0, ch);
              later(typeNext, speedMs);
            } else {
              caret.remove();
              later(function () { step(i + 1); }, afterCmdMs);
            }
          };
          typeNext();
        } else {
          ln.classList.remove("is-wait");
          var nextKind = lines[i + 1] ? lines[i + 1].getAttribute("data-kind") : "";
          later(function () { step(i + 1); }, nextKind === "out" ? betweenOutMs : afterOutMs);
        }
      };
      later(function () { step(0); }, startMs);
    };

    var playSlideScene = function (idx) {
      clearSlideTimers();
      if (still.matches) return;
      var slideEl = slideEls[idx];
      if (!slideEl) return;

      if (idx === 1) {
        var leaks = all(".leak", slideEl);
        var rows = all(".found li", slideEl);
        var numEl = one(".found .n", slideEl);
        leaks.forEach(function (el) { el.classList.remove("is-active"); el.classList.add("is-dim"); });
        rows.forEach(function (el) { el.classList.remove("is-active"); el.classList.add("is-wait"); });
        if (numEl) numEl.textContent = "0";
        leaks.forEach(function (el, i) {
          later(function () {
            if (i > 0) {
              leaks[i - 1].classList.remove("is-active");
              if (rows[i - 1]) rows[i - 1].classList.remove("is-active");
            }
            el.classList.remove("is-dim");
            el.classList.add("is-active");
            if (rows[i]) {
              rows[i].classList.remove("is-wait");
              rows[i].classList.add("is-active");
            }
            if (numEl) {
              numEl.textContent = String(i + 1);
              pulse(numEl, "is-bump");
            }
          }, 450 + i * 850);
        });
        later(function () {
          leaks.forEach(function (el) { el.classList.remove("is-active"); });
          rows.forEach(function (el) { el.classList.remove("is-active"); });
        }, 450 + leaks.length * 850);
      } else if (idx === 2) {
        var facts = all(".facts > div", slideEl);
        facts.forEach(function (el) { el.classList.add("is-wait"); });
        runTerminal(slideEl, { speedMs: 40, afterCmdMs: 320, afterOutMs: 1050, betweenOutMs: 450, startMs: 450 }, function () {
          facts.forEach(function (el, i) {
            later(function () { el.classList.remove("is-wait"); }, i * 300);
          });
        });
      } else if (idx === 3) {
        var btn = one(".act-btn", slideEl);
        var arrow = one(".arrow", slideEl);
        var panels = all(".panel", slideEl);
        var leftPanel = panels[0];
        var rightPanel = panels[1];
        var lLeaks = leftPanel ? all(".leak", leftPanel) : [];
        var rLeaks = rightPanel ? all(".leak", rightPanel) : [];
        var tallyCells = all(".tally > div", slideEl);
        var countByKind = {};
        setActBtn(btn, "idle");
        if (arrow) arrow.classList.remove("is-flow", "is-done");
        if (rightPanel) rightPanel.classList.add("is-pending");
        lLeaks.forEach(function (lk) { lk.classList.remove("is-active"); });
        tallyCells.forEach(function (cell) {
          var b = one("b", cell);
          var lbl = one(".legend", cell);
          if (b) {
            b.textContent = "0";
            b.classList.add("is-zero");
            b.classList.remove("is-bump");
          }
          if (lbl && b) countByKind[lbl.textContent.trim().toLowerCase()] = { b: b, n: 0 };
        });
        rLeaks.forEach(function (lk) {
          lk.textContent = lk.getAttribute("data-raw");
          lk.classList.remove("is-red");
        });
        later(function () { setActBtn(btn, "pressing"); }, 850);
        later(function () {
          setActBtn(btn, "running");
          if (arrow) arrow.classList.add("is-flow");
          if (rightPanel) rightPanel.classList.remove("is-pending");
        }, 1080);
        rLeaks.forEach(function (lk, i) {
          later(function () {
            lLeaks.forEach(function (ll) { ll.classList.remove("is-active"); });
            if (lLeaks[i]) lLeaks[i].classList.add("is-active");
            lk.textContent = lk.getAttribute("data-red");
            lk.classList.add("is-red");
            var kind = (lk.getAttribute("data-kind") || "").toLowerCase();
            if (countByKind[kind]) {
              countByKind[kind].n += 1;
              countByKind[kind].b.textContent = String(countByKind[kind].n);
              countByKind[kind].b.classList.remove("is-zero");
              pulse(countByKind[kind].b, "is-bump");
            }
          }, 1350 + i * 780);
        });
        later(function () {
          lLeaks.forEach(function (ll) { ll.classList.remove("is-active"); });
          if (arrow) {
            arrow.classList.remove("is-flow");
            arrow.classList.add("is-done");
          }
          setActBtn(btn, "done");
        }, 1350 + rLeaks.length * 780 + 150);
      } else if (idx === 4) {
        var tick = one(".tick", slideEl);
        if (tick) {
          tick.classList.remove("is-ticked");
          later(function () { tick.classList.add("is-ticked"); }, 2100);
        }
      } else if (idx === 5) {
        var jLines = all(".jl", slideEl);
        var rootNode = one('.node[data-part="root"]', slideEl);
        var instBranch = one('.branch[data-part="instrument"]', slideEl);
        var resBranch = one('.branch[data-part="result"]', slideEl);
        var zenodo = one('[data-part="zenodo"]', slideEl);
        var hiPart = function (part) {
          jLines.forEach(function (jl) { jl.classList.toggle("is-hi", Boolean(part) && jl.getAttribute("data-part") === part); });
        };
        hiPart("");
        [rootNode, instBranch, resBranch, zenodo].forEach(function (el) {
          if (el) {
            el.classList.remove("is-active");
            el.classList.add("is-wait");
          }
        });
        later(function () {
          hiPart("root");
          if (rootNode) {
            rootNode.classList.remove("is-wait");
            rootNode.classList.add("is-active");
          }
        }, 450);
        later(function () {
          if (rootNode) rootNode.classList.remove("is-active");
          hiPart("instrument");
          if (instBranch) {
            instBranch.classList.remove("is-wait");
            instBranch.classList.add("is-active");
          }
        }, 1950);
        later(function () {
          if (instBranch) instBranch.classList.remove("is-active");
          hiPart("result");
          if (resBranch) {
            resBranch.classList.remove("is-wait");
            resBranch.classList.add("is-active");
          }
        }, 3450);
        later(function () {
          hiPart("");
          if (resBranch) resBranch.classList.remove("is-active");
          if (zenodo) zenodo.classList.remove("is-wait");
        }, 4800);
      } else if (idx === 6) {
        runTerminal(slideEl, { speedMs: 34, afterCmdMs: 300, afterOutMs: 1000, betweenOutMs: 360, startMs: 450 }, null);
      } else if (idx === 7) {
        var dBtn = one(".act-btn", slideEl);
        var sheet = one(".sheet", slideEl);
        var sidePanels = all(".side .panel", slideEl);
        var checks = all(".checks li", slideEl);
        setActBtn(dBtn, "idle");
        if (sheet) sheet.classList.add("is-wait");
        sidePanels.forEach(function (p) { p.classList.add("is-wait"); });
        checks.forEach(function (li) { li.classList.add("is-wait"); });
        later(function () { setActBtn(dBtn, "pressing"); }, 800);
        later(function () { setActBtn(dBtn, "running"); }, 1030);
        later(function () { if (sheet) sheet.classList.remove("is-wait"); }, 1250);
        later(function () { if (sidePanels[0]) sidePanels[0].classList.remove("is-wait"); }, 2450);
        later(function () { if (sidePanels[1]) sidePanels[1].classList.remove("is-wait"); }, 3400);
        checks.forEach(function (li, i) {
          later(function () { li.classList.remove("is-wait"); }, 3650 + i * 320);
        });
        later(function () { setActBtn(dBtn, "done"); }, 3650 + checks.length * 320 + 200);
      }
    };

    var scaleDeck = function () {
      var w = deckViewport.clientWidth;
      if (w && stage) stage.style.transform = "scale(" + (w / 1280) + ")";
    };

    var pad2 = function (n) { return (n < 10 ? "0" : "") + n; };

    var deckGo = function (next) {
      deckIdx = ((next % totalSlides) + totalSlides) % totalSlides;
      deckElapsed = 0;
      slideEls.forEach(function (el, i) { el.classList.toggle("is-on", i === deckIdx); });
      segs.forEach(function (seg, i) {
        seg.classList.toggle("is-done", i < deckIdx);
        seg.classList.toggle("is-on", i === deckIdx);
        seg.setAttribute("aria-selected", String(i === deckIdx));
        seg.style.setProperty("--p", i < deckIdx ? "1" : i === deckIdx && still.matches ? "1" : "0");
      });
      stepBtns.forEach(function (btn, i) { btn.classList.toggle("is-on", i === deckIdx); });
      if (nowEl && segs[deckIdx]) {
        nowEl.textContent = pad2(deckIdx + 1) + " / " + pad2(totalSlides) + " \u00b7 " + segs[deckIdx].getAttribute("data-chapter");
      }
      playSlideScene(deckIdx);
    };

    var syncPlayBtn = function () {
      if (!playBtn) return;
      playBtn.setAttribute("aria-pressed", String(deckPlaying));
      playBtn.setAttribute("aria-label", deckPlaying ? "Pause walkthrough" : "Play walkthrough");
      if (playLbl) playLbl.textContent = deckPlaying ? "Pause" : "Play";
    };

    var deckTick = function (now) {
      deckRaf = 0;
      if (!deckPlaying || !deckInView || deckHovered || document.hidden || still.matches) {
        deckLast = 0;
        return;
      }
      if (!deckLast) deckLast = now;
      var dt = Math.min(now - deckLast, 200);
      deckLast = now;
      deckElapsed += dt;
      var dur = (Number(segs[deckIdx].getAttribute("data-sec")) || 5) * 1000;
      if (deckElapsed >= dur) {
        deckGo(deckIdx + 1);
      } else {
        segs[deckIdx].style.setProperty("--p", (deckElapsed / dur).toFixed(4));
      }
      deckRaf = requestAnimationFrame(deckTick);
    };

    var deckStart = function () {
      if (!deckRaf && deckPlaying && deckInView && !deckHovered && !document.hidden && !still.matches) {
        deckLast = 0;
        deckRaf = requestAnimationFrame(deckTick);
      }
    };

    segs.forEach(function (seg, i) {
      seg.addEventListener("click", function () { deckGo(i); deckStart(); });
    });
    all(".act-btn", shadow).forEach(function (btn) {
      btn.addEventListener("click", function () {
        var sl = btn.closest(".slide");
        if (!sl) return;
        deckElapsed = 0;
        playSlideScene(Number(sl.getAttribute("data-slide")));
      });
    });
    stepBtns.forEach(function (btn, i) {
      btn.addEventListener("click", function () { deckGo(i); deckStart(); });
    });
    if (prevBtn) prevBtn.addEventListener("click", function () { deckGo(deckIdx - 1); deckStart(); });
    if (nextBtn) nextBtn.addEventListener("click", function () { deckGo(deckIdx + 1); deckStart(); });
    if (playBtn) {
      playBtn.addEventListener("click", function () {
        deckPlaying = !deckPlaying;
        syncPlayBtn();
        deckStart();
      });
    }
    [barsWrap, deckViewport].forEach(function (el) {
      if (!el) return;
      el.addEventListener("mouseenter", function () { deckHovered = true; });
      el.addEventListener("mouseleave", function () { deckHovered = false; deckStart(); });
    });
    if (tourSec && "IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        var wasInView = deckInView;
        deckInView = entries[0].isIntersecting;
        if (!wasInView && deckInView && !deckStarted) {
          deckStarted = true;
          deckGo(deckIdx);
        }
        deckStart();
      }, { threshold: 0.25 }).observe(tourSec);
    } else {
      deckInView = true;
    }
    document.addEventListener("visibilitychange", deckStart);
    if ("ResizeObserver" in window) new ResizeObserver(scaleDeck).observe(deckViewport);
    else window.addEventListener("resize", scaleDeck);
    scaleDeck();
    deckGo(0);
    syncPlayBtn();
    deckStart();
  }

  // ---------- Footer disc bounce ----------
  var baseDisc = $("baseDisc");
  if (baseDisc && !still.matches) {
    var baseBand = one(".base");
    var replay = function (cls) {
      baseDisc.classList.remove("is-bounce", "is-hop");
      void baseDisc.offsetWidth;
      baseDisc.classList.add(cls);
    };
    if (baseBand && "IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        if (entries[0].isIntersecting) {
          replay("is-bounce");
        } else {
          baseDisc.classList.remove("is-bounce");
        }
      }, { threshold: 0.25 }).observe(baseBand);
    }
    baseDisc.addEventListener("mouseenter", function () { replay("is-hop"); });
    baseDisc.addEventListener("click", function () { replay("is-hop"); });
  }

  // ---------- Hero figure ----------
  var cv = $("heroMesh");
  var box = $("heroObj");
  if (!cv || !cv.getContext || !box) return;
  var spinEl = $("heroSpin");
  var hero = cv.parentElement;
  var headOut = one(".hl-out", hero);
  var ctx = cv.getContext("2d");
  var INK = "17,19,21";
  var PAPER = "#F3F4F1";
  var VERM = "#E8371F";
  var W = 0, H = 0;
  var ROWS = 50;
  var CAM_Y = 3;
  var raf = 0, last = 0, prevNow = 0, onScreen = true, t0 = 0;

  // Commit prism: a record cube nested in a repository cube, threaded on a commit line.
  // P holds the points, B the structure (drawn heavier), E the detail, N the commit nodes.
  var PRISM = __PRISM__;

  // Registration crosses above the horizon: fixed positions, as fractions of the hero
  var MARKS = [
    [0.06, 0.2, 0], [0.16, 0.34, 0], [0.24, 0.12, 0], [0.33, 0.3, 1], [0.41, 0.08, 0], [0.47, 0.25, 0],
    [0.52, 0.14, 0], [0.585, 0.33, 0], [0.63, 0.06, 0], [0.705, 0.42, 1], [0.93, 0.5, 0], [0.975, 0.3, 0],
  ];

  // 3x3 rotation helpers so thumb/pointer dragging works in screen space without gimbal lock.
  function matMul(a, b) {
    return [
      a[0] * b[0] + a[1] * b[3] + a[2] * b[6], a[0] * b[1] + a[1] * b[4] + a[2] * b[7], a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
      a[3] * b[0] + a[4] * b[3] + a[5] * b[6], a[3] * b[1] + a[4] * b[4] + a[5] * b[7], a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
      a[6] * b[0] + a[7] * b[3] + a[8] * b[6], a[6] * b[1] + a[7] * b[4] + a[8] * b[7], a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
    ];
  }

  function matVec(m, v) {
    return [
      m[0] * v[0] + m[1] * v[1] + m[2] * v[2],
      m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
      m[6] * v[0] + m[7] * v[1] + m[8] * v[2],
    ];
  }

  function matRotX(a) {
    var c = Math.cos(a), s = Math.sin(a);
    return [1, 0, 0, 0, c, -s, 0, s, c];
  }

  function matRotY(a) {
    var c = Math.cos(a), s = Math.sin(a);
    return [c, 0, s, 0, 1, 0, -s, 0, c];
  }

  function matRotZ(a) {
    var c = Math.cos(a), s = Math.sin(a);
    return [c, -s, 0, s, c, 0, 0, 0, 1];
  }

  // Rodrigues rotation around an axis in the screen XY plane (ax = vertical drag, ay = horizontal drag).
  function matRotScreen(ax, ay) {
    var ang = Math.hypot(ax, ay);
    if (ang < 1e-6) return [1, 0, 0, 0, 1, 0, 0, 0, 1];
    var ux = ax / ang, uy = ay / ang;
    var c = Math.cos(ang), s = Math.sin(ang), k = 1 - c;
    return [
      c + ux * ux * k, ux * uy * k, uy * s,
      ux * uy * k, c + uy * uy * k, -ux * s,
      -uy * s, ux * s, c,
    ];
  }

  // Keep the orientation matrix orthonormal across long sessions.
  function matOrtho(m) {
    var x0 = m[0], x1 = m[3], x2 = m[6];
    var lx = Math.hypot(x0, x1, x2) || 1;
    x0 /= lx; x1 /= lx; x2 /= lx;
    var y0 = m[1], y1 = m[4], y2 = m[7];
    var dot = x0 * y0 + x1 * y1 + x2 * y2;
    y0 -= dot * x0; y1 -= dot * x1; y2 -= dot * x2;
    var ly = Math.hypot(y0, y1, y2) || 1;
    y0 /= ly; y1 /= ly; y2 /= ly;
    var z0 = x1 * y2 - x2 * y1;
    var z1 = x2 * y0 - x0 * y2;
    var z2 = x0 * y1 - x1 * y0;
    return [x0, y0, z0, x1, y1, z1, x2, y2, z2];
  }

  // Interactive cube state: starts at the exact pose of the initial static frame (t = 14).
  var prismMat = matMul(matRotZ(0.27), matMul(matRotX(0.36), matRotY(14 * 0.2)));
  var ringA = 14 * 0.11;
  var ringB = -14 * 0.08;
  var markA = 14 * 0.32;
  var spinWx = 0, spinWy = 0;
  var ringVel = 0, dragCouple = 0;
  var tiltX = 0, tiltY = 0;
  var dragging = false, activePointerId = null;
  var lastX = 0, lastY = 0, lastMoveTime = 0, dragStartTime = 0, dragMoved = 0;
  var figCx = 0, figCy = 0, figR = 100;
  var spinLayout = [0, 0, 0];

  function isSpinActive() {
    return dragging || Math.hypot(spinWx, spinWy) > 0.03 || Math.abs(tiltX) > 0.002 || Math.abs(tiltY) > 0.002 || Math.abs(ringVel) > 0.03;
  }

  function ground(x, z, t) {
    return (
      0.62 * Math.sin(x * 0.21 + t * 0.34) * Math.cos(z * 0.16 - t * 0.26) +
      0.4 * Math.sin(x * 0.09 - z * 0.11 + t * 0.17) +
      0.95 * Math.sin(z * 0.07 + 1.3 + t * 0.05) * Math.cos(x * 0.045)
    );
  }

  function drawMesh(t) {
    var wf = Math.max(W, 900);
    var f = wf * 0.9;
    var hz = H * 0.43;
    var zn = (f * CAM_Y) / ((H - hz) * 1.2);
    var zr = Math.pow(11, 1 / ROWS);
    var dx = (0.1 * zn) / 0.9;
    var half = Math.ceil(((zn * 11 * (W / 2)) / f) / dx) + 2;
    var cols = half * 2 + 1;
    var prev = null;
    var z = zn;
    ctx.lineWidth = 1;
    for (var k = 0; k <= ROWS; k++) {
      var u = k / ROWS;
      var s = f / z;
      var row = new Float32Array(cols * 2);
      for (var c = 0; c < cols; c++) {
        var x = (c - half + 0.5) * dx;
        row[c * 2] = W / 2 + s * x;
        row[c * 2 + 1] = hz + s * (CAM_Y - ground(x, z, t));
      }
      var a = 0.27 * Math.pow(1 - u, 0.75) * (0.6 + 0.4 * Math.min(1, u * 5));
      if (a > 0.004) {
        ctx.strokeStyle = "rgba(" + INK + "," + a.toFixed(3) + ")";
        ctx.beginPath();
        ctx.moveTo(row[0], row[1]);
        for (var i = 1; i < cols; i++) ctx.lineTo(row[i * 2], row[i * 2 + 1]);
        if (prev) {
          for (var j = 0; j < cols; j++) {
            var px = prev[j * 2], qx = row[j * 2];
            if ((px < -40 && qx < -40) || (px > W + 40 && qx > W + 40)) continue;
            ctx.moveTo(px, prev[j * 2 + 1]);
            ctx.lineTo(qx, row[j * 2 + 1]);
          }
        }
        ctx.stroke();
      }
      prev = row;
      z *= zr;
    }
  }

  function drawMarks() {
    ctx.lineWidth = 1;
    for (var i = 0; i < MARKS.length; i++) {
      var m = MARKS[i];
      var x = Math.round(m[0] * W) + 0.5, y = Math.round(m[1] * H) + 0.5, r = m[2] ? 4.5 : 3;
      ctx.strokeStyle = m[2] ? VERM : "rgba(" + INK + ",0.55)";
      ctx.beginPath();
      ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r);
      ctx.moveTo(x + r, y - r); ctx.lineTo(x - r, y + r);
      ctx.stroke();
    }
  }

  function rot(v, ry, rx, rz) {
    var x = v[0], y = v[1], z = v[2];
    var c = Math.cos(ry), s = Math.sin(ry);
    var x1 = x * c + z * s, z1 = -x * s + z * c;
    c = Math.cos(rx); s = Math.sin(rx);
    var y2 = y * c - z1 * s, z2 = y * s + z1 * c;
    c = Math.cos(rz); s = Math.sin(rz);
    return [x1 * c - y2 * s, x1 * s + y2 * c, z2];
  }

  // A calibrated telemetry ring: two concentric circles joined by 72 ticks
  function track(cx, cy, u, r, rx, rz, spin, color, alpha) {
    var N = 120, i, a, v;
    ctx.strokeStyle = color;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = 1;
    ctx.beginPath();
    [r, r * 1.05].forEach(function (rr) {
      for (i = 0; i <= N; i++) {
        a = (i / N) * Math.PI * 2;
        v = rot([Math.cos(a) * rr, 0, Math.sin(a) * rr], 0, rx, rz);
        if (i) ctx.lineTo(cx + v[0] * u, cy + v[1] * u); else ctx.moveTo(cx + v[0] * u, cy + v[1] * u);
      }
    });
    for (i = 0; i < 72; i++) {
      a = (i / 72) * Math.PI * 2 + spin;
      v = rot([Math.cos(a) * r, 0, Math.sin(a) * r], 0, rx, rz);
      ctx.moveTo(cx + v[0] * u, cy + v[1] * u);
      v = rot([Math.cos(a) * r * 1.05, 0, Math.sin(a) * r * 1.05], 0, rx, rz);
      ctx.lineTo(cx + v[0] * u, cy + v[1] * u);
    }
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  function stepPhysics(dt, now) {
    if (dt <= 0) return;
    var activeDrag = dragging && (now - lastMoveTime < 90);
    if (!dragging) {
      var spd = Math.hypot(spinWx, spinWy);
      if (spd > 0.015) {
        prismMat = matOrtho(matMul(matRotScreen(spinWx * dt, spinWy * dt), prismMat));
        var damp = Math.exp(-dt * 1.9);
        spinWx *= damp;
        spinWy *= damp;
      } else {
        spinWx = 0;
        spinWy = 0;
      }
      if (!still.matches) {
        var idleBlend = Math.max(0, 1 - spd / 1.2);
        if (idleBlend > 0) prismMat = matOrtho(matMul(prismMat, matRotY(0.2 * idleBlend * dt)));
      }
    }

    var targetVel = dragging ? (activeDrag ? dragCouple : 0) : spinWy;
    ringVel += (targetVel - ringVel) * Math.min(1, dt * 10);
    if (Math.abs(ringVel) < 0.005 && !dragging) ringVel = 0;

    var rawTx = (dragging ? (activeDrag ? spinWx : 0) : spinWx) * 0.015;
    var rawTy = ringVel * 0.015;
    var targetTx = Math.max(-0.14, Math.min(0.14, rawTx));
    var targetTy = Math.max(-0.14, Math.min(0.14, rawTy));
    tiltX += (targetTx - tiltX) * Math.min(1, dt * 8);
    tiltY += (targetTy - tiltY) * Math.min(1, dt * 8);
    if (!dragging && Math.abs(tiltX) < 0.0008) tiltX = 0;
    if (!dragging && Math.abs(tiltY) < 0.0008) tiltY = 0;

    var baseRate = still.matches ? 0 : 1;
    var couple = Math.max(-2.4, Math.min(2.4, ringVel * 0.14));
    ringA += (0.11 * baseRate + couple) * dt;
    ringB += (-0.08 * baseRate - couple * 0.75) * dt;
    markA += (0.32 * baseRate + couple * 1.25) * dt;
  }

  function syncSpinTarget(cx, cy, ox, oy, ringR) {
    figCx = cx;
    figCy = cy;
    figR = ringR;
    if (!spinEl) return;
    var pad = ringR * 1.08;
    var left = Math.round(cx - ox - pad);
    var top = Math.round(cy - oy - pad);
    var size = Math.round(pad * 2);
    if (left !== spinLayout[0] || top !== spinLayout[1] || size !== spinLayout[2]) {
      spinLayout[0] = left;
      spinLayout[1] = top;
      spinLayout[2] = size;
      spinEl.style.left = left + "px";
      spinEl.style.top = top + "px";
      spinEl.style.width = size + "px";
      spinEl.style.height = size + "px";
    }
  }

  function drawFigure() {
    var hr = hero.getBoundingClientRect();
    var br = box.getBoundingClientRect();
    var ox = br.left - hr.left, oy = br.top - hr.top, ow = br.width, oh = br.height;
    if (ow < 40 || oh < 40) return;
    var s = Math.min(ow, oh * 1.22);
    var wide = ow > 420;

    // flat disc, upper right
    var dr = s * (wide ? 0.215 : 0.25);
    var dcx = ox + ow - dr - (wide ? ow * 0.02 : 0), dcy = oy + dr + (wide ? oh * 0.04 : 0);
    ctx.fillStyle = VERM;
    ctx.beginPath();
    ctx.arc(dcx, dcy, dr, 0, Math.PI * 2);
    ctx.fill();

    var u = s * (wide ? 0.074 : 0.083);
    var cx = ox + ow * (wide ? 0.52 : 0.36), cy = oy + oh * (wide ? 0.46 : 0.48);
    // keep the rings from running far under the hollow headline line when the two share a row
    var ringR = 4.15 * 1.05 * u;
    if (headOut && getComputedStyle(box).position === "absolute") {
      var hl = headOut.getBoundingClientRect();
      if (hl.bottom - hr.top > cy - ringR) cx = Math.min(ox + ow - ringR - 4, Math.max(cx, hl.right - hr.left + ringR * 0.62));
    }
    syncSpinTarget(cx, cy, ox, oy, ringR);

    var rxA = 1.22 + tiltX, rzA = -0.34 + tiltY;
    var rxB = 1.05 - tiltX * 0.7, rzB = 0.42 + tiltY * 0.8;
    track(cx, cy, u, 3.55, rxA, rzA, ringA, VERM, 0.95);
    track(cx, cy, u, 4.15, rxB, rzB, ringB, "rgb(" + INK + ")", 0.85);

    // marker riding the ink ring
    var mv = rot([Math.cos(markA) * 4.25, 0, Math.sin(markA) * 4.25], 0, rxB, rzB);
    ctx.fillStyle = "rgb(" + INK + ")";
    ctx.beginPath();
    ctx.arc(cx + mv[0] * u, cy + mv[1] * u, wide ? 5 : 3.5, 0, Math.PI * 2);
    ctx.fill();

    // commit prism: interactive trackball orientation + gentle idle yaw
    var pts = PRISM.P.map(function (v) {
      var q = matVec(prismMat, v);
      var k = 1 + q[2] * 0.03;
      return [cx + q[0] * u * k, cy - q[1] * u * k, q[2]];
    });
    ctx.strokeStyle = "rgb(" + INK + ")";
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    [[PRISM.E, wide ? 1 : 0.8], [PRISM.B, wide ? 1.7 : 1.25]].forEach(function (set) {
      ctx.lineWidth = set[1];
      ctx.beginPath();
      for (var i = 0; i < set[0].length; i++) {
        var a = pts[set[0][i][0]], b = pts[set[0][i][1]];
        ctx.moveTo(a[0], a[1]);
        ctx.lineTo(b[0], b[1]);
      }
      ctx.stroke();
    });
    // commit nodes on the line: back-to-front so nearer nodes stay crisp while tumbling
    ctx.lineWidth = wide ? 1.7 : 1.25;
    var nodes = PRISM.N.map(function (n) {
      return { p: pts[n[0]], solid: !!n[1] };
    }).sort(function (a, b) { return a.p[2] - b.p[2]; });
    nodes.forEach(function (n) {
      ctx.fillStyle = n.solid ? (dragging ? VERM : "rgb(" + INK + ")") : PAPER;
      ctx.beginPath();
      ctx.arc(n.p[0], n.p[1], u * 0.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    });
  }

  function frame(now) {
    var dt = prevNow ? Math.min(Math.max((now - prevNow) / 1000, 0), 0.05) : 0;
    prevNow = now;
    stepPhysics(dt, now);
    var t = still.matches ? 14 : (now - t0) / 1000 + 14;
    ctx.clearRect(0, 0, W, H);
    drawMesh(t);
    drawMarks();
    drawFigure();
  }

  function loop(now) {
    raf = 0;
    if (!onScreen || document.hidden) { prevNow = 0; return; }
    if (still.matches && !isSpinActive()) { prevNow = 0; return; }
    if (isSpinActive() || now - last >= 32) {
      last = now;
      frame(now);
    }
    if (!still.matches || isSpinActive()) raf = requestAnimationFrame(loop);
  }

  function start() {
    if (!raf && onScreen && !document.hidden && (!still.matches || isSpinActive())) {
      prevNow = 0;
      raf = requestAnimationFrame(loop);
    }
  }

  if (spinEl) {
    // Prevent iOS Safari scroll hijack when thumb grabs the cube inside the ring.
    spinEl.addEventListener("touchstart", function (e) {
      if (e.touches && e.touches.length === 1) e.preventDefault();
    }, { passive: false });

    spinEl.addEventListener("pointerdown", function (e) {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      if (dragging) return;
      dragging = true;
      activePointerId = e.pointerId;
      lastX = e.clientX;
      lastY = e.clientY;
      dragStartTime = performance.now();
      lastMoveTime = dragStartTime;
      dragMoved = 0;
      spinWx = 0;
      spinWy = 0;
      dragCouple = 0;
      spinEl.classList.add("is-grabbing");
      if (spinEl.setPointerCapture) {
        try { spinEl.setPointerCapture(e.pointerId); } catch (err) {}
      }
      frame(dragStartTime);
      start();
    });

    spinEl.addEventListener("pointermove", function (e) {
      if (!dragging || e.pointerId !== activePointerId) return;
      var now = performance.now();
      var dx = e.clientX - lastX;
      var dy = e.clientY - lastY;
      if (!dx && !dy) return;
      dragMoved += Math.hypot(dx, dy);
      var sens = 1.85 / Math.max(figR, 52);
      var ax = dy * sens;
      var ay = dx * sens;
      prismMat = matOrtho(matMul(matRotScreen(ax, ay), prismMat));
      var dtMove = Math.max((now - lastMoveTime) / 1000, 0.004);
      if (dtMove < 0.12) {
        var instWx = ax / dtMove;
        var instWy = ay / dtMove;
        var spd = Math.hypot(instWx, instWy);
        if (spd > 18) { instWx *= 18 / spd; instWy *= 18 / spd; }
        spinWx = spinWx * 0.42 + instWx * 0.58;
        spinWy = spinWy * 0.42 + instWy * 0.58;
        dragCouple = Math.max(-14, Math.min(14, spinWy));
      } else {
        spinWx = 0;
        spinWy = 0;
        dragCouple = 0;
      }
      lastX = e.clientX;
      lastY = e.clientY;
      lastMoveTime = now;
      if (still.matches) frame(now);
      else start();
    });

    var endDrag = function (e) {
      if (!dragging || e.pointerId !== activePointerId) return;
      var now = performance.now();
      dragging = false;
      activePointerId = null;
      dragCouple = 0;
      spinEl.classList.remove("is-grabbing");
      if (spinEl.releasePointerCapture) {
        try { spinEl.releasePointerCapture(e.pointerId); } catch (err) {}
      }
      if (still.matches) {
        spinWx = 0;
        spinWy = 0;
        if (dragMoved < 6 && e.type === "pointerup") {
          prismMat = matOrtho(matMul(matRotScreen(0.18, 0.48), prismMat));
        }
        frame(now);
        return;
      }
      if (now - lastMoveTime > 90) {
        spinWx = 0;
        spinWy = 0;
      } else if (dragMoved < 6 && now - dragStartTime < 260 && e.type === "pointerup") {
        // Quick tap gives the cube a playful spin impulse.
        var hr = hero.getBoundingClientRect();
        var relX = (e.clientX - (hr.left + figCx)) / Math.max(figR, 40);
        var relY = (e.clientY - (hr.top + figCy)) / Math.max(figR, 40);
        spinWy = (relX < -0.15 ? -1 : 1) * 5.8;
        spinWx = -relY * 2.4 + 0.9;
      }
      start();
    };

    spinEl.addEventListener("pointerup", endDrag);
    spinEl.addEventListener("pointercancel", endDrag);
    spinEl.addEventListener("lostpointercapture", endDrag);

    spinEl.addEventListener("keydown", function (e) {
      var stepX = 0, stepY = 0;
      if (e.key === "ArrowLeft") stepY = -1;
      else if (e.key === "ArrowRight") stepY = 1;
      else if (e.key === "ArrowUp") stepX = -1;
      else if (e.key === "ArrowDown") stepX = 1;
      else if (e.key === " " || e.key === "Enter") { stepX = 0.25; stepY = 1; }
      else return;
      e.preventDefault();
      if (still.matches) {
        prismMat = matOrtho(matMul(matRotScreen(stepX * 0.42, stepY * 0.42), prismMat));
        frame(performance.now());
      } else {
        spinWx = Math.max(-16, Math.min(16, spinWx + stepX * 5.2));
        spinWy = Math.max(-16, Math.min(16, spinWy + stepY * 5.2));
        start();
      }
    });
  }

  function resize() {
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = hero.clientWidth;
    H = hero.clientHeight;
    cv.width = Math.round(W * dpr);
    cv.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    frame(performance.now());
  }

  t0 = performance.now();
  resize();
  if ("ResizeObserver" in window) new ResizeObserver(resize).observe(hero);
  else window.addEventListener("resize", resize);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      onScreen = entries[0].isIntersecting;
      if (!onScreen) prevNow = 0;
      start();
    }).observe(hero);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) prevNow = 0;
    start();
  });
  if (still.addEventListener) still.addEventListener("change", function () { frame(performance.now()); start(); });
  start();
})();
