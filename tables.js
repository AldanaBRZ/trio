// Home and Research share the same study rows and personal decisions.
// All study content, including worker names and questions, goes into text nodes.
const trioTables = (() => {
  const node = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  };
  const time = t => {
    const date = new Date(t * 1000), now = new Date();
    return date.toLocaleString("en-GB", {hour:"2-digit", minute:"2-digit",
      ...(date.toDateString() === now.toDateString() ? {} : {day:"numeric", month:"short"}),
      year:date.getFullYear() === now.getFullYear() ? undefined : "numeric"});
  };
  const label = (element, text) => { element.setAttribute("aria-label", text); return element; };
  const note = text => node("small", text);
  const mark = (text, tone) => node("span", text, "tag " + tone);
  function endText(e, subject = "This round") {
    if (Array.isArray(e)) e = {about:e[0], slow:e[1], over:e[1] * 1000 < Date.now() + 90000};
    const [a, b] = e.late || [e.about, e.slow];
    if (e.over && !e.late || a && !b && a * 1000 < Date.now()) return subject + " is taking longer than expected.";
    if (!a) return e.none || "No end time yet.";
    const clock = t => time(Math.ceil(t / 300) * 300);
    const first = clock(a), last = clock(b || a);
    return subject + (e.over ? " ends later than expected, now at about " : " ends at about ") +
      first + (first === last ? "" : " to " + last) + ".";
  }

  // Leave identical rows in place. If a count changes, keep the folds and focus.
  function render(box, data, build) {
    const key = JSON.stringify(data);
    if (box.lastView === key) return;
    const active = box.contains(document.activeElement) && document.activeElement.dataset.focus;
    const opened = new Set([...box.querySelectorAll("details[open]")].map(e => e.dataset.fold));
    const nodes = build();
    box.replaceChildren(...nodes);
    box.lastView = key;
    for (const e of box.querySelectorAll("details")) e.open = opened.has(e.dataset.fold);
    if (active) [...box.querySelectorAll("[data-focus]")].find(e => e.dataset.focus === active)?.focus({preventScroll:true});
  }
  function fold(key, title, ...items) {
    const details = node("details"), summary = node("summary", title);
    details.dataset.fold = summary.dataset.focus = key;
    details.append(summary, ...items);
    return details;
  }
  function table(name, heads, rows, cls) {
    const t = label(node("table", null, "overviewTable " + cls), name);
    t.setAttribute("role", "table");
    const tr = cells => {
      const row = node("tr");
      row.setAttribute("role", "row");
      row.append(...cells);
      return row;
    };
    const head = node("thead"), body = node("tbody");
    head.append(tr(heads.map(text => {
      const th = node("th", text);
      th.scope = "col"; th.setAttribute("role", "columnheader");
      return th;
    })));
    for (const cells of rows) body.append(tr(cells.map((children, i) => {
      const cell = node(i ? "td" : "th");
      cell.setAttribute("role", i ? "cell" : "rowheader");
      if (!i) cell.scope = "row";
      else if (heads[i] !== "Action") {
        const heading = node("span", heads[i], "cellHeading");
        heading.setAttribute("aria-hidden", "true");
        cell.append(heading);
      }
      cell.append(...children.filter(Boolean));
      return cell;
    })));
    t.append(head, body);
    return t;
  }
  const sources = {test:"Test result · not checked by a round", beside:"Work beside the rounds · not checked by a round",
                   reading:"From other people’s papers"};
  const state = r => {
    if (r.missing) return ["Unavailable", "idle", 5];
    if (r.run?.wait) return ["No recent progress", "waiting", 1];
    if (r.unfinished) return ["Interrupted", "waiting", 4];
    if (r.next === "test running") return ["Test running", "working", 1];
    if (r.beside || ["round running","clean-up running","clean-up stopping"].includes(r.next)) return ["Working now", "working", 2];
    if (r.next === "starts by itself") return ["Starts by itself", "auto", 3];
    if (r.next === "approved") return ["Approved", "auto", 3];
    if (r.next === "waits for the person") return ["Waits for you", "waiting", 4];
    if (r.resting) return ["Resting", "idle", 5];
    if (r.pause_label) return [r.pause_label, "idle", 5];
    if (r.next === "planned") return ["Planned", "idle", 5];
    return ["Nothing planned", "idle", 5];
  };
  const capital = text => text.replace(/(^|\.\s+)(\p{Ll})/gu, (_, gap, letter) => gap + letter.toUpperCase());
  const meanings = {done:"Done", now:"In progress", again:"Needs another try", ready:"Waits for your yes", later:"Later"};
  const symbols = {done:"✓", now:"●", ready:"?", again:"!", later:""};
  function key(matrix = false) {
    const list = node("div", null, "farKey");
    for (const [state, words] of Object.entries(meanings)) {
      const item = node("span");
      item.append(matrix ? node("i", symbols[state], "mapStep " + state) : node("i", null, "far-" + state), words);
      list.append(item);
    }
    return list;
  }
  function distance(row) {
    const far = row.how_far;
    if (!far || row.missing) return [note("Steps unavailable.")];
    const {steps, done} = far, next = steps[done];
    const lines = steps.map((s, i) => `Step ${i+1}, ${s.name}: ${s.label === "Yes" ? "Done" : s.label}`);
    const bars = label(node("div", null, "farBars" + (row.resting || row.ended ? " farQuiet" : "")), lines.join(". "));
    bars.setAttribute("role", "img");
    steps.forEach((s, i) => {
      const bar = node("i", null, "far-" + s.state);
      bar.title = [lines[i], s.set].filter(Boolean).join(" · ");
      bars.append(bar);
    });
    const cells = [bars, node("strong", done + " of 6 done")];
    if (next) {
      const what = next.label === "Being planned" ? "is being planned" : next.label.toLowerCase();
      cells.push(note(`Step ${done+1}, ${next.name.toLowerCase()}: ${what}`));
      if (next.state === "again" && next.why) cells.push(note(next.why));
      // When a study goes back, later work can still be done or waiting.
      steps.forEach((s, i) => {
        if (i > done && s.state !== "later") cells.push(note(lines[i]));
      });
    }
    return cells;
  }
  function studies(box, data, open, send) {
    const replies = box.replies ||= new Map();
    render(box, [data.studies, data.warnings], () => {
      const rows = [...data.studies], rank = r => r.main ? 0 : state(r)[2];
      rows.sort((a,b) => rank(a) - rank(b));
      const group = (name, list) => table(name, ["Study", "How far", "What we know so far", "What happens next", "Action"], list.map(r => {
        const b = label(node("button", "Open", "go"), "Open " + r.name);
        b.dataset.focus = r.id; b.onclick = () => open(r);
        const start = r.start && node("button", "Start when ready", "go");
        if (start) {
          label(start, "Start the approved test for " + r.name + " when ready");
          start.dataset.focus = r.id + "/start";
          start.onclick = async () => {
            const {id, request, cpu} = r.start;
            if (!confirm(r.name + " · " + r.detail + "\nStart this approved test when the " +
                         (cpu ? "processor" : "graphics card") + " is ready?")) return;
            start.disabled = true;
            try { await send({do:"approve", study:r.id, id, request, saved:true}); }
            finally { start.disabled = false; }
          };
        }
        const [title, tone] = state(r);
        const detail = r.beside ? [r.detail, r.beside].filter(Boolean).join(" · ") :
          r.detail || "No next step is recorded.";
        const question = note(r.question); question.className = "studyQuestion"; question.title = r.question;
        const answer = r.answer !== "none" && node("strong", capital(r.answer) + (/[.!?]$/.test(r.answer) ? " " : ". "));
        const sentence = node("span", capital(r.sentence));
        if (r.source) sentence.title = r.source;
        // Keep drafts across changes to the other rows, just as in Needs you.
        let local = replies.get(r.id);
        if (r.local_questions?.length || local) {
          if (!local) replies.set(r.id, local = node("div", null, "decisions"));
          questions(local, (r.local_questions || []).map(q => ({...q, id:r.id, name:r.name})), send);
        }
        return [
          [node("b", r.name), r.main && mark("main", "priority"),
           r.paused && r.pause_label !== title && mark(r.pause_label || "Paused", "idle"), question,
           r.auto_tests && !r.ended && note("Automatic tests can run without asking you.")],
          distance(r),
          [answer, sentence, /^can't tell\b/i.test(r.answer) && note("The evidence leaves the question open."),
           !r.answer_recounted && sources[r.basis] && note(sources[r.basis]), r.check && note(r.check)],
          [r.ended ? note(detail) : mark(title, tone), !r.ended && note(detail), start, ...(r.tests || []).map(note), local], [b]
        ];
      }), "studyTable");
      const out = data.warnings.map(x => node("p", x, "bad"));
      const active = rows.filter(r => !r.ended && !r.resting);
      out.push(active.length ? group("Studies", active) : note("No active studies."));
      if (rows.length) out.push(key());
      for (const [name, list] of [["Resting studies", rows.filter(r => r.resting && !r.ended)],
                                  ["Ended studies", rows.filter(r => r.ended)]]) {
        const names = list.map(r => r.name).join(", ");
        const n = list.reduce((sum, r) => sum + (r.resting && !r.ended ? r.questions || 0 : 0), 0);
        const count = n ? " · " + n + (n === 1 ? " question" : " questions") + ", no hurry" : "";
        out.push(fold(name, name + " (" + list.length + ")" + (names ? " · " + names : "") + count,
                      list.length ? group(name, list) : note("None.")));
      }
      return out;
    });
  }

  const workers = {card:"Graphics card", gpt:"GPT", gemini:"Gemini", claude:"Claude", studio:"Studio", trio:"Trio itself"};
  const keepStep = text => String(text || "").replace(/\b(step)[ \t\n\r]+(\d+)[ \t\n\r]+(of)[ \t\n\r]+(\d+)\b/gi, "$1\u00a0$2\u00a0$3\u00a0$4");
  function queue(box, data, limits) {
    const low = Object.fromEntries(limits.map(a => [a.ai, a.rows.filter(x => x.low).map(x => x.name)]));
    const saved = {};
    for (const a of limits) {
      const week = a.rows.find(x => x.name === "Week");
      if (week && a.keep > 0 && week.left <= a.keep && !a.exceptions?.some(e => e.row === "Week"))
        saved[a.ai] = "Saves its week" + (week.resets ? " until " + (typeof week.resets === "string" ? week.resets : time(week.resets)) : "") + ", " + week.left + "% left";
    }
    const ends = data.queue.flatMap(w => w.now.map(x => x.round_end || x.clean_end).filter(Boolean).map(e => endText(e)));
    render(box, [data.queue, low, saved, ends, new Date().toDateString()], () => {
      const names = new Map();
      for (const w of data.queue) for (const x of [...w.now,...w.then,...w.ask,...w.other]) names.set(x.id, x.what);
      function task(x) {
        const block = node("div", null, "taskLine"), lines = [];
        block.append(node("b", x.name), " · ", keepStep(x.what));
        if (x.state === "running") {
          const end = x.until ? (x.capped ? "time limit " : "until about ") + time(x.until) : "end not known";
          const since = x.from ? "Since " + time(x.from) : "Start not recorded";
          lines.push(since + (x.round_end ? ". " + endText(x.round_end) : x.clean_end ?
            ". " + endText(x.clean_end, "This clean-up") : ", " + end));
          if (x.progress && x.progress.total > 0 && Number.isFinite(x.progress.done) && x.progress.done >= 0 && x.progress.done <= x.progress.total) {
            const p = x.progress, bar = label(node("progress"), x.what + " · " + x.name);
            const amount = p.timed ? p.done + "% of " + (x.capped ? "time limit" : "estimated time") + " used"
              : p.unit === "percent" ? p.done + "%" : (p.done + " of " + p.total + " " + p.unit).trimEnd() + (p.share == null ? "" : ` (${p.share}%)`);
            bar.max = p.share == null ? p.total : 100; bar.value = p.share ?? p.done;
            bar.setAttribute("aria-valuetext", amount);
            block.append(bar);
            if (!x.round_end || p.unit !== "steps") lines.push(amount);
          }
        } else if (["done","failed","stopped"].includes(x.state)) {
          lines.push(x.state + (x.until ? " · " + time(x.until) : ""));
        } else {
          if (x.approved) lines.push(x.approved);
          const automatic = x.state === "automatic" && x.order == null;
          if (automatic && !x.approved) lines.push("Starts by itself");
          if (x.state === "needs yes") lines.push("Waits for you");
          if (x.when) lines.push(x.when);
          if (x.follows) lines.push("After " + x.follows);
          if (x.after) lines.push("After " + (names.get(x.after) || "the preceding work"));
          if (x.from) lines.push((automatic ? "Earliest expected start " : "From ") + time(x.from));
          if (x.duration && x.order == null) lines.push(x.duration);
        }
        if (x.wait && !x.other) lines.push(x.wait);
        if (lines.length) block.append(note(lines.join(" · ")));
        return block;
      }
      return [table("The queue", ["Worker", "Now", "Then"], data.queue.map(w => {
        const who = [node("b", workers[w.who])], now = w.now.map(task), then = [];
        const items = [...w.then, ...w.ask, ...w.other.filter(x => ["overdue","blocked","unknown"].includes(x.state))]
          .sort((a,b) => (a.order ?? -1) - (b.order ?? -1));
        if (low[w.who]?.length) who.push(note("At its limit · " + low[w.who].join(", ")));
        for (const x of w.rests || []) who.push(note(x.name + " waits until " + time(x.until)));
        if (!now.length) now.push(note(w.wait || w.use || saved[w.who] || (w.who === "card" ? "Can't be read now" : "Nothing right now.")));
        then.push(items.length ? task(items[0]) : note("Nothing planned"));
        if (items.length > 1) then.push(fold(w.who + "then", (items.length - 1) + " more after that", ...items.slice(1).map(task)));
        const past = w.other.filter(x => ["done","failed","stopped"].includes(x.state));
        if (past.length) then.push(fold(w.who + "other", "Past work (" + past.length + ")", ...past.map(task)));
        return [who, now, then];
      }), "workTable")];
    });
  }

  // Keep the actual input, including its cursor and selection, while other requests change.
  function questions(box, rows, send) {
    const old = new Map([...box.children].map(e => [e.dataset.key, e]));
    const wanted = new Set();
    for (const q of rows) {
      const id = q.at || q.id, name = q.who || q.name, key = JSON.stringify([id, q.fault, q.seen]);
      wanted.add(key);
      let item = old.get(key);
      if (!item) {
        item = fold(key, name + " · " + q.text);
        item.dataset.key = key; item.open = !q.later;
        const form = node("form"), input = label(node("textarea"), name + " · " + q.text);
        input.dataset.focus = key + "/answer";
        const draft = trioDraft("fault", key);
        draft.bind(input);
        input.required = true; input.maxLength = 2000; input.rows = 2;
        const save = label(node("button", "Save answer", q.local ? "" : "main"), "Save answer for " + name + " · " + q.text);
        const later = label(node("button", "Later"), "Later · " + name + " · " + q.text);
        later.type = "button";
        const reply = async defer => {
          if (save.disabled) return;
          if (!defer && !input.value.trim()) { input.focus(); return; }
          save.disabled = later.disabled = true;
          try {
            const text = defer ? "" : input.value;
            const ok = await send({do:defer ? "later-fault" : "answer-fault", study:id, fault:q.fault,
                                   seen:q.seen, text});
            if (ok && defer) { item.open = false; item.firstChild.focus(); }
            if (ok && !defer) { draft.clear(text); item.remove(); }
          } finally { save.disabled = later.disabled = false; }
        };
        form.onsubmit = e => { e.preventDefault(); reply(false); };
        later.onclick = () => reply(true);
        if (q.recommend) form.append(node("p", "Recommendation: " + q.recommend, "recommend"));
        form.append(input, save, later, note("Saved with the fault. No message is sent and no work starts."));
        item.append(form); box.append(item);
      }
      const title = (q.later ? "Later · " : "") + name + " · " + q.text;
      if (item.firstChild.textContent !== title) item.firstChild.textContent = title;
    }
    for (const [key, item] of old) if (!wanted.has(key)) item.remove();
    box.hidden = !rows.length;
  }
  // Keep the tag only once the page has used the answer. A save during a read
  // makes that read obsolete, even if its response arrives after the save.
  function updates(path, key) {
    let tag = "", revision = 0, pending, controller;
    async function read(draw, signal) {
      for (;;) {
        const before = revision, headers = {"X-Trio-Key": key};
        if (tag) headers["If-None-Match"] = tag;
        try {
          const r = await fetch(path + "?poll=1", {headers, signal});
          if (signal.aborted) return false;
          if (before !== revision) continue;
          if (r.status === 304) return false;
          const data = await r.json();
          if (signal.aborted) return false;
          if (before !== revision) continue;
          if (!r.ok) throw Object.assign(Error(data.error), {code: r.status});
          const next = r.headers.get("ETag");
          draw(data, next);
          tag = next;
          return true;
        } catch (e) {
          if (signal.aborted) return false;
          if (before !== revision) continue;
          tag = "";
          throw e;
        }
      }
    }
    return {
      reset() { tag = ""; revision++; },
      cancel() { if (pending) { controller.abort(); return true; } },
      read(draw) {
        if (!pending) {
          controller = new AbortController();
          pending = read(draw, controller.signal).finally(() => pending = null);
        }
        return pending;
      }
    };
  }

  // These are projections of the same snapshot as the full tables below.
  // Never estimate research progress from the number of rounds or from a clock.
  function evidence(box, data, open) {
    const rows = data.studies.filter(r => !r.ended && !r.resting);
    const selected = rows.find(r => r.id === box.selected) || rows.find(r => r.main) || rows[0];
    const headings = rows.find(r => r.how_far?.steps.length === 6)?.how_far.steps || [];
    const expanded = !!box.expanded;
    render(box, [rows, selected?.id, expanded], () => {
      if (!selected) return [note("No active studies. Start with a new study or open the resting and ended studies below.")];
      const list = node("div", null, "stageMap"), side = node("div", null, "evidenceCard");
      const head = node("div", null, "mapLine mapHead");
      head.append(node("span", "Study"), ...headings.map(s => node("span", s.name)));
      list.append(head);
      const visible = expanded ? rows : rows.slice(0, 6);
      if (!visible.includes(selected)) visible[visible.length - 1] = selected;
      for (const r of visible) {
        const button = node("button", null, "mapLine"), info = node("span");
        const [title, tone] = state(r);
        info.append(node("b", r.name), mark(title, tone));
        if (r.paused && title !== (r.pause_label || "Paused")) info.append(note(r.pause_label || "Paused"));
        button.append(info);
        button.type = "button";
        button.dataset.focus = r.id;
        button.setAttribute("aria-pressed", r === selected);
        button.setAttribute("aria-controls", "selectedStudy");
        if (!r.how_far || r.missing) button.append(note("Steps unavailable"));
        else r.how_far.steps.forEach((s, i) => {
          const text = `${i+1}. ${s.name} · ${s.label === "Yes" ? "Done" : s.label}`;
          const cell = label(node("span", symbols[s.state] || "", "mapStep " + s.state), text);
          cell.title = text;
          button.append(cell);
        });
        button.onclick = () => {
          box.selected = r.id;
          evidence(box, data, open);
          if (matchMedia("(max-width: 956px)").matches)
            box.querySelector(".evidenceCard").scrollIntoView({block:"nearest"});
        };
        list.append(button);
      }
      if (rows.length > 6) {
        const b = node("button", expanded ? "Show fewer" : "Show all " + rows.length + " studies", "quiet");
        b.dataset.focus = "expand-studies";
        b.setAttribute("aria-expanded", expanded);
        b.onclick = () => { box.expanded = !expanded; evidence(box, data, open); };
        list.append(b);
      }
      const r = selected;
      side.id = "selectedStudy";
      side.setAttribute("aria-live", "polite");
      side.append(node("p", "Selected study", "label"), node("h3", r.name), note(r.question));
      if (r.how_far && !r.missing) {
        const f = r.how_far, step = f.steps[f.done];
        side.append(node("b", `${f.done} of 6 done`));
        if (step) side.append(node("p", `${step.name} · ${step.label}`), note(step.why || ""));
      }
      if (!r.missing) {
        const run = r.run, p = run?.progress;
        if (p && !p.timed) {
          const label = p.unit === "percent" ? p.done + "%" : [p.done, "of", p.total, p.unit].join(" ").trim();
          side.append(node("strong", label));
        }
        if (run?.until && !run.wait && run.until > Date.now()/1000)
          side.append(note((run.capped ? "Time limit " : "Est. finish ") + time(run.until)));
        side.append(node("p", "What we know so far", "label"));
        if (r.answer && r.answer !== "none") side.append(node("strong", capital(r.answer)));
        side.append(node("p", r.sentence));
        for (const text of [!r.answer_recounted && sources[r.basis], r.check, r.source])
          if (text) side.append(note(text));
        const b = node("button", "Open study →", "main");
        b.dataset.focus = "study/" + r.id;
        b.onclick = () => open(r);
        side.append(b);
      }
      if (r.detail) side.append(note(r.detail));
      return [list, side];
    });
  }

  function activity(box, data, limits) {
    const now = Math.floor(Date.now() / 60000) * 60;
    const start = now - 3600, end = now + 5400;
    const position = t => Math.max(0, Math.min(100, (t - start) / (end - start) * 100));
    render(box, [data.queue, limits, now], () => {
      const out = [], head = node("div", null, "lane axis"), ticks = node("div", null, "ticks");
      for (let t = start; t <= end; t += 1800) {
        const clock = new Date(t * 1000).toLocaleTimeString("en-GB", {hour:"2-digit", minute:"2-digit"});
        ticks.append(node("span", t === now ? "Now · " + clock : clock));
      }
      head.append(note("Resource"), ticks, note("Next change"));
      out.push(head);
      for (const w of data.queue) {
        const future = [...w.then, ...w.ask, ...w.other.filter(x => ["overdue","blocked","unknown"].includes(x.state))]
          .sort((a,b) => (a.order ?? -1) - (b.order ?? -1));
        const limit = limits.find(l => l.ai === w.who)?.rows
          .filter(x => x.resets > now).sort((a,b) => a.resets - b.resets)[0];
        for (const x of w.now.length ? w.now : [null]) {
          const lane = node("div", null, "lane"), info = node("div"), track = node("div", null, "timeTrack"), next = node("div");
          info.append(node("b", workers[w.who] || w.who));
          const status = node("span", null, "timeTask");
          track.append(status);
          if (x) {
            info.append(note(x.name));
            const p = x.progress;
            status.textContent = p && !p.timed && p.unit !== "steps" ?
              (p.unit === "percent" ? p.done + "%" : [p.done, "of", p.total, p.unit].join(" ").trim()) : keepStep(x.what);
            status.title = x.what;
            if (x.from && x.from < now) {
              const past = node("i", null, "elapsed");
              past.style.left = position(x.from) + "%";
              past.style.width = (40 - position(x.from)) + "%";
              track.append(past);
              info.append(note("Since " + time(x.from)));
            }
            if (x.until && x.until > now) {
              const futureBar = node("i", null, x.capped ? "cutoff" : "expected");
              futureBar.style.width = (position(x.until) - 40) + "%";
              track.append(futureBar);
            }
            const finish = x.round_end ? endText(x.round_end) : x.clean_end ? endText(x.clean_end, "This clean-up") :
              x.until && x.until > now ? (x.capped ? "Time limit " : "Est. finish ") + time(x.until) : "End unknown";
            next.append(node("b", x.wait || finish));
          } else {
            const low = limits.find(l => l.ai === w.who)?.rows.filter(r => r.low).map(r => r.name);
            status.textContent = w.wait || w.use || (w.allOff ? "Turned off" : low?.length ? "At its limit · " + low.join(", ") :
              w.who === "card" ? "No reading" : "No running task");
          }
          const first = future[0];
          if (!x && w.rests?.length)
            next.append(note(w.rests[0].name + " waits until " + time(w.rests[0].until)));
          if (first) next.append(note((first.state === "needs yes" ? "Needs approval · " :
            w.then.includes(first) ? "Next · " : "Waiting · ") +
            [first.name, first.what, first.wait || first.when].filter(Boolean).join(" · ")));
          if (limit) next.append(note(`${limit.name} resets ${time(limit.resets)}`));
          if (!x && !first && !limit && !w.rests?.length) next.append(note("Nothing scheduled"));
          lane.append(info, track, next);
          out.push(lane);
        }
      }
      return out;
    });
  }

  return {studies, queue, questions, time, endText, updates, key, activity, evidence};
})();
