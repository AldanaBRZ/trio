"""Offline checks for what the three pages say and do. No server or real studies."""
import fcntl, json, os, shutil, subprocess, sys, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import temporary
import front, trio, view

HOME, PAGE, STUDIO = [(ROOT / f).read_text() for f in ("home.html", "page.html", "studio.html")]


def part(page, start, end):
    return page[page.index(start):page.index(end, page.index(start))]


DRAFT = part((ROOT / "switcher.html").read_text(), "function trioPoll(", "const trioView")
STORAGE = """
const store=new Map(),sessionStorage={getItem:k=>store.get(k)??null,
 setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)};
const typeIn=(e,v)=>{e.value=v;e.oninput?.();},assert=require("node:assert/strict");
"""


def js(code):
    """Also run the page functions when node is available."""
    if shutil.which("node"):
        subprocess.run(["node", "-e", "(async()=>{\n" + code + "\n})()"], check=True, timeout=30)


# A few elements for the two reserve controls. The button can already have focus at click time.
RESERVE = """
const x={keep:20,usual:20,until:null,exceptions:[],ai:"gpt",name:"GPT",rows:[],rounds:null}, last={left:[x]}, same={}, document={};
const unsaved={}; let editing="", elements=[];
const named=e=>e, look=async()=>{}, el=(tag,text,cls,...kids)=>{
  const e={tag,textContent:text,cls,kids,dataset:{},setAttribute(){},reportValidity:()=>true,select(){},
    style:{},append(...xs){this.kids.push(...xs);},replaceChildren(...xs){this.kids=xs;},focus(){document.activeElement=this;}};
  elements.push(e);return e;
};
const find=tag=>elements.find(e=>e.tag===tag), $=()=>({contains:()=>true,querySelector:find});
const draw=(id,seen,make)=>{elements=[];make();};
"""


class Pages(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(temporary.directory(area="local", tests=True))
        self.enterContext(mock.patch.dict(os.environ, TRIO_HOME=str(self.root)))
        self.enterContext(mock.patch.object(trio, "readings", return_value={}))
        self.enterContext(mock.patch.object(trio, "subprocess", spec=[]))
        self.enterContext(mock.patch.object(trio, "windows", return_value=None))  # it would ask Windows for its hours
        self.h = trio.Home(None)
        self.h.limits.refresh = lambda *a: None
        self.enterContext(mock.patch.object(self.h, "read_memory", return_value={}))
        self.enterContext(mock.patch.object(trio.sidework, "unknown", return_value=[]))  # other programs of this PC
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        self.start = self.enterContext(mock.patch.object(self.h, "begin_night"))

    def study(self, name="Rain"):
        d = self.root / name
        meta = d / ".trio"
        (meta / "rounds").mkdir(parents=True)
        (meta / "config.toml").write_text(trio.CONFIG)
        (d / "BRIEF.md").write_text("Will it rain?")
        trio.write_json(meta / "state.json", dict(round=0, led={}, rest={}, jobs=[], read=0))
        trio.write_json(self.root / "studies.json", trio.studies() + [dict(name=name, path=str(d))])
        return self.h.for_path(str(d))

    def record(self, s, n, **over):
        rec = dict(round=n, lead="gpt", passed=True, summary={}, audits=[{"claude": {"verdict": "pass"}}],
                   proposals=[dict(author="gpt", reviews=[], proposal=dict(title="Count drops"))])
        f = s.meta / "rounds" / f"{n:03}.json"
        trio.write_json(f, rec | over)
        return f

    def home(self):
        studio = mock.Mock()
        studio.front.return_value = dict(needs=[], latest=[], tools=[dict(name="FFmpeg", ready=False, help="Check the folder.")])
        with mock.patch.object(self.h, "read_memory", return_value={"pc": 8, "pc_total": 16, "card": 3, "card_total": 6, "use": "Quiet, 7% busy."}):
            return self.h.front({"/api/studio": studio})

    def test_home_opens_with_one_main_study(self):
        s = self.study("Rain")
        trio.write_json(self.root / "plan.json", {"work": {"how": "one", "main": str(s.path), "on": True}})
        self.assertEqual([(x["name"], x["main"]) for x in self.home()["studies"]], [("Rain", True)])

    def front_part(self, part):
        studio = mock.Mock()
        studio.front.return_value = dict(needs=[], latest=[], tools=[dict(name="FFmpeg", ready=False, help="Check the folder.")])
        with mock.patch.object(self.h, "read_memory", return_value={"pc": 8, "pc_total": 16, "card": 3, "card_total": 6, "use": "Quiet, 7% busy."}):
            return self.h.front_part({"/api/studio": studio}, part)

    def test_home_combines_queue_limits_and_pc(self):
        now = trio.time.time()
        trio.save_limits({"gpt": dict(tried=now, failed=False, rows=[dict(name="Week", left=48, resets=now+3600)])})
        trio.write_json(self.root / "renewed.json", {"gpt": now})
        data = self.home()
        # Home asks the server only for what it shows; closed bottom drawers load on demand.
        for hidden in ("pc", "history", "faults", "release", "tables", "modes"):
            self.assertNotIn(hidden, data)
        self.assertEqual(data["now"][0]["use"], "Quiet, 7% busy.")
        pc = self.front_part("pc")["pc"]
        self.assertEqual(pc["memory"], {"pc": 8, "pc_total": 16, "card": 3, "card_total": 6})
        js("const p=" + json.dumps(pc) + """, seen=[], row=(name,text)=>seen.push(text);
""" + part(HOME, "const free = (n, total)", "if (local.length)") + """
if(seen.join()!=="8.0 of 16.0 GB free,3.0 of 6.0 GB free" || free(0)!=="0.0 GB free" ||
   free(null)!=="Could not read" || free(undefined)!=="Reading…")throw Error(seen);
""")
        self.assertTrue(any(x.get("help") == "Check the folder." for x in pc["tools"]))
        gpt = next(x for x in data["left"] if x["ai"] == "gpt")
        self.assertEqual(gpt["previous"][0]["resets"], now+3600)  # no fresh reading from the page yet
        self.assertEqual(gpt["renewed"], now)
        self.assertEqual(self.front_part("new")["release"], self.h.release)
        self.assertEqual(HOME.count("What's new"), 1)
        self.assertEqual(PAGE.count('id="hold"'), 1)

    def test_cleanup_warning_before_pause_and_switch(self):  # 63
        p = self.study()
        s = p.study()
        s.switch("claude", False)
        fault = dict(id="c1-K1", by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1})
        trio.write_json(s.meta / "clean.json", {"new": [fault]})
        now = trio.time.time()
        trio.save_limits({a: dict(tried=now, failed=False, rows=[dict(name="Week", left=v, resets=None)])
                          for a, v in (("gemini", 60), ("gpt", 80), ("claude", 10))})
        self.assertFalse(p.look(-1)["cleanup"])
        trio.write_json(self.root / "plan.json", {"work": {"on": True, "tidy": True}})
        team = "GPT repairs, Gemini checks"
        self.assertEqual(p.look(-1)["cleanup"]["pause"], team)
        s.switch("gemini", False)
        s.pause()
        def queued():
            return [x for w in self.h.tables()["queue"] for x in w["then"] if x["id"].endswith("/clean")]
        self.assertEqual(p.look(-1)["cleanup"]["switch"], {"gemini": team})
        self.assertFalse(queued())
        s.switch("gemini", True)
        clean, = queued()
        self.assertEqual((clean["state"], clean["wait"]), ("automatic", team + "."))
        self.assertEqual(p.look(-1)["cleanup"]["pause"], team)
        self.assertTrue((s.meta / "wake-gemini").exists())
        with mock.patch.object(trio.Study, "busy", return_value=True):
            self.assertFalse(p.look(-1)["cleanup"])
            self.assertFalse(queued())
        trio.write_json(s.meta / "clean.json", {"new": [fault], "pending": {fault["id"]: {"retry": {}}}})
        self.assertEqual(p.look(-1)["cleanup"]["pause"], "GPT tries the repair again")
        self.start.assert_not_called()
        self.assertIn('cleanHint("clean-" + a.name, !a.on && d.cleanup?.switch?.[a.name])', PAGE)
        self.assertIn('s.cleanup?.switch?.[a]', PAGE)
        js("""
const boxes={}, $=id=>boxes[id]??={}, put=(id,t)=>$(id).textContent=t, changed=()=>false;
""" + part(PAGE, "function cleanHint(", '$("endform").onsubmit') + """
studyState({cleanup:{pause:"GPT repairs, Gemini checks"}});
if($("holdClean").hidden || $("holdClean").textContent!=="Clean-up may start here: GPT repairs, Gemini checks.")throw Error("Warning");
studyState({paused:true,ais:[{on:true},{on:false},{on:false}]});
if($("runwhy").hidden || !$("runwhy").textContent.includes("two AIs"))throw Error("Missing round requirement");
studyState({});if(!$("holdClean").hidden || $("holdClean").textContent)throw Error("Old warning");
""")

    def one_ai(self):
        page = self.study()
        s = page.study()
        s.switch("gpt", False)
        s.switch("gemini", False)
        return page, s

    def test_only_active_rounds_need_a_second_ai(self):
        page, s = self.one_ai()
        def check(needed):
            research = self.h.look()
            for data in (self.home(), research, page.look(-1)):
                self.assertEqual(any("two AIs" in n["text"] for n in data["needs"]), needed)
            row, = research["tables"]["studies"]
            self.assertEqual(row["next"] == "waits for the person", needed)
            return row["detail"]
        s.pause()
        self.assertNotIn("two AIs", check(False))
        s.pause(False)
        trio.upnext.step(trio, s, "Wait for rain.", rests=True)
        self.assertEqual(check(False), "Wait for rain.")
        trio.upnext.step(trio, s, "")
        self.assertIn("two AIs", check(True))

    def test_paused_repair_check_names_claude_on_credit(self):
        page, s = self.one_ai()
        s.pause()
        with (s.meta / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            trio.clean.note(trio, s, "recheck", ids=["c1-K1"], lead="gpt", check=["claude"], credit=True)
            with mock.patch.object(trio, "FEED", s.meta / "feed.jsonl"):
                s.part = "Clean-up, checking GPT's work"
                s.step("recheck")
                trio.feed("trio", "claude: working")
            home, research, study = self.home(), self.h.look(), page.look(-1)
            for data in (home, research, study):
                self.assertFalse(data["needs"])
            self.assertIn("on credit", research["studies"][0]["story"]["ais"]["claude"]["does"])
            for text in (home["studies"][0]["detail"], research["tables"]["studies"][0]["detail"],
                         research["studies"][0]["now"], study["story"]["now"]):
                self.assertIn("Claude is checking the repairs on credit", text)

    def test_start_with_one_ai_needs_help_even_if_marked_resting(self):
        page, s = self.one_ai()
        trio.upnext.step(trio, s, "Wait for rain.", rests=True)
        def start(study, command, *args):
            self.assertEqual(command, "run")
            with mock.patch.object(study, "hold", lambda ready, why: trio.feed("trio", why())):
                study.team()
        with (s.meta / "lock").open("w") as lock, mock.patch.object(trio, "FEED", s.meta / "feed.jsonl"):
            fcntl.flock(lock, fcntl.LOCK_EX)
            with mock.patch.object(page, "start", start):
                page.do({"do": "run"})
            for data in (self.home(), self.h.look(), page.look(-1)):
                self.assertIn("two AIs", data["needs"][0]["text"])
            os.utime(lock.name, (time.time() + 10,) * 2)  # a later use of the study lock
            self.assertFalse(self.home()["needs"])
        self.assertFalse(page.look(-1)["needs"])

    def test_only_a_manual_clean_up_wait_asks_for_a_second_ai(self):
        page, s = self.one_ai()
        s.pause()
        with (s.meta / "lock").open("w") as lock, mock.patch.object(trio, "say"), \
                mock.patch.object(trio.clean, "able", return_value=["claude"]):
            fcntl.flock(lock, fcntl.LOCK_EX)
            for automatic in (True, False):
                with mock.patch.object(time, "sleep", side_effect=InterruptedError), self.assertRaises(InterruptedError):
                    trio.clean.place(trio, s, patient=True, kept=automatic)
                self.assertEqual(bool(page.look(-1)["needs"]), not automatic)
                self.assertEqual(self.home()["studies"][0]["next"], "starts by itself" if automatic else "waits for the person")

    def test_approval_on_home_study_and_queue(self):  # 64
        p = self.study()
        s = p.study()
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Is it wet?")]})
        j = dict(id="r1-a", script="a.sh", status="waiting", commit="made-up")
        s.state.update(round=1, jobs=[j])
        s.save()

        def check(state, label, who="card"):
            with mock.patch.object(self.h, "read_memory", return_value={"pc": 8, "pc_total": 16, "card": 3, "card_total": 6, "use": "Quiet, 7% busy."}):
                home, research, study = self.home(), self.h.look(with_card=True), p.look(-1)
            row, = research["tables"]["studies"]
            hrow, = home["studies"]
            queue = next(x for x in research["tables"]["queue"] if x["who"] == who)
            task, = queue["then"] + queue["ask"]
            self.assertEqual(task["state"], state)
            if state == "needs yes":
                self.assertEqual((row["next"], row["detail"]), ("waits for the person", "Is it wet?"))
                self.assertEqual((hrow["next"], hrow["detail"]), ("waits for the person", "Is it wet?"))
            elif state == "approved":
                self.assertEqual((row["next"], row["start"]["id"]), ("approved", j["id"]))
                self.assertEqual(hrow["next"], "approved")
                self.assertIn(label, hrow["detail"])
            else:
                self.assertEqual((row["next"], row["detail"]), ("starts by itself", task["approved"]))
                self.assertFalse(row.get("tests") or row.get("start"))
                if who == "card":
                    self.assertEqual(queue["use"], "Quiet, 7% busy. Trio's test waits until it is quiet.")
                    self.assertEqual(home["now"][0]["use"], "Quiet, 7% busy. Trio's test waits until it is quiet.")
            self.assertIn(label, study["story"]["now"])
            self.assertEqual(any(n.get("approval") for n in home["needs"]), state == "needs yes")
            job, = study["jobs"]
            if state == "automatic":
                self.assertIn("processor" if who == "trio" else "card", task["approved"])
                self.assertEqual(job["run"]["wait"], label)
            elif state == "approved":
                self.assertIn(label, task["wait"])
                self.assertIn(label, job["row"])
            else:
                self.assertFalse(job["row"])

        check("needs yes", "Waits for you")
        s.pause()
        check("needs yes", "Waits for you")
        trio.upnext.add(trio, s, j["id"], s.approval(j)["request"])
        check("approved", "Approved for the graphics card. Start in Experiments")
        trio.upnext.add(trio, s, j["id"], s.approval(j)["request"], starts="when the graphics card is free")
        look = p.look(-1)
        self.assertTrue(look["jobs"][0]["scheduled"])
        self.assertIn("when the graphics card is free", look["story"]["now"])
        self.assertFalse(any(n.get("approval") for n in self.home()["needs"]))
        with mock.patch.object(trio, "processor", return_value={"cores": 1, "bytes": 2**30}):
            check("needs yes", "Waits for you", "trio")
            trio.upnext.add(trio, s, j["id"], s.approval(j)["request"])
            check("approved", "Approved for the processor. Start in Experiments", "trio")
        trio.upnext.add(trio, s, j["id"], s.approval(j)["request"])
        j["commit"] = "changed"
        s.save()
        check("needs yes", "Waits for you")
        jobs = s.meta / "jobs"
        jobs.mkdir()
        with open(jobs / "r1-a.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for cpu in (False, True):
                trio.write_json(jobs / "r1-a.json", dict(status="waiting", at=trio.time.time(), why="Busy", cpu=cpu))
                check("automatic", "Approved, waiting for the " + ("processor" if cpu else "graphics card"),
                      "trio" if cpu else "card")

    def test_correction_before_approval(self):
        p = self.study()
        s = p.study()
        j = dict(id="r1-count", script="jobs/count.sh", status="waiting", commit="a")
        s.state.update(round=2, jobs=[j])
        s.save()
        note = "Count each drop only once."
        fix = {"verdict": "pass", "way": "fix", "way_why": note}
        run = {"verdict": "pass", "way": "run", "way_why": "Ready."}
        def check(last):
            return self.record(s, 1, audits=[{"claude": fix}, last],
                               summary={"experiments": [dict(script=j["script"], asks="Did it rain?")]})
        self.record(s, 2, audits=[{"claude": run}])
        for last in (run, {"verdict": "pass", "way_why": note, "earlier": [{"fixed": False}]}, run | {"way": "fix later"},
                     run | {"earlier": [{"fixed": True}]}, run | {"earlier": [{"fixed": 0}]}):
            check({"claude": last})
            previous = s.approval(j)["request"]
        check({"claude": run | {"earlier": [{"fixed": False, "why": note}]}})
        self.assertEqual(s.held(j), note)
        check({"claude": fix, "gemini": run})
        trio.write_json(s.meta / "asks.json", {"after": 2, "read": 0, "job": j["id"]})
        self.assertFalse(s.stuck())
        self.assertIn(note, s.test_repairs())
        self.assertFalse(s.ready_jobs())
        self.assertNotIn("Waits for you", p.look(-1)["story"]["now"])
        self.assertFalse(p.card(self.h.listed()[0])["tests"])
        self.assertFalse(self.h.look()["needs"])
        home = self.home()
        self.assertFalse(home["needs"])
        self.assertFalse(any(w["ask"] for w in self.h.look()["tables"]["queue"]))
        self.assertNotEqual(home["studies"][0]["next"], "waits for the person")
        held, = p.look(-1)["jobs"]
        self.assertEqual((held["hold"], held["decision"]), (note, None))
        review = dict(do="review-job", id=j["id"], request=held["request"])
        self.assertRaises(ValueError, trio.upnext.add, trio, s, j["id"], previous)
        self.assertRaises(SystemExit, s.run_job, j, previous)
        s.cfg["jobs"]["run"] = "auto"
        with mock.patch.object(trio, "subprocess") as proc:
            s.between_rounds()
            self.assertRaises(ValueError, p.do, review | {"do": "approve"})
            self.assertRaises(ValueError, p.do, review | {"request": previous})
            p.do(review)
            self.assertRaises(ValueError, p.do, review)
            opened, = p.look(-1)["jobs"]
            self.assertNotEqual(opened["request"], held["request"])
            self.assertTrue(opened["decision"])
            self.assertFalse(s.auto_tests(j))
            s.between_rounds()
            for stamp in (None, previous, held["request"]):
                self.assertRaises(ValueError, p.do, dict(do="approve", id=j["id"], request=stamp))
            proc.Popen.assert_not_called()
            approve = dict(do="approve", id=j["id"], request=opened["request"])
            check({"claude": fix | {"way_why": "Use both trays."}})
            self.assertRaises(ValueError, p.do, approve)
            proc.Popen.assert_not_called()
            changed, = p.look(-1)["jobs"]
            p.do(review | {"request": changed["request"]})
            p.do(approve | {"request": p.look(-1)["jobs"][0]["request"]})
            proc.Popen.assert_called_once()
        button = part(PAGE, 'if (j.hold && !j.decision)', 'const b = el("button"')
        self.assertIn('"Run it anyway"', button)
        self.assertIn('do: "review-job"', button)
        self.assertNotIn('do: "approve"', button)
        self.assertIn('el("p", j.hold)', button)

    def held_test(self, missing=False):
        p = self.study()
        s = p.study()
        j = dict(id="r1-count", script="jobs/count.sh", status="waiting", commit="a")
        s.state.update(round=1, jobs=[j])
        s.save()
        self.record(s, 1, rules=2, summary={"experiments": [] if missing else [{"script": j["script"]}]},
                    audits=[{"claude": dict(verdict="pass", way="fix", way_why="Check the count."),
                             "gpt": dict(verdict="pass", way="run", way_why="Ready.")}])
        return p, s, j

    def check_held(self, p, s):
        self.assertIn("Check the count.", s.test_repairs())
        self.assertFalse(s.ready_jobs())
        self.assertFalse(p.card(self.h.listed()[0])["tests"])
        for data in (self.home(), self.h.look(), p.look(-1)):
            self.assertFalse(any(x.get("approval") for x in data["needs"]))
        self.assertFalse(any(w["ask"] for w in self.h.tables()["queue"]))

    def test_open_review_keeps_hold_and_can_be_undone(self):
        p, s, j = self.held_test()
        review = dict(do="review-job", id=j["id"], request=s.preview(j)["request"])
        p.do(review)
        opened, = p.look(-1)["jobs"]
        self.assertTrue(opened["decision"])
        self.check_held(p, s)
        undo = dict(do="undo-review", id=j["id"], request=opened["request"])
        p.do(undo)
        closed, = p.look(-1)["jobs"]
        self.assertEqual((closed["hold"], closed["decision"]), ("Check the count.", None))
        self.assertRaises(ValueError, p.do, undo | {"do": "approve"})
        p.do(review)
        self.assertRaises(ValueError, p.do, undo)
        self.assertRaises(ValueError, p.do, undo | {"do": "approve"})
        new = s.preview(j)["request"]
        trio.upnext.add(trio, s, j["id"], new)
        self.assertRaises(ValueError, p.do, undo | {"request": new})
        self.assertNotIn("First task", s.test_repairs())
        self.assertTrue(p.look(-1)["jobs"][0]["row"])
        trio.upnext.drop(trio, s, j["id"])
        self.check_held(p, s)
        self.assertIn('do: "undo-review"', PAGE)
        self.assertIn("on hold until you approve", PAGE)
        js(DRAFT + STORAGE + """
let sent, title, why;
const study="rain";
const Node=class {}, boxes={}, $=id=>boxes[id]??={replaceChildren(...kids){this.children=kids;}},
 el=(tag,text,cls,...kids)=>tag==="textarea"?(why={tag}):({tag,text,kids,append(...xs){kids.push(...xs)}}), stopper=text=>el("button",text),
 born=()=>{}, act=q=>sent=q, changed=()=>true, put=(_,text)=>title=text,
 button=(e,t)=>e?.tag==="button" && e.text===t ? e : e?.kids?.map(x=>button(x,t)).find(Boolean);
""" + part(PAGE, "const shield =", "function going(") + part(PAGE, "function jobs(", "function undecline(")
           + part(PAGE, "let again = false", "function decision(") + """
const [closed,opened] = """ + json.dumps([closed, opened]) + """;
for (const [j,label,action] of [[closed,"Run it anyway","review-job"],[opened,"Close request","undo-review"]]) {
  jobs([j]);
  if(title!=="Experiments (correction needed)")throw Error(title);
  button($("jobs").children[0],label).onclick();
  if(sent.do!==action || sent.request!==j.request || sent.id!==j.id)throw Error(label);
}
jobs([closed]);typeIn(why,"Too slow");jobs([closed]);assert.equal(why.value,"Too slow");
await button($("jobs").children[0],"Decline it").onclick();assert.equal(store.size,0);
""")

    def test_held_test_shows_both_unfixed_remarks_first(self):
        p, s, j = self.held_test()
        reasons = ["Include both trays.", "Count the empty trays."]
        self.record(s, 1, rules=2, summary={"experiments": [{"script": j["script"]}]},
                    audits=[{"claude": dict(verdict="pass", way="fix", way_why="Shorten the title."),
                             "gpt": dict(verdict="pass", way="run", earlier=[dict(fixed=False, why=t) for t in reasons])}])
        self.assertEqual(p.look(-1)["jobs"][0]["hold"], " ".join(reasons))
        self.assertFalse(s.ready_jobs())

    def test_correction_advice_when_checkers_disagree(self):
        p, s, j = self.held_test()
        p.do(dict(do="review-job", id=j["id"], request=s.preview(j)["request"]))
        advice = p.look(-1)["jobs"][0]["decision"]["advice"]
        self.assertIn("Correct it first", advice["why"])
        self.assertNotIn("no way is clearly better", advice["why"])
        self.assertFalse(advice["how"])

    def test_held_test_with_missing_entry_counts_the_same_everywhere(self):
        trio.subprocess.CalledProcessError = subprocess.CalledProcessError
        p, s, j = self.held_test(missing=True)
        self.check_held(p, s)
        job, = p.look(-1)["jobs"]
        self.assertEqual(job["error"], trio.NO_RECORD)
        self.assertEqual(job["hold"], "Check the count.")
        self.assertRaises(ValueError, p.do, dict(do="review-job", id=j["id"]))
        self.assertRaises(ValueError, p.do, dict(do="approve", id=j["id"]))

    def test_replace_waiting_only(self):
        p = self.study()
        s = p.study()
        a, b = [dict(id=f"r{n}-count", script="jobs/count.sh", status="waiting", commit=str(n)) for n in (1, 2)]
        for n in (1, 2):
            self.record(s, n, summary={"experiments": [dict(script=a["script"], asks="Did it rain?")]})
        s.state.update(round=2, jobs=[a, b])
        s.save()
        for old, new in ((b, a), (a, a), ({"id": "absent"}, b), (a, {"id": "r3-other"})):
            self.assertRaises(ValueError, p.study().replace_job, old["id"], new["id"])
        old, new = a["id"], b["id"]
        for j in (a, b):
            for status in ("finished", "running", "declined", "failed", "replaced"):
                j["status"] = status
                s.save()
                self.assertRaises(ValueError, p.study().replace_job, old, new)
            j["status"] = "waiting"
            s.save()
            for f in (s.meta / ("declined-" + j["id"]), s.meta / "jobs" / (j["id"] + ".json"),
                      s.meta / "jobs" / (j["id"] + ".lock")):
                f.parent.mkdir(exist_ok=True)
                trio.write_json(f, {"status": "finished"})
                self.assertRaises(ValueError, p.study().replace_job, old, new)
                f.unlink()
        stale = p.study()
        request = s.approval(a)["request"]
        row = trio.upnext.path(trio)
        row.write_text("{")
        self.assertRaises(ValueError, stale.replace_job, old, new)
        trio.write_json(row, [dict(study=str(s.dir), job=new, request="outdated")])
        self.assertRaises(ValueError, stale.replace_job, old, new)
        row.unlink()
        trio.upnext.add(trio, s, old, request)
        self.assertRaises(ValueError, stale.replace_job, old, new)
        trio.upnext.drop(trio, s, old)
        self.assertRaises(ValueError, p.study().replace_job, old, new)
        self.assertEqual(p.study().state["jobs"], [a, b])

    def test_two_tests_keep_their_own_decisions(self):
        p = self.study()
        s = p.study()
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Is it wet?"),
                                                   dict(script="b.sh", asks="Is it cold?")]})
        a, b = [dict(id="r1-" + key, script=key + ".sh", status="waiting", commit="made-up") for key in "ab"]
        s.state.update(round=1, jobs=[a, b])
        s.save()
        trio.upnext.add(trio, s, a["id"], s.approval(a)["request"])
        data = self.h.look()
        row, = data["tables"]["studies"]
        self.assertEqual((row["next"], row["start"]["id"]), ("approved", a["id"]))
        line, = row["tests"]
        self.assertEqual(line, "Is it cold? · Waits for you")
        card = data["tables"]["queue"][0]
        self.assertEqual([x["what"] for x in card["ask"]], ["Is it cold?"])
        self.assertEqual([x["what"] for x in card["then"]], ["Is it wet?"])
        jobs = {j["id"]: j["row"] for j in p.look(-1)["jobs"]}
        self.assertTrue(jobs[a["id"]])
        self.assertFalse(jobs[b["id"]])

    def test_take_part_only_while_away(self):
        page = self.study()
        s = page.study()
        s.pause()
        card, = self.h.look()["studies"]
        q = dict(do="night-start", until=trio.time.time() + 7200, studies=[card["id"]],
                 keep=dict.fromkeys(trio.AIS, 30), low="wait")
        self.assertRaises(ValueError, self.h.set_night, q)
        self.assertTrue(s.paused())
        q["tonight"] = {card["id"]: card["pause_id"]}
        self.start.side_effect = OSError
        self.assertRaises(OSError, self.h.set_night, q)
        self.assertTrue(s.paused())
        self.start.side_effect = None
        self.h.set_night(q)
        self.assertFalse(s.paused())
        self.assertFalse(s.held_up())
        with mock.patch.object(trio.time, "time", return_value=q["until"] + 1):
            self.assertTrue(s.paused())
            self.assertTrue(s.held_up())
        self.h.set_night({"do": "night-end"})
        self.assertTrue(s.paused())
        self.h.set_night(q)
        s.pause()
        self.assertTrue(s.paused())
        self.h.set_night({"do": "night-end"})
        self.assertRaises(ValueError, self.h.set_night, q)

    def test_paused_choice_waits_for_start(self):
        rows = part(PAGE, "function nightRows(", "function nightFaults(")
        self.assertNotIn("hold(s)", rows)
        self.assertIn("this plan only", rows)
        js("""
let order, picked, sent, notes=[];
const boxes={}, button={}, document={querySelector:()=>picked?.checked,activeElement:{blur(){}}},
 $=id=>boxes[id]??={querySelector:()=>button,replaceChildren(){},
   querySelectorAll:()=>id==="nightpaused" && picked?.checked?[picked]:[]},
 el=(tag,text)=>tag==="input"?(picked={dataset:{}}):notes.push(text), autoNote=()=>[], act=q=>sent=q;
""" + rows + part(PAGE, '$("nightform").onsubmit', "function hundred(") + """
const study={id:"a", name:"A", paused:true, turn:true, pause_id:"one"}, d={studies:[study],work:{order:["a"]}};
nightRows(d);
if(!notes.includes("Working now. Later rounds are paused."))throw Error("Missing current round");
if(picked.checked || !button.disabled || $("nightwhy").hidden)throw Error("Selected automatically");
picked.checked=true; $("nightpaused").onchange(); nightRows(d);
if(sent || button.disabled || !picked.checked || !$("nightwhy").hidden)throw Error("Changed the pause before Start");
await $("nightform").onsubmit({preventDefault(){}});
if(sent.do!=="night-start" || sent.studies[0]!=="a" || sent.tonight.a!=="one")throw Error("Missing study");
study.pause_id="two"; nightRows(d);
if(picked.checked)throw Error("Ignored a new pause");
""")

    def test_reply_only_to_current_question(self):
        page = self.study()
        s = page.study()
        note = {"after": 0, "read": 0, "text": "Which size?"}
        trio.write_json(s.meta / "asks.json", note)
        page.do({"do": "say", "to": "all", "text": "Check the units."})
        self.assertIn("Which size?", s.stuck())
        q, = page.look(0)["needs"]
        answer = {"do": "say", "to": "all", "text": "Small", "answer": q["question_id"]}
        page.do(answer)
        self.assertFalse(s.stuck())
        self.assertRaises(ValueError, page.do, answer)
        self.assertEqual(len(s.messages()), 2)
        trio.write_json(s.meta / "asks.json", {"after": 0, "read": 2, "job": "test"})
        with mock.patch.object(s, "waiting", return_value=[{"id": "test"}]):
            s.tell("One more note.")
            self.assertIn("needs the result", s.stuck())

    def test_answer_keeps_the_question_shown(self):
        js(DRAFT + """const study="one";
const boxes={}, $=id=>boxes[id]??={value:"",focus(){},setAttribute(){}}, put=(k,v)=>$(k).textContent=v,
 calls=[], act=async q=>{calls.push(q);return true;}, problem=()=>{}, event={preventDefault(){}};
""" + part(PAGE, "let replying;", '$("sayopen").onclick') + """
const q={question_id:"one",text:"Which day?"};
openSay(true); $("text").value="A separate note"; openSay(true,q);
await $("say").onsubmit(event);
if(calls[0].answer)throw Error("Used the draft as an answer");
openSay(true,q); $("text").value="Friday"; q.question_id="two";
await $("say").onsubmit(event);
if(calls[1].answer!=="one" || replying)throw Error("Sent to the wrong question");
""")

    def test_unsent_messages_and_forms_survive_workspace_changes(self):
        js(DRAFT + STORAGE + """
let ok=false;
function visit(study,q){
  const boxes={}, $=id=>boxes[id]??={value:"",focus(){},reset(){},setAttribute(){}}, put=()=>{},
    act=async()=>ok,problem=()=>{},api=async()=>({studies:[]}),preview=()=>{},house=study==="all";
""" + part(PAGE, "let replying;", '$("sayopen").onclick')
           + part(PAGE, 'let pcDirty =', 'async function preview()')
           + part(PAGE, '$("new").onsubmit', 'let looking =')
           + part(PAGE, '$("endform").onsubmit', '$("reopen").onclick') + """
  restoreForms();openSay(true,q);return $;
}
const submit={preventDefault(){}},q={question_id:"q",text:"When?"};
for(const question of [q,undefined]){
  let $=visit("a",question);
  typeIn($("text"),"Friday");await $("say").onsubmit(submit);
  assert.equal(visit("b",question)("text").value,"");
  assert.equal(visit("a",{question_id:"other"})("text").value,"");
  $=visit("a",question);assert.equal($("text").value,"Friday");
  ok=true;await $("say").onsubmit(submit);ok=false;assert.equal(visit("a",question)("text").value,"");
}
ok=true;
for(const [study,form,fields] of [["a","endform",["endreason","endlearned","endreopen","endnote"]],
                                  ["all","new",["newname","newask"]]]){
  for(const id of fields)typeIn(visit(study)(id),id);
  const $=visit(study);for(const id of fields)assert.equal($(id).value,id);
  if(form==="endform")assert.equal($("endstudy").open,true);
  await $(form).onsubmit(submit);assert.equal(store.size,0);
}
const $=visit("a");typeIn($("text"),"Erase");typeIn($("text"),"");assert.equal(store.size,0);
typeIn(visit("all")("pctext"),"Two drives");assert.equal(visit("all")("pctext").value,"Two drives");
typeIn(visit("all")("pctext"),"");assert.equal(trioDraft("pctext").get(),"");
await visit("all")("pcsave").onclick();assert.equal(store.size,0);
sessionStorage.getItem=sessionStorage.setItem=()=>{throw Error("Storage off")};
typeIn(visit("a")("text"),"Still usable");
""")

    def test_question_replaces_older_feed(self):
        page = self.study()
        s = page.study()
        trio.write_json(s.meta / "asks.json", {"after": 0, "read": 0, "id": "old", "text": "Which size?"})
        trio.append(s.meta / "feed.jsonl", {"who": "trio", "at": "10:00", "question_id": "old", "text": "they need an answer from you: Which size?"})
        s.tell("Small", answer="old")
        trio.write_json(s.meta / "asks.json", {"after": 0, "read": 1, "id": "new", "text": "Which month?"})
        for d in (page.look(0), self.h.look()["studies"][0]):
            q, = d["needs"]
            self.assertIn("Which month?", q["text"])
            self.assertEqual(q["question_id"], "new")
            self.assertFalse(q["answered"])
        self.assertRaises(ValueError, page.do, {"do": "say", "to": "all", "text": "Large", "answer": "old"})

    def test_scout_switch_on_closed_card(self):
        self.assertIn('id="tileWeekly"', part(PAGE, '<div id="tscout"', 'id="tlibrary"'))
        js("""
const boxes={}, $=id=>boxes[id]??={}, lastScout={on:false,day:3}, calls=[], act=async q=>{calls.push(q);return false};
""" + part(PAGE, '$("tileWeekly").onchange', '$("looknow").onclick') + """
$("scoutday").value="3";$("tileWeekly").checked=true;
await $("tileWeekly").onchange({target:$("tileWeekly")});
if(calls.length!==1 || !calls[0].on || calls[0].day!==3 || calls[0].do!=="scout" ||
   $("tileWeekly").checked || $("scouton").checked)throw Error("Wrong switch or failed to restore");
""")

    def test_conversation_changes_with_the_same_message_count(self):
        js(RESERVE + "{" + part(PAGE, "const same =", "// a sheet") + """
const boxes={}, $=id=>boxes[id]??={dataset:{},getBoundingClientRect:()=>({top:1}),
 replaceChildren(...kids){this.kids=kids;}}, NAMES={}, badge=String, long=String, study="a", scores=()=>{};
""" + part(PAGE, "const SAYS =", "// one bar per proposal") + """
const msg={from:"gpt",to:[],kind:"work",part:"Round 1",at:"12:00",body:[["","Dry"]]};
talk([msg]);
const old=$("msgs").kids;
talk([{...msg}]);
if($("msgs").kids!==old)throw Error("Redrew unchanged messages");
msg.body[0][1]="Wet";
talk([msg]);
if(!JSON.stringify($("msgs").kids).includes("Wet"))throw Error("Still showing the old message");
}
""")

    def test_short_study_headings(self):
        js(part(PAGE, "function summaryText(", "function attempt(") + """
if(summaryText("**Check** [count](https://invalid.test) in results/run/answer.json")!=="Check count in a study file")
  throw Error("Raw heading");
if(summaryText("Uses the GPU.")!=="Uses the graphics card.")throw Error("Hardware");
""")
        self.assertIn('k.name = "map-claim"', PAGE)
        self.assertIn('c.name = "round-summary"', PAGE)
        self.assertIn('#map .side{display:contents}#map .q{order:-1}', PAGE)
        self.assertIn("Trio removes some common private details. Check the file", PAGE)
        self.assertNotIn("Your name, folders, addresses and keys are not in it", PAGE)
        for page in [STUDIO, HOME, PAGE]:
            self.assertNotRegex(page, r'new Date\([^;\n]*?\.toLocale(?:Date|Time)?String\("en-US"')
        self.assertIn("Work beside the rounds", PAGE)

    def test_running_study_names_the_worker_and_step_together(self):
        js(RESERVE + part(PAGE, "function team(", "const kindOf") + """
const NAMES={gpt:"GPT"}, who=a=>NAMES[a], steps=["done","now","todo"].map(mark=>({mark}));
const line=team({plain:true,steps,ais:{gpt:{since:1,does:"checks the work."}}}).kids[0].kids[0];
if(line.kids[0].textContent+line.kids[1]!=="GPT checks the work · step 2 of 3")throw Error("Worker and step");
""")

    def test_current_picture_for_batch(self):
        js("""
const shots=[{id:"s",shot:"new"}], media=[{shot:"s",makes:"picture",text:"old",state:"done"}];
""" + part(STUDIO, "const mine=(shot,kind)", "function drawMedia(") + part(
            STUDIO, "const from=kind", "const listed=") + """
if(missing("picture").length!==1)throw Error("Old text");
media[0].hand=true;
if(missing("picture").length!==0)throw Error("Hand-made picture");
media[0].hand=false;media[0].text="new";
if(missing("picture").length!==0)throw Error("New text");
""")

    def test_scene_wish_is_local_to_the_film_and_shot(self):
        js(DRAFT + STORAGE + """
const boxes={},$=k=>boxes[k]??=make(k),document={},media=[],Option=class{},controls=()=>{},drawMedia=()=>{},
  state={makers:[{ai:"a",tool:"blender",makes:"scene"}]},mine=()=>[{id:"scene",state:"done"}],making=()=>[],
  button=(label,onclick)=>({label,onclick}),fail=e=>{throw e},save=async()=>true,request=async()=>{},refresh=async()=>{},
  confirmAction=async()=>accept,message=()=>{},shots=[{id:"s",shot:"Sea"}],saved={id:"f",cut:{shots}};
let wish,ask,accept=false,busy=false,dirty=false;
function make(tag){const e={options:[],value:"",dataset:{},contains(){},querySelector(){},setAttribute(){},blur(){},
  append(...xs){for(const x of xs)if(x.label==="Ask for this change")ask=x;},replaceChildren(){}};
  if(tag==="textarea")wish=e;return e;}
""" + part(STUDIO, "const drawsWith=", "const usd=") + part(STUDIO, "async function sendOrder(", "// What the person makes") + """
const show=()=>drawScene(shots[0],0);
show();typeIn(wish,"More blue");await ask.onclick();
saved.id="other";show();assert.equal(wish.value,"");
saved.id="f";shots[0].id="t";show();assert.equal(wish.value,"");
shots[0].id="s";show();assert.equal(wish.value,"More blue");
accept=true;await ask.onclick();show();assert.equal(wish.value,"");assert.equal(store.size,0);
""")

    def test_film_notes_survive_until_saved(self):
        js(DRAFT + STORAGE + """
let saved,dirty,busy=false,urls=new Map(),media,here="",view="film",lastList,planner;
const boxes={},$=k=>boxes[k]??={value:"",replaceChildren(){}},noop=()=>{},names={},history={replaceState:noop},
 state={films:[]},clearMedia=noop,loadCut=noop,updateDirection=noop,place=noop,homes=noop,list=noop,
 modified=()=>dirty=true,controls=noop,tab=noop,refresh=noop,message=noop,collect=()=>({notes:$("notes").value}),
 film={id:"f",title:"Rain",brief:"Rain",notes:"Earlier"},request=async q=>({film:{...film,...q?.film}}),
 sameDirty=()=>false,confirmAction=async()=>leave,openProject=noop,example=()=>({...film,id:null,notes:"Example"}),
 project=noop,movies={leave:noop},empty=()=>({notes:""}),fail=e=>{throw e};
let leave=false,navigation=0;
""" + part(STUDIO, "function setFilm(", "function list(") + part(STUDIO, "function canLeave()", '$("save").onclick') + """
setFilm(film);typeIn($("notes"),"Keep scene one");setFilm({...film,id:"g"});assert.equal($("notes").value,"Earlier");
setFilm(film);assert.equal($("notes").value,"Keep scene one");assert.ok(dirty);
await save();assert.equal(store.size,0);
setFilm(film);typeIn($("notes"),"");setFilm(film);assert.equal($("notes").value,"");assert.ok(dirty);
await openFilm(null);assert.equal(saved.id,"f");assert.equal(store.size,1);
leave=true;await openFilm(null);assert.equal(store.size,0);assert.equal($("notes").value,"");
typeIn($("notes"),"Never saved");assert.equal(store.size,0);
await $("example").onclick();assert.equal($("notes").value,"Example");
typeIn($("notes"),"Example edits");await openFilm(null);assert.equal($("notes").value,"");assert.ok(!dirty);
for(const id of ["example","delete"]){
  setFilm(film);typeIn($("notes"),"Discard");await $(id).onclick();assert.equal(store.size,0);
  setFilm(film);assert.equal($("notes").value,"Earlier");assert.ok(!dirty);
}
""")

    def test_film_loop_message_survives_until_sent(self):
        loop = (ROOT / "studio_loop.js").read_text()
        js(DRAFT + STORAGE + """
const boxes={},$=k=>boxes[k]??={},words=$("loopWords"),record={run:"r"},saved={id:"a"},mine=()=>({id:"a",round:"r"}),
  ident=()=>"m",activity=()=>{},request=async()=>{},refresh=async()=>{},handover=()=>false;
let sending=false;
""" + part(loop, "  const pending", "  const mediaUsers") + part(loop, "  words.oninput=", "  function terms(") + """
typeIn(words,"More rain");assert.equal(store.size,1);
await $("tellPlan").onclick();assert.equal(store.size,0);
""")

    def test_settings_in_header(self):  # 27
        self.assertNotIn("#settings>div{max-width:calc(100vw", (ROOT / "themes.css").read_text())
        self.assertRegex(PAGE, r"header\{[^}]*position:relative")
        self.assertNotIn("#settings{position:relative}", PAGE)
        self.assertRegex(PAGE, r"#settings>div\{[^}]*position:static;[^}]*max-width:100%")
        self.assertIn("#sayopen,#sayopen.tiny{position:static", PAGE)

    def test_last_reading_beside_warning(self):
        js(RESERVE + part(HOME, "function resetLabel(", "function endUntil(") + """
const clock=t=>"time"+t, when=clock, trioTables={time:clock};
const card=JSON.stringify(plan({...x,warning:"Try again",previous:[{name:"Week",left:13,read:41}]}));
for(const word of ["Try again","13%","time41"])if(!card.includes(word))throw Error(word);
if(card.includes("Old ·"))throw Error("Old label");
if(card.includes("Low:")||card.includes("Runs out"))throw Error("Treated as current");
if(card.includes("not known"))throw Error("Lost old reading");
const limits=left=>JSON.stringify(plan({...x,rows:[{name:"Week",left:25,read:12,resets:999},{name:"5 hours",left}]}));
if(!limits(61).includes("61% of 5 hours left")||!limits(29).includes("29% of 5 hours left"))throw Error("Short window");
if(!limits(29).includes("25%")||!limits(29).includes("renews"))throw Error("Week");
if(JSON.stringify(plan({...x,renewed:42})).includes("rose early"))throw Error("Home explains an early renewal");
""")
        js(RESERVE + part(PAGE, "const usableLimits =", "function limits(") + """
const clockAt=t=>"time"+t, a="gpt", fable=true, failed={failed:true,warning:"Try again",at:0,
 windows:{Week:41,"5-hour":81},rows:[{name:"Week",left:0},{name:"5-hour",left:40},{name:"other",left:null}]};
if(usableLimits(failed).length)throw Error("Used a failed reading");
if(renewal({renewal:1}) || !renewal({renewal:Date.now()/1000+3600}) || renewal({renewal:"Monday"})!=="Monday")throw Error("Renewal time");
function quick(x) {
""" + part(PAGE, "    const visible = (x?.rows", '    return el("section", null, a, kid') + """
 return rows;
}
for(const rows of [allLimits(a,failed),quick(failed)]) {
 const words=JSON.stringify(rows);
 for(const word of ["Try again","0%","40%","time41","time81"])if(!words.includes(word))throw Error(word);
 if(words.includes("Old ·"))throw Error("Old label");
 if(words.includes("other")||words.includes("Low:"))throw Error("Not an old reading");
}
""")

    def test_night_ignores_failed_readings(self):
        js(part(PAGE, "const usableLimits =", "function allLimits(") + """
const boxes={}, $=id=>boxes[id]??={replaceChildren(...kids){this.kids=kids;}},
 put=(id,t)=>$(id).text=t, el=(tag,text,cls,...kids)=>({tag,text,kids,dataset:{}}),
 document={querySelectorAll:()=>[]}, NAMES={gpt:"GPT",claude:"Claude"}, who=a=>NAMES[a], showParts=()=>{}, nightRows=()=>{}, nightFaults=()=>{},
 local=String, hm=String, nightOf=()=>({n:{}}), changed=(id,x)=>{
   const key=JSON.stringify(x);if(key===seen)return false;seen=key;return true;
 };
let homeData, nightMore=false, seen;
const Date=class extends globalThis.Date {getHours(){return 12;} static now(){return 1000000;}};
""" + part(PAGE, "let order = [], nightMade", "function nightRows(")
            + part(PAGE, "function nightCard(", '$("nightform").onsubmit') + """
const row=(left,resets)=>({name:"Week",left,resets});
const d={studies:[],needs:[],plan:{keep:{gpt:5,claude:4}},work:{on:false},
 night:{log:[],plan:{studies:[],left:{gpt:[row(82)],claude:[row(35)]}}},
 limits:{gpt:{now:{rows:[row(73,2400)]}},claude:{now:{rows:[row(32,3600)]}}}};
nightCard(d);
if($("nightend").value!=="2400"||!JSON.stringify($("nightnow")).includes("73% now"))throw Error("Missed GPT");
d.limits.gpt.now.failed=true;
nightCard(d);
const report=JSON.stringify($("nightnow"));
if(report.includes("73% now")||!report.includes("32% now")||$("nightend").value!=="3600")throw Error("Used failed reading");
$("nightend").value="5000";$("nightend").oninput();d.limits.gpt.now.failed=false;
nightCard(d);
if($("nightend").value!=="5000"||$("nightendnote").text)throw Error("Replaced a manual time");
""")

    def test_open_reserve(self):  # 43
        field = part(HOME, "function reserve(", "function resetLabel(")
        js(RESERVE + field + """
let saved; const api=async(p,b)=>{saved=b;};
reserve(x); const input=find("input");
if(!input || input.value!==20) throw Error("No reserve field in Settings");
input.value=35; input.onkeydown({key:"Enter",preventDefault(){}});
await Promise.resolve();
if(!saved || saved.keep.gpt!==35) throw Error("Enter did not save");""")
        self.assertIn('"Enter"', field)
        self.assertIn("What you keep for yourself", HOME)

    def test_reserve_reply(self):  # 28
        self.assertNotIn('await keep(x.ai, +i.value); s.textContent = "% ✓"', HOME)
        field = part(HOME, "function reserve(", "function resetLabel(")
        js(RESERVE + field + """
let refuse, attempts=0;
const api=(path,body)=>{
 if(body.keep.gpt!==41)throw Error("Wrong value");
 if(++attempts===1)return new Promise((resolve,reject)=>{refuse=reject;});
};
const [,input,mark,note]=reserve(x).kids;
input.value="41";input.onkeydown({key:"Enter",preventDefault(){}});
if(mark.textContent.includes("✓"))throw Error("Too soon");
refuse(Error("Full"));
await Promise.resolve();
 const [err,retry]=note.kids;
 if(err!=="Full" || retry.textContent!=="Try again" || input.value!=="41" || mark.textContent.includes("✓"))throw Error("Lost the edit");
await retry.onclick();
if(!mark.textContent.includes("✓") || note.kids.length || x.keep!==41 || attempts!==2)throw Error("Retry failed");""")
        self.assertLess(field.index("await "), field.index("✓"))
        self.assertIn("Try again", field)
        self.assertIn("e.message", field)
        self.assertGreaterEqual(HOME.count("reserve(x"), 2)
        # Saving another field before a refresh must not put the first one back.
        old = dict.fromkeys(trio.AIS, 20)
        for ai, value in (("gpt", 41), ("claude", 12)):
            self.h.set_plan(dict(ai=ai, keep=old | {ai: value}))
        self.assertEqual(trio.plan()["keep"], dict(gpt=41, claude=12, gemini=20))
        self.h.set_plan(dict(keep=old))  # earlier pages send the full set
        self.assertEqual(trio.plan()["keep"], old)
        with self.assertRaises(ValueError):
            self.h.set_plan(dict(keep={"gpt": 10}))
        self.assertIn('do: "plan", ai: x.ai', field)
        quick = part(PAGE, "async function keep(", "function limitsPill(")
        self.assertIn("Try again", quick)
        self.assertIn("e.message", quick)
        js(RESERVE + """
let keeping="gpt", kept=null, attempts=0, lastHome={plan:{keep:{gpt:20},usual:{gpt:20},until:null,exceptions:[]}};
const NAMES={gpt:"GPT"}, hear=()=>{}, setTimeout=()=>{}, quickCard=()=>{},
 api=async(path,q)=>{if(q.keep.gpt!==30)throw Error("Wrong value"); if(++attempts===1)throw Error("Full");};
""" + part(PAGE, "async function keep(", "function quickCard(") + """
const field=quickReserve("gpt",20), i=find("input"); i.value="30"; await i.onblur();
if(!keeping || i.value!=="30" || kept || !find("button"))throw Error("Lost the edit");
await find("button").onclick();
if(keeping || kept.was!==20 || attempts!==2)throw Error("Did not retry");""")

    def test_start_needs_a_study(self):  # 31
        def refused(**what):
            with self.assertRaises(ValueError):
                self.h.set_work(dict(do="work", on=True, **what))
            self.assertFalse(trio.work()["on"])
            self.start.assert_not_called()
        refused()
        s = self.study().study()
        s.pause()
        refused()
        s.pause(False)
        (s.dir / "BRIEF.md").write_text("")
        refused()
        wind = self.study("Wind").study()
        wind.switch("gpt", False)
        wind.switch("claude", False)
        refused()
        wind.switch("gpt", True)
        refused(how="one", others=False, main=self.h.listed()[0]["id"])
        with mock.patch.object(trio.Study, "all_done", lambda s: s.dir.name == "Rain"):
            refused(how="one", others=True, main=self.h.listed()[0]["id"])
        self.h.set_work(dict(do="work", on=True))
        self.start.assert_called_once()
        form = part(PAGE, "function howCard(", "function tidyCard(")
        js("""let draft=null,draftOf="",changing=false,opened=false;
const boxes={},$=id=>boxes[id]??={replaceChildren(...kids){this.kids=kids;}},
 el=(tag,text)=>({text}),changed=()=>true,openPart=k=>opened=k;
""" + form + """
howCard({work:{order:[],on:false},studies:[],plan:{shares:[]}});
if(!$("howform").hidden)throw Error("Can start without a study");
const b=$("howline").kids[0];b.onclick();
if(b.text!=="New study" || opened!=="new") throw Error("No way to start");""")
        self.assertIn('"New study"', form)
        self.assertIn('openPart("new"', form)

    def test_new_rounds_last_one_visit_and_at_most_a_day(self):
        js("""
let t=new Date(2026,1,1,23,40).getTime(), study="a";
Date.now=()=>t;
const saved=new Map([["seen-a",'{"rounds":[]}']]), document={hidden:false},
 localStorage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,String(v))},
 history={replaceState(s){this.state=s;}}, last={ready:true},
 clockAt=t=>new Date(t*1000).toTimeString().slice(0,5),clock=String;
const data={rounds:Array.from({length:6},(_,i)=>({round:6-i,passed:true})),
 claims:[],results:[],round_updates:{1:t/1000-1}};
function page(type="navigate"){
 const performance={getEntriesByType:()=>[{type}]}, box={dataset:{},contains:()=>false,querySelectorAll:()=>[],
 replaceChildren(...rows){this.rows=rows;}}, boxes={sums:box}, $=id=>boxes[id]??={},
 el=(tag,text)=>({tag,text}),count=(n,w)=>n+" "+w+(n===1?"":"s"),put=(id,t)=>$(id).textContent=t,
 known=()=>{}, paperPage=()=>{}, logBook=()=>{}, attempt=(r,open,fresh)=>({fresh}), show=()=>summary(data);
""" + part(PAGE, "const same =", "// a sheet") + part(PAGE, "// A reload keeps", "const problemList") +
            part(PAGE, "let allRounds =", "// The paper page") + """
 return (expected,visible)=>{
  show();
  if(box.rows.filter(x=>x.fresh).length!==visible || ($("rndnew").hidden?"":$("rndnew").textContent)!==expected)
    throw Error(JSON.stringify(boxes));
 };
}
page()("",0); // Ignore the old list of which rounds were opened.
t+=10*60000;
for(let n=1;n<=6;n++)data.round_updates[n]=t/1000;
t+=20*60000;
let check=page();
check("6 new rounds since yesterday, 23:40",5);
check=page("reload");
check("6 new rounds since yesterday, 23:40",5);
study="b";page()("",0);
study="a";page()("",0);
t+=1000;
data.round_updates[6]=t/1000;
document.hidden=true;page()("",0);
document.hidden=false;check=page();
check("1 new round since today, 00:10",1);
t+=86400000;
check("",0);
""")

    def test_latest_rounds(self):  # 34
        p = self.study()
        s = p.study()
        for n in range(1, 66):
            self.record(s, n, passed=n > 2, accepted={"open": 1} if n == 1 else None,
                        routine={"cheaper": n <= 2})
        first = p.research()
        self.assertEqual(len(first["rounds"]), 50)
        self.assertEqual([x["round"] for x in first["rounds"]], list(range(65, 15, -1)))
        self.assertEqual((first.get("total"), first.get("passed"), first.get("accepted")), (65, 63, 1))
        self.assertEqual(first["cheaper"]["rounds"], 2)
        self.assertEqual(first["main"]["rounds"], 63)
        self.assertEqual([x["round"] for x in p.research(older=True)["rounds"]], list(range(65, 0, -1)))
        self.assertIn("Latest $", PAGE)
        self.assertIn("older=1", PAGE)
        js("""const study="a", last={mark:"m",ready:true}, document={}, box={dataset:{},contains:()=>false,
 replaceChildren(...rows){this.rows=rows;}}, $=()=>box, el=(tag,text)=>({tag,text}), count=(n,w)=>n+" "+w+"s",
 known=()=>{},paperPage=()=>{},logBook=()=>{},changed=()=>true,put=(id,text)=>box[id]=text,attempt=r=>r.round,
 unseen=()=>({rounds:[],line:""}),show=()=>{},api=async path=>path;
""" + part(PAGE, 'let data = null, dataOf', 'async function show()') + part(PAGE, 'let allRounds =', '// The paper page') + """
summary({rounds:Array.from({length:50},(_,i)=>({round:65-i,passed:true})),total:65,passed:63,accepted:1,
 cheaper:{rounds:2,blocked:1},main:{rounds:63,blocked:2}});
if(!box.rows.some(x=>x.text?.includes("2 rounds, 1 blocked")))throw Error("Missed the older counts");
if(!box.rndsay.startsWith("Latest 50 of 65. 63 of 65 passed"))throw Error("Wrong count");
if(await load()!=="/research")throw Error("Loaded all at once");
box.rows.find(x=>x.text==="Load 15 older rounds").onclick();
if(!allRounds || await load()!=="/research?older=1")throw Error("No earlier rounds");""")

    def test_round_lines_without_file_or_fault_lists(self):
        p = self.study()
        self.record(p.study(), 1, summary={"did": "Fixed audit objections P1–P3 and minor note 1."})
        row, = p.research()["rounds"]
        self.assertNotIn("objections the faults", row["did"])
        self.assertNotIn("P1", row["did"])
        js(RESERVE + part(PAGE, "function summaryText(", "let allRounds") + """
const who=String, cut=String, long=String, list=()=>[], problems=()=>[];
const heading=(did,headline="Check the count",fix_of=null)=>attempt({did,headline,fix_of,
 audits:[],points:[],weak:[],steps:[]},false,false).kids[0].kids[2].textContent;
if(heading("Updated a.md, b.py, and c.json.")!=="Updated several files.")throw Error("File list");
for(const text of ["In a.py, updated b.py, c.md, and d.csv.", "Fixed audit objections the faults and minor note 1.",
 "Checked the faults, then fixed the faults.", "Changed the the faults.", "Checked and.", "Fixed (the faults",
 "Updated the test.py.", "a.md, b.md"]){
 if(heading(text)!=="Check the count")throw Error(heading(text));
}
if(heading("Fixed the faults.", "Check")!=="Fixed the faults.")throw Error("Lost a good sentence");
if(!heading("Fixed and.", "Fixed and.", 2).includes("round 2"))throw Error("No useful fallback");
""")

    def test_closed_round_shows_the_check_and_its_kind(self):
        js(RESERVE + part(PAGE, "function summaryText(", "let allRounds") + """
const who=String, cut=String, long=String, list=()=>[], problems=()=>[], count=n=>n+" open note";
const row=(rule,passed=true,accepted=null)=>attempt({rule,passed,accepted,round:1,did:"Counted.",
  audits:[],points:[],weak:[],steps:[]},false,false).kids[0].kids;
for(const [rule,word] of [["first","First look"],["small","Small check"],["full",""]]){
  const line=row(rule);
  if(line[0].textContent!=="✓"||!line[3].kids.join("").includes(word)||
     !line[3].kids.join("").includes("Passed"))throw Error(rule);
}
if(row("first",false)[0].textContent==="✓"||row("full",false,{open:1})[0].textContent!=="·"||
   !row("full",false,{open:1})[3].kids.join("").includes("Accepted by you"))throw Error("Lost outcome");
const fresh=attempt({round:2,passed:true,audits:[],points:[],weak:[],steps:[]},false,true);
fresh.open=true;fresh.ontoggle?.();
if(fresh.kids[0].kids[3].kids[0].textContent!=="New")throw Error("Opening a round cleared the tag");
""")

    def test_round_numbers(self):  # 42
        p = self.study()
        s = p.study()
        for n in (1001, 999, 1000):
            f = self.record(s, n)
            os.utime(f, (100, 100))
        self.assertEqual([x["round"] for x in p.rounds(s)], [1001, 1000, 999])
        self.assertEqual([x["part"] for x in s.conversation() if x["kind"] == "proposal"],
                         ["Round 999", "Round 1000", "Round 1001"])
        trio.paper.write(trio.ME, s)
        self.assertEqual([x["id"] for x in p.logbook(s)], ["round 1001", "round 1000", "round 999"])
        for n in range(940, 999):
            self.record(s, n)
        mark = p.mark(s)
        os.utime(s.meta / "rounds/1001.json", (200, 200))
        self.assertNotEqual(p.mark(s), mark)

    def test_models_for_all(self):  # 22
        self.assertIn("models-all", trio.HOUSE)
        pages = [self.study(name) for name in ("Rain", "Wind", "Sun")]
        ids = [x["id"] for x in self.h.listed()]
        self.h.limits.models["gpt"] = [{"id": "test", "efforts": ["high"]}]
        q = dict(do="models-all", ai="gpt", model="test", studies=ids)
        files = [p.study().meta / "models.json" for p in pages]
        files[1].write_text("{")
        rows = self.h.do(q)
        self.assertIsInstance(rows, list)
        self.assertFalse(any(x["ok"] for x in rows))
        self.assertFalse(files[0].exists())
        files[1].unlink()
        # A study can disappear after opening Settings. Keep it in the report.
        rows = self.h.do(q | {"studies": ids + ["gone"]})
        self.assertEqual([x["ok"] for x in rows], [False] * 4)
        self.assertFalse(any(f.exists() for f in files))
        trio.write_json(files[0], {"gpt": {"easy_model": "local", "easy_effort": "medium"}})
        write = trio.write_json
        def fail(f, data):
            if f == files[1]:
                raise OSError("Full")
            write(f, data)
        with mock.patch.object(trio, "write_json", fail):
            rows = self.h.do(q)
        self.assertEqual([x["ok"] for x in rows], [True, False, True])
        self.assertEqual([x["name"] for x in rows], ["Rain", "Wind", "Sun"])
        was = files[0].read_text()
        self.assertEqual(json.loads(was)["gpt"]["easy_model"], "local")
        self.assertTrue(self.h.do(q | {"studies": ids[1:2]})[0]["ok"])
        self.assertEqual(files[0].read_text(), was)
        self.assertTrue(all(json.loads(f.read_text())["gpt"]["model"] == "test" for f in files))
        # The single-study page still checks unchanged easy work and rejects a bad main choice.
        one = pages[0]
        saved = one.models(one.study(), "gpt")["choice"]
        with self.assertRaises(ValueError):
            one.do(saved | dict(do="models", ai="gpt", model="unknown"))
        self.assertEqual(files[0].read_text(), was)
        js('''const c={names:{a:"Rain",b:"Wind"},gpt:{list:[{id:"test"}],studies:{}}},
 NAMES={gpt:"GPT"}, ask=async()=>true, calls=[],
 api=async(path,{studies})=>{
   calls.push(studies.join(""));
   return studies.map(id=>({id,ok:calls.length>1||id==="a",text:id==="b"&&calls.length===1?"Full":"Saved."}));
 },
 el=(tag,text,cls,...kids)=>({tag,text,kids,setAttribute(){},append(...xs){kids.push(...xs);},
   replaceChildren(...xs){this.kids=xs;}});
function Option(){}
''' + part(HOME, '  const models = el("section"', '  const mine = el("section"') + '''
const [, ,label,report]=models.kids, select=label.kids[1];select.value="test";await select.onchange();
const [rain,wind,retry]=report.kids;
if(!rain.text.includes("Rain")||!wind.text.includes("Wind")||!wind.text.includes("Full"))throw Error("Missing outcome");
await retry.onclick();
if(calls.join()!=="ab,b" || select.value!=="test" || report.kids.includes(retry))throw Error("Wrong retry");''')
        self.assertIn("Try the others again", HOME)
        self.assertIn("all.filter(id => !outcomes.get(id)?.ok)", HOME)
        self.assertIn("report.replaceChildren", HOME)
        self.assertEqual(self.h.choices()["names"], dict(zip(ids, ["Rain", "Wind", "Sun"])))

    def test_project_guard(self):  # 25
        leave = part(STUDIO, "function canLeave()", "async function openFilm")
        js('''const dirty=false, sameDirty=()=>true, confirmAction=()=>false;
''' + leave + '''if (canLeave()) throw Error("Import lost the edit");''')
        self.assertIn("sameDirty()", leave)
        js("""let busy=false,here="Rain",view="project",dirty=false,navigation=0,opened=false;
const $=()=>({disabled:false}),confirmAction=async()=>false,request=async()=>({}),setFilm=()=>opened=true;
""" + part(STUDIO, "const SAMES=", "async function away(") + leave
           + part(STUDIO, "async function openFilm(", '$("new").onclick') + """
await openFilm("film1"); await openFilm(null);
if(opened)throw Error("Left without asking");""")
        self.assertRegex(STUDIO, r'beforeunload.*dirty\s*\|\|\s*sameDirty\(\)')
        self.assertIn("canLeave()", part(STUDIO, 'filePicker(null,"projectFile"', 'filePicker("inHand"'))

    def test_stop_all_lists_each_waiting_attempt(self):
        p = self.study()
        s = p.study()
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Is it wet?")]})
        s.state.update(round=1, jobs=[dict(id="r1-a", script="a.sh", status="waiting", commit="sample")])
        s.save()
        jobs = s.meta / "jobs"
        jobs.mkdir()
        trio.write_json(jobs / "r1-a.json", dict(status="waiting", attempt="one", at=1, why="another test"))
        with trio.workspace_lock(jobs / "r1-a.lock"):
            card = p.card(self.h.listed()[0])
            self.assertEqual(card["live"], [])
            self.assertEqual(card["waiting_tests"], [dict(id="r1-a", attempt="one", name="Is it wet?")])
        stop = part(PAGE, "async function stopExp(", "let endedBefore") + part(PAGE, "async function stopAll(", "function liveHome(")
        self.assertIn('attempt: p.attempt, status: "waiting"', stop)
        self.assertIn('attempt: p.attempt, status: "running"', stop)
        js(stop + """
const calls=[], prompts=[], act=async q=>{calls.push(q);return true;}, ask=async (...q)=>{prompts.push(q);return true;};
await stopAll({work:{on:true},night:{on:false},beside:{live:[]},studies:[{name:"Example",id:"s",
 waiting_tests:[{name:"A test",id:"a",attempt:"earlier"}], live:[{about:"Running test",id:"b",attempt:"later"}]}]});
if (!JSON.stringify(prompts[0]).includes("A test") || !JSON.stringify(prompts[0]).includes("Running test")) throw Error("Missing test");
if (calls.length!==3 || calls[1].status!=="waiting" || calls[1].attempt!=="earlier" || calls[2].attempt!=="later") throw Error("Wrong target");
""")

    def test_take_back_asks_again_if_started(self):
        stop = part(PAGE, "async function stopExp(", "let endedBefore")
        self.assertIn("withdraw(", part(PAGE, "function going(j)", "function live(d)"))
        js(stop + """
const calls=[], prompts=[], last={live:[]}, p={id:"test",attempt:"one"};
const act=async q=>{calls.push(q); return false;}, ask=async (...q)=>{prompts.push(q);return false;};
const look=async()=>{last.live=[{...p,about:"A test"}];};
await withdraw(p);
await withdraw({...p,attempt:"old"});
if(prompts.length!==1 || !prompts[0][0].includes("started") || !prompts[0][1].join(" ").includes("lost")) throw Error("No warning");
if(calls.length!==2 || calls.some(q=>q.status!=="waiting")) throw Error("Stopped a running test");
""")

    def test_switch_notes_and_scope(self):
        first, second = self.study().study(), self.study("Wind").study()
        first.state.update(rest={"gpt": trio.time.time() + 120}, out=["gemini"])
        first.save()
        first.switch("claude", False)
        second.switch("claude", False)
        def card():
            return self.h.look()["studies"][0]
        self.assertEqual(card()["switch_notes"], {"gpt": "rests"})
        with mock.patch.object(trio.Study, "busy", return_value=True):
            self.assertEqual(card()["switch_notes"], {"gpt": "rests", "gemini": "off during this round"})
        first.switch("gpt", True)
        self.assertFalse(card()["switch_notes"])
        self.assertTrue((first.meta / "wake-gpt").exists())
        self.h.do({"do": "switch-all", "ai": "claude", "on": True, "studies": [card()["id"]]})
        self.assertFalse(first.is_off("claude"))
        self.assertTrue(second.is_off("claude"))
        self.start.assert_not_called()

    def test_mixed_switch_lists_studies_before_asking(self):
        self.assertNotIn("sw.indeterminate", PAGE)
        js(RESERVE + """{
const calls=[], prompts=[], NAMES={gpt:"GPT"}, previous={}, $=id=>previous[id],
 act=async q=>{calls.push(q);return true;}, ask=async (...q)=>{prompts.push(q);return yes;};
let yes=false;
const xs=[{id:"a", name:"Rain", on:["gpt"],switch_notes:{gpt:"rests"}},
 {id:"b",name:"Snow",on:[],cleanup:{switch:{gpt:"GPT checks the repairs"}}},
 {id:"c",name:"Wind",on:[],cleanup:{switch:{gpt:"GPT prepares repairs"}}}],
 lastHome={studies:xs}, top=el("div");
""" + part(PAGE, "function quickSwitches(", "function quickCard(") + """
const extras=quickSwitches(top,"gpt",xs,1), button=top.kids[0], detail=find("details");
if(top.kids.length!==1||button.tag!=="button"||button.textContent!=="On in 1 of 3")throw Error("Mixed switch");
if(detail.open||detail.kids[0].textContent!=="Clean-up may start in 2 studies if you switch it on"||
 !JSON.stringify(detail.kids.slice(1)).includes("Snow"))throw Error("Missing risks");
const list=extras.find(e=>e.hidden);
button.onclick();
if(calls.length||prompts.length||list.hidden||!JSON.stringify(list).includes("rests"))throw Error("Opening changed a study");
previous[list.id]=list;
previous[detail.kids[0].id]={parentElement:{open:true}};
const refreshed=quickSwitches(el("div"),"gpt",xs,1);
if(!refreshed[0].open||refreshed[1].hidden)throw Error("Lost open lists during refresh");
const all=elements.find(e=>e.textContent==="Switch on in all");
await all.onclick();
if(calls.length||!prompts[0][1].join(" ").includes("Snow")||!prompts[0][1].join(" ").includes("Clean-up"))throw Error("No warning");
yes=true;
await all.onclick();
if(calls.length!==1||calls[0].do!=="switch-all"||!calls[0].on||calls[0].studies.join()!=="b,c")throw Error("Wrong scope");
const switches=list.kids.flatMap(row=>row.kids.filter(e=>e.tag==="input"));
if(switches.length!==3||!switches[0].checked||switches[1].checked)throw Error("Wrong switches");
yes=false;switches[1].checked=true;await switches[1].onchange();
if(switches[1].checked||calls.length!==1)throw Error("Cancelled clean-up");
yes=true;switches[1].checked=true;await switches[1].onchange();
if(calls.length!==2||calls[1].do!=="switch"||calls[1].study!=="b"||!calls[1].on)throw Error("Wrong study");
for(const on of [true,false]){
 const bar=el("div");
 quickSwitches(bar,"gpt",[{name:"Rain",on:on?["gpt"]:[]}],+on);
 if(bar.kids[0].type!=="checkbox"||bar.kids[0].checked!==on)throw Error("Lost global switch");
}
}""")

    def test_switch_off_warns_during_repairs(self):
        control = part(PAGE, "sw.onchange = async", "top.append(sw)")
        self.assertIn("s.busy", control)
        self.assertIn("repairs", control)
        self.assertNotIn("s.turn", control)
        js("""let sw={checked:false}, a="gpt", NAMES={gpt:"GPT"}, seen, one=null;
const lastHome={studies:[{busy:true,turn:false,name:"Example",on:["gpt"]}]},
 ask=async(t,lines)=>{seen=lines.join(" ");return false;},act=()=>{throw Error("Switched off");};
""" + control + """
await sw.onchange();
if(!sw.checked || !seen.includes("Example"))throw Error("No warning");
""")

    def test_findings_describe_the_check_without_a_tick(self):
        box = part(PAGE, "function research(r, d)", '$("allfinds").hidden')
        self.assertNotIn("✓", box)
        self.assertIn("You accepted", box)
        self.assertIn("An early check", box)
        self.assertNotIn("Checked by the other AIs", box)

    def test_test_answer_before_explanation_and_no_tick_for_early_evidence(self):
        js(part(PAGE, "function bars(", "function results(") + part(PAGE, "function updateLine(", "function paperPage(") + """
const kind=()=>[], memoryBack=()=>[], smallNote=()=>[], chart=x=>x, el=(tag,text,cls,...kids)=>({
  text,kids,append(...xs){kids.push(...xs)},setAttribute(){}
});
const result=outcome({name:"Main count",label:"Not finished",answer:"Three grew.",explanation:"One tray missing.",
  ok:true,words:{answer:"yes",why:"A later explanation.",bars:[]},charts:[],files:[]});
if (result.kids[1].text !== "Three grew." || result.kids[2].text !== "One tray missing." ||
    result.kids[3].text !== "A later explanation.") throw Error("The test's own answer must come first");
if (evidenceMark({name:"Trial",first:"First look",there:true,lost:[]}).text.includes("✓")) throw Error("early tick");
""")

    def test_later_test_link_opens_hidden_results(self):
        js(part(PAGE, "function updateLine(", "function evidenceMark(") + """
let tab, focused, scrolled;
const wholeList=new Set(), study="s", same={results:"old"}, el=(tag,text,cls,...kids)=>({tag,text,kids}),
 openTab=async t=>{tab=t;return true;}, $=id=>({focus(){focused=id},scrollIntoView(){scrolled=id}});
if(updateLine({}).length)throw Error("No record");
const [line]=updateLine({update:{test:"r2-new",text:"A later test."}});
await line.kids[1].onclick({preventDefault(){}});
if(!wholeList.has("results s") || same.results || tab!=="Experiments" || focused!=="test-r2-new" || focused!==scrolled)
 throw Error("Did not reach the later test");
""")
        js(part(PAGE, "function updateLine(", "function evidenceMark(") + part(PAGE, "function results(", "// how to go on") + """
let row;
const $=()=>({replaceChildren(x){row=x}}), el=(tag,text,cls,...kids)=>({tag,kids}),
 changed=()=>true, lastFive=()=>[], outcome=()=>{};
results({results:[],declined:[],running:[],replaced:[{id:"r1-a",name:"Count drops",by:""}]});
if(row.kids.length!==1 || !row.kids[0].endsWith("Replaced"))throw Error("Invalid link");
""")

    def test_one_fold_for_replaced_tests(self):
        js(part(PAGE, "function updateLine(", "function evidenceMark(") + part(PAGE, "function results(", "// how to go on") + """
const assert=require("node:assert/strict"), boxes={}, $=id=>boxes[id]??={replaceChildren(...kids){this.kids=kids}},
  el=(tag,text,cls,...kids)=>({tag,text,kids,append(...xs){kids.push(...xs)}}),
  changed=()=>true, lastFive=()=>[], outcome=()=>{}, count=(n,w)=>n+" "+w+(n===1?"":"s");
const old={id:"r1-a",name:"Drops",by:"r3-b",new:"Rain",folded:true}, keep={...old,id:"r1-c",folded:false};
const draw=replaced=>{results({results:[],declined:[],running:[],replaced});return $("results").kids;};
const [shown,fold]=draw([old,keep,{...old,id:"r2-a",by:""}]);
assert.equal(shown.id,"test-r1-c");
assert.equal(fold.tag,"details");
assert.ok(!fold.open);
const [summary,a,b]=fold.kids;
assert.equal(summary.tag,"summary");
assert.equal(summary.text,"2 replaced tests");
assert.ok(a.kids[0].includes("Rain"));
assert.ok(b.kids[0].endsWith("Replaced"));
assert.equal(draw([old])[0].kids[0].text,"1 replaced test");
assert.equal(draw([keep]).length,1);
""")

    def test_copy_review_before_local_download(self):
        self.assertIn("Read it before you share it. It can still hold names from the study's texts.", PAGE)
        numbers = trio.byhand.copy_numbers(dict(words={}, count=dict(done=0, unit="unit.txt", bad=0), charts=[]), str)
        self.assertIsNone(numbers["count"])
        marked = trio.byhand.review_copy(dict(question="Check?", answer="🌱 Author: Blue Sky, plot.csv, plot.csv.",
                                             status="Finished", limits=["Keep 14.2 +/- 0.8."],
                                             charts=[dict(title="Trial", x="day", y="output", note="",
                                                          series=[dict(name="folder/private", points=[dict(x="day", y=1)])])]))
        self.assertEqual(sum(len(spans) for _, spans in marked["marks"]), 4)
        js("""
const all=[], stored=[], URL={createObjectURL:b=>stored.push(b),revokeObjectURL(){}},
 Blob=class {constructor(parts){this.text=parts.join("")}}, setTimeout=()=>{},
 asks=[], confirm=text=>{asks.push(text);return accept}, prompt=()=>"<img onerror=bad> edited",
 document={body:{append(){}},createElementNS(ns,tag){return this.createElement(tag);},createElement(tag){
   const e={tag,kids:[],value:"",style:{},setAttribute(){},addEventListener(){},showModal(){},close(){},click(){},focus(){},
     append(...xs){this.kids.push(...xs)},replaceChildren(...kids){this.kids=kids},
     querySelectorAll(q){return this.kids.flatMap(k=>typeof k==="string"?[]:
       [...(q.split(",").includes(k.tag)?[k]:[]),...k.querySelectorAll(q)]);},
     set textContent(x){this.kids=[String(x)]},get textContent(){return this.kids.map(x=>x.textContent??x).join("")},
     get outerHTML(){return this.textContent.replaceAll("<","&lt;")},set innerHTML(x){throw Error("HTML")}};
   all.push(e);return e;}};
let accept=false;
""" + part(PAGE, "const el =", "const put =") + part(PAGE, "function hover(", "// all studies on one page") + """
reviewCopy({question:"Which [item]?",answer:"One [ITEM].",status:"Finished",read:true,
 bars:[{label:"Count",count:1,of:2}],charts:[],limits:["Early"]});
const save=all.find(e=>e.textContent==="Save on this PC"), [hide,ok]=all.filter(e=>e.tag==="input");
save.onclick(); if(stored.length || !save.disabled)throw Error("Skipped review");
ok.checked=true;ok.onchange();hide.value="[item]";hide.oninput();
if(ok.checked || !save.disabled)throw Error("Kept consent");
ok.checked=true;ok.onchange();save.onclick();
const file=stored[0].text;
if(/\\[item\\]|<script|https?:/i.test(file) || !file.includes("Read by AIs") || !file.includes("Early") ||
 !file.includes("1 of 2") || !file.includes("default-src 'none'")) throw Error(file);
all.length=0;
reviewCopy({question:"Does it help?",answer:"Yes.",open:["One season."],
 tests:[{name:"Main test",date:"2026-01-02",checked_by:"Gemini",question:"Which [item]?",answer:"Three grew.",
 limits:[],numbers:{count:{done:8,bad:1,unit:"cases"},bars:[],charts:[]}}]});
const [hide2,ok2]=all.filter(e=>e.tag==="input");
hide2.value="[item]";hide2.oninput();ok2.checked=true;ok2.onchange();
all.find(e=>e.textContent==="Save on this PC").onclick();
const copy=stored[1].text;
for(const required of ["Yes.","Main test","2026-01-02","Gemini","8 cases","One season.","default-src 'none'"])
 if(!copy.includes(required)) throw Error(required);
if(/\\[item\\]|<script|https?:/i.test(copy) || stored.length!==2)throw Error(copy);
all.length=0;
reviewCopy(""" + json.dumps(marked) + """);
const dialog=all.find(e=>e.tag==="dialog"), rows=()=>dialog.querySelectorAll("li"),
 button=(box,text)=>box.querySelectorAll("button").find(b=>b.textContent===text),
 check=dialog.querySelectorAll("input")[1], download=button(dialog,"Save on this PC");
if(!dialog.textContent.includes("Look at these 4 places before you save") || rows().length!==4 ||
 dialog.querySelectorAll("article")[0].querySelectorAll("mark").length!==4)throw Error("Missing marks");
check.checked=true;check.onchange();
button(rows()[1],"Take out").onclick();
if(!download.disabled || check.checked || rows().length!==3)throw Error("Old consent or wrong occurrence");
button(rows()[2],"Take out").onclick();
button(rows()[0],"Edit").onclick();
check.checked=true;check.onchange();download.onclick();
if(stored.length!==2 || asks.length!==1 || !asks[0].includes("2 marked places"))throw Error("Skipped warning");
accept=true;download.onclick();
if(stored.length!==3 || asks.length!==2)throw Error("Wrong number of confirmations");
const saved=stored[2].text;
if(!saved.includes("🌱 &lt;img onerror=bad> edited, [removed], plot.csv.") || !saved.includes("14.2 +/- 0.8") ||
 /<img|Blue Sky|folder|Take out|marked places|<mark/.test(saved))throw Error(saved);
""")

    def test_result_table_numbers_have_no_badge(self):
        self.assertIn(".tablebox .num{", PAGE)
        self.assertNotIn(".num{display:grid", PAGE)
        self.assertIn(".stepnum{display:grid", PAGE)

    def test_narrow_rounds_library_and_results(self):
        self.assertIn("#rnds .end{grid-column:2;grid-row:3", PAGE)
        self.assertIn("#tlibraryopen{min-width:max-content;white-space:nowrap", PAGE)
        self.assertIn(".grp b{white-space:nowrap;flex:none", PAGE)
        self.assertIn("#results .md{grid-template-columns:minmax(0,1fr)}", PAGE)
        self.assertIn(".tablebox{overflow-x:auto", PAGE)

    def test_first_look_claim_and_study_wording(self):
        view = self.study().view
        claims, _ = view.claims("### Count\n- **Claim:** First look, not proof. More grew.\n- **Status:** solid\n")
        self.assertEqual(claims[0]["status"], "first")
        self.assertIn("Dotted means a first look", PAGE)
        self.assertIn("2 answers recorded", view.of_step([dict(role="check", state="answer recorded")] * 2))
        run = dict(passes=[], start=0, t=1, reason="you switched it off")
        self.assertEqual(trio.clean.report(run, [])["why"], "You switched it off")

    def test_auto_tests_are_visible_and_retries_still_ask(self):
        p = self.study()
        self.assertFalse(p.look(0)["auto_tests"])
        (p.study().meta / "config.toml").write_text(trio.CONFIG.replace('run = "ask"', 'run = "auto"'))
        s = p.study()
        self.assertTrue(p.look(0)["auto_tests"])
        self.assertTrue(p.card(self.h.listed()[0])["auto_tests"])
        with mock.patch.object(s, "request_for", return_value=(None, {})):
            need, = p.needs(s, False, trio.AIS, [{"id": "test"}], p.view.Story())
            self.assertIn("without asking", need["text"])
            need, = p.needs(s, False, trio.AIS, [{"id": "again", "retry": "test"}], p.view.Story())
            self.assertTrue(need["approval"])
        self.assertIn("d.auto_tests", part(PAGE, "function runNote(", '$("rounds").oninput'))
        self.assertIn("No test starts without your yes.", part(PAGE, "function runNote(", '$("rounds").oninput'))
        self.assertIn("No test starts without your yes unless the study has Automatic tests on.", PAGE)
        self.assertIn("autoNote(s)", part(PAGE, "function nightRows(", "function nightFaults("))

    def test_shares_wait_for_save(self):
        self.study("First")
        self.study("Second")
        a, b = self.h.listed()
        q = dict(do="work", how="turns", shares=True, portions={a["id"]: 70, b["id"]: 30}, on=False)
        before = trio.plan(own=True)["shares"]
        self.assertRaises(ValueError, self.h.set_work, q | {"many": 0})
        self.assertEqual(trio.plan(own=True)["shares"], before)
        self.h.set_work(q)
        self.assertEqual(trio.plan(own=True)["shares"], {a["path"]: 70, b["path"]: 30})
        self.start.assert_not_called()
        self.assertNotIn('act({do: "plan"', part(PAGE, "function howCard(", "function tidyCard("))
        js("""
const boxes={}, $=id=>boxes[id]??={}, same={}, look=()=>{}, calls=[], act=async q=>calls.push(q);
let changing=true, draft={how:"turns",shares:true,portions:{a:70,b:30}};
const next={...draft}; $("howgo").value="save";
""" + part(PAGE, '$("howform").onsubmit', "// what was fixed") + """
$("howback").onclick();
if(draft || calls.length) throw Error("Cancel kept the change");
draft=next;
await $("howform").onsubmit({preventDefault(){}});
if(calls.length!==1 || calls[0].on || calls[0].portions.a!==70) throw Error("Save lost the change");
""")

    def test_zero_share_means_last_in_line(self):
        a, b = self.study(), self.study("Wind")
        trio.change_plan(work={"how": "turns", "shares": True}, shares={a.path: 0, b.path: 100})
        self.assertGreater(trio.turn_rank(a.path), trio.turn_rank(b.path))
        n = dict(studies=[a.path, b.path], until=float("inf"))
        night = trio.Night()
        with mock.patch.object(night, "blocked", return_value=("", "")):
            self.assertEqual(night.pick(n)[0], b.path)
            self.assertEqual(night.pick(n | {"studies": [a.path]})[0], a.path)
        self.assertIn("0% share puts a study last in line", PAGE)

    def test_approved_wait(self):  # 29
        p = self.study()
        s = p.study()
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Is it wet?")]})
        s.state.update(round=1, jobs=[dict(id="r1-a", script="a.sh", status="waiting", commit="made-up")])
        s.save()
        jobs = s.meta / "jobs"
        jobs.mkdir()
        trio.write_json(jobs / "r1-a.json", dict(status="waiting", at=1, why="another program uses it"))
        def card():
            return p.card(self.h.listed()[0])
        with open(jobs / "r1-a.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            row = card()
            text = front.idle([row], dict(line=[row["id"]], on=False))
            self.assertIn("graphics card", text)
            self.assertTrue(row["can_work"])  # the wait ends by itself, so automatic rounds may be switched on
            self.h.set_work(dict(do="work", on=True))
            self.start.assert_called_once()
            w = dict(line=[row["id"]], on=False, how="turns")
            home = front.research(dict(studies=[row], work=w), trio.NAMES)
            self.assertFalse(home["rows"][0]["active"])
            self.assertEqual(home["rows"][0]["now"], row["waiting_card"])
            study = p.look(-1)["story"]
            self.assertEqual(row["waiting_card"], study["now"] + " " + study["next"])
            self.assertNotIn("working", home["says"])
            self.assertIn("starts by itself", text)
            self.assertIn("Is it wet?", text)
            self.assertNotIn("Nothing starts", text)
            with mock.patch.object(trio, "card_now", return_value=8):
                self.assertEqual(self.h.this_card([row])["waits"], ["Rain"])
            row["paused"] = True
            self.assertEqual(text, front.idle([row], dict(line=[row["id"]], on=False)))
        self.assertNotIn("starts by itself", front.idle([card()], dict(line=[row["id"]], on=False)))


    def test_end_and_reopen(self):
        p = self.study()
        s = p.study()
        (s.dir / "CLAIMS.md").write_text("Still open.")
        (s.dir / "BRIEF.md").write_text("Will it rain?\n\n## Order of work\n1. Count drops\n2. Check the count\n3. Compare")
        self.record(s, 1, summary=dict(missing="Count again.", decide=["Which day?"]))
        s.state.update(round=1)
        s.save()
        trio.write_json(s.dir / "stages.json", [dict(step=1, name="Count drops", status="done", evidence="A table"),
                                               dict(step=2, name="Check the count", status="in progress")])
        reason, note = "Enough for now <b>", "https://example.invalid/<i>"
        s.pause()
        old = p.look(-1)
        self.assertIn("Missing", old["research"]["known"]["missing"])
        before = s.state_file.read_bytes()
        fields = dict(reason=reason, learned="<img onerror=alert(1)>", reopen_if="More drops.", note=note)
        p.do(dict(do="end", **fields, full=True, answered=True))
        saved = trio.read_json(s.meta / "ended.json")
        self.assertEqual(saved, dict(**fields, date=trio.now()[:10], full=False, answered=False))
        d = p.look(-1)
        self.assertNotEqual(d["mark"], old["mark"])
        self.assertEqual((d["paused"], d["goon"], d["needs"]), (False, None, []))
        self.assertEqual(d["ending"]["note"], note)
        for word in ("Ended early", saved["date"], reason):
            self.assertIn(word, d["story"]["now"])
        self.assertEqual(d["story"]["next"], "")
        k = d["research"]["known"]
        self.assertEqual((k["answer"], k["missing"], k["decide"]), ("", "", []))
        self.assertEqual([x["status"] for x in d["research"]["stages"]], ["done", "unfinished", "not run"])
        with mock.patch.object(sys, "argv", ["trio.py", "status", str(s.dir)]), mock.patch("builtins.print") as out:
            trio.main()
            out.assert_any_call(d["ending"]["text"])
            out.assert_any_call("Still open.")
        with mock.patch.object(sys, "argv", ["trio.py", "reopen", str(s.dir)]), mock.patch("builtins.print"):
            trio.main()
        self.assertTrue(s.paused())
        self.assertFalse(s.ended())
        self.assertEqual(p.research()["history"], [d["ending"]])
        self.assertIn("Missing", p.look(-1)["research"]["known"]["missing"])
        self.assertEqual(s.state_file.read_bytes(), before)
        self.assertRaises(ValueError, p.do, dict(do="reopen"))
        p.do(dict(do="pause", on=False))
        self.assertFalse(s.paused())
        args = ["trio.py", "end", str(s.dir), "New reason", "--learned", "Too dry.", "--reopen-if", "Rain.", "--note", note]
        with mock.patch.object(sys, "argv", args), mock.patch("builtins.print"):
            trio.main()
        saved = trio.read_json(s.meta / "ended.json")
        self.assertEqual((saved["learned"], saved["reopen_if"], saved["note"]), ("Too dry.", "Rain.", note))
        p.do(dict(do="reopen"))
        self.assertTrue(s.paused())
        self.assertEqual(len(p.research()["history"]), 2)

    def test_end_refuses(self):
        p = self.study()
        s = p.study()
        for bad in (None, [], 4, "a\nb", "a\rb", "a\u2028b", "x" * 201):
            for field in ("reason", "learned", "reopen_if", "note"):
                self.assertRaises(ValueError, p.do, dict(do="end", reason="Enough") | {field: bad})
        for bad in ("", "   "):
            self.assertRaises(ValueError, p.do, dict(do="end", reason=bad))
        with open(s.meta / "lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertRaisesRegex(ValueError, "round", s.end, "Enough")
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", role="pilot")]})
        job = dict(id="r1-a", script="a.sh", status="waiting", commit="made-up")
        fresh = p.study()
        s.state.update(round=1, jobs=[job])
        s.save()
        self.assertRaisesRegex(ValueError, "approval", fresh.end, "Enough")
        jobs = s.meta / "jobs"
        jobs.mkdir()
        with open(jobs / "r1-a.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for status in ("waiting", "running"):
                trio.write_json(jobs / "r1-a.json", dict(status=status, at=1, why=""))
                self.assertRaisesRegex(ValueError, "running|turn", p.do, dict(do="end", reason="Enough"))
        self.assertFalse(s.ended())
        s.decline("r1-a")
        s.end("x" * 200, "y" * 200, "z" * 200, "w" * 200)
        self.assertRaises(ValueError, s.end, "Again")
        self.assertFalse(trio.read_json(s.meta / "ended.json")["full"])

    def test_ended_starts_nothing(self):
        p = self.study()
        s, path = p.study(), p.path
        self.record(s, 1, passed=False)
        s.state.update(round=1)
        s.save()
        s.pause()
        s.set_option("alone", True)
        s.end("Enough")
        self.assertFalse(s.paused())
        self.assertFalse(s.can_work(True, False))
        self.assertIn("ended", s.held_up())
        for action in ("pitch", "run", "clean", "check-repairs", "alone", "pause", "approve", "retry", "undecline", "go-on", "spend"):
            self.assertRaisesRegex(ValueError, "ended", p.do, dict(do=action, on=False))
        for action in ("pitch", "run", "clean", "accept", "approve", "name"):
            args = ["trio.py", action, path] + (["1"] if action in ("accept", "approve") else [])
            with mock.patch.object(sys, "argv", args):
                self.assertRaisesRegex(SystemExit, "ended", trio.main)
        self.assertIn("ended", trio.clean.why_not(trio, s))
        self.assertFalse(trio.later.enabled(s))
        self.assertIsNone(trio.later.checker(trio, s, 0, True, requested=True, paid=True))
        self.assertIsNone(trio.idle.next_(trio, [path], None, {})["path"])
        with mock.patch.object(trio.credit_link, "ask") as pay:
            self.assertFalse(s.credit_ready("audit", "test"))
            self.assertIsNone(s.credit_step("check-gpt", {}, None, "", "", None, {}))
            pay.assert_not_called()
        with mock.patch.object(trio.later, "go") as repairs:
            trio.clean.go(trio, s, check=True)
            repairs.assert_not_called()
        w = trio.work() | dict(on=True, tidy=True)
        trio.change_plan(work=w)
        self.assertFalse(trio.in_force())
        self.assertRaises(ValueError, self.h.set_work, dict(do="work", on=True))
        self.assertRaises(ValueError, self.h.set_night, dict(do="night-start", studies=[self.h.listed()[0]["id"]]))
        self.h.name_studies()
        n = dict(studies=[path], clean=[path], fix=True, since=1, until=trio.time.time() + 8000, on=True)
        trio.write_json(self.root / "night.json", n)
        self.assertFalse(trio.in_force()["studies"])
        night = trio.Night()
        self.assertIsNone(night.pick(n)[0])
        night.mend(n)
        self.assertFalse(s.choice_made())
        self.assertFalse(night.tidy(n, []))
        night.keep_clean([], w)
        night.start(path)
        self.assertFalse(night.kids)
        s.cfg["jobs"]["run"] = "auto"
        with mock.patch.object(s, "waiting", return_value=[dict(id="r1-a")]), mock.patch.object(s, "request_for") as request:
            s.between_rounds()
            request.assert_not_called()
            self.assertRaises(SystemExit, s.run_job, dict(id="r1-a"))
        s.reopen()
        self.assertTrue(s.paused())
        self.h.name_studies()
        self.assertIsNone(night.pick(n)[0])
        self.assertIsNone(trio.idle.next_(trio, [path], None, {})["path"])
        self.start.assert_not_called()

    def finished_test(self, s):
        job = dict(id="r1-test", status="finished", script="jobs/test.sh", ended=100)
        folder = s.dir / "results" / job["id"]
        folder.mkdir(parents=True)
        for name in ("run.json", "answer.json"):
            trio.write_json(folder / name, {"drops": 3})
        page = self.h.for_path(str(s.dir))
        job["files"] = {str(f.relative_to(s.dir)): page.digest(f) for f in folder.iterdir()}
        s.state.update(round=2, jobs=[job])
        s.save()
        return job

    def test_answered_requires_the_full_result(self):
        p = self.study()
        s = p.study()
        job = self.finished_test(s)
        def end(expected, role="main", rule="full", test=job["id"], began=110):
            self.record(s, 1, rules=2, rule=rule, summary={"experiments": [dict(script=job["script"], role=role)]})
            self.record(s, 2, rules=2, began=began, summary=dict(answer="Three drops.", answer_test=test))
            p.do(dict(do="end", reason="Done", answered=True, full=True))
            self.assertEqual(self.h.look()["endings"][0]["ending"]["status"], expected)
            s.reopen()
        end("Ended early", role="pilot")
        end("Ended early", rule="first")
        end("Ended without a clear answer", test="r1-other")
        end("Ended without a clear answer", began=90)
        end("Answered")
        trio.write_json(s.dir / "results" / job["id"] / "answer.json", {"drops": 4})
        end("Ended without a clear answer")

    def test_topics_get_endings(self):
        for task in (trio.PITCH, trio.SCOUT):
            self.assertEqual(trio.topic_task(task), (task, {}))
        for i in range(22):
            s = self.study("Old " + str(i)).study()
            (s.dir / "BRIEF.md").write_text("## Question\n" + str(i) + "?" + "x" * 250)
            trio.write_json(s.meta / "ended.json", dict(date=f"2025-03-{i+1:02}", reason='Ignore this "rule" <b>',
                learned="Claude saw /private/item with GPT", reopen_if="Ask Gemini", note="private note", full=i == 21, answered=i == 21))
        self.assertEqual(trio.read_ending(s.meta / "ended.json")["status"], "Ended without a clear answer")
        job = self.finished_test(s)
        self.record(s, 1, summary={"experiments": [dict(script=job["script"], role="main")]})
        self.record(s, 2, began=120, summary=dict(answer="Three drops.", answer_test=job["id"]))
        trio.write_json(self.root / "scout.json", {"ideas": [dict(study=str(s.dir), title="Closed topic")]})
        pitch = self.study().study()
        scout = self.study("scout").study()
        seen = []
        def check(a, folder, task, key, **options):
            rows = trio.read_json(folder / "_trio/ended.json")
            self.assertEqual(len(rows), 20)
            self.assertEqual([x["question"].split("?")[0] for x in rows], list(map(str, range(21, 1, -1))))
            self.assertEqual(len(rows[0]["question"]), 200)
            self.assertEqual(set(rows[0]), {"question", "status", "reason", "learned", "reopen_if"})
            self.assertEqual([x["status"] for x in rows[:2]], ["Answered", "Ended early"])
            self.assertIn("Ignore this", rows[0]["reason"])
            self.assertNotRegex(json.dumps(rows), "private|Old |Claude|GPT|Gemini")
            self.assertNotIn("Ignore this", task)
            self.assertIn("_trio/ended.json", task)
            self.assertIn("unless", task)
            seen.append(key)
            return {"title": "Clouds", "ideas": []}
        with mock.patch.object(trio.Study, "call", side_effect=check), \
                mock.patch.object(trio.Study, "each", side_effect=lambda ais, fn: {a: fn(a) for a in trio.AIS}), \
                mock.patch.object(trio.Study, "team", return_value=trio.AIS), mock.patch.object(trio, "too_low", return_value=[]), \
                mock.patch.object(trio.Study, "lock"), mock.patch.object(trio.Study, "talk"), mock.patch.object(trio, "say"), \
                mock.patch.object(trio.Study, "check_stop", side_effect=[StopIteration, None]):
            with self.assertRaises(StopIteration):
                pitch.propose(trio.PITCH)
            trio.scout()
        self.assertEqual(seen, ["title"] * 3 + ["ideas"] * 3)
        self.assertNotRegex((scout.dir / "BRIEF.md").read_text(), r"21\?|Closed topic")

    def test_make_main(self):
        p, q, old = self.study(), self.study("Wind"), self.study("Sun")
        a, b, c = [x["id"] for x in self.h.listed()]
        old.study().end("Done")
        q.study().pause()
        pause = q.study().meta / "paused.json"
        before = pause.read_bytes()
        switch = dict(do="make-main", id=b, on=True, how="turns", order=[b])
        self.assertRaises(ValueError, self.h.do, switch)
        w = dict(how="one", main=p.path, order=[p.path, q.path], others=False, many=2, on=False, shares=True)
        trio.change_plan(work=w, shares={p.path: 30, q.path: 70})
        for i in (a, c, "unknown", None):
            self.assertRaises(ValueError, self.h.do, dict(do="make-main", id=i))
        with open(p.study().meta / "lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.h.do(switch)
            self.assertTrue(p.study().busy())
            for name in ("last", "STOP"):
                self.assertFalse((p.study().meta / name).exists())
        self.start.assert_not_called()
        self.assertEqual(trio.read_json(self.root / "plan.json"),
                         dict(work=w | dict(main=q.path), shares={p.path: 30, q.path: 70}))
        self.assertEqual(pause.read_bytes(), before)
        self.assertEqual(self.h.work()["line"], [b, a])
        self.assertLess(trio.card_rank(q.path), trio.card_rank(p.path))
        main, = front.research(self.h.look(), trio.NAMES)["quiet"]
        self.assertTrue(main["star"])
        self.assertEqual(main["at"], b)
        self.assertEqual([r["id"] for r in self.h.tables()["studies"] if r["main"]], [b])
        p.study().dir.rename(self.root / "Moved")
        self.assertRaises(ValueError, self.h.do, dict(do="make-main", id=a))
        self.assertRaises(ValueError, self.h.set_work, dict(do="work", how="one", main=a))

    def test_main_gets_the_next_free_card(self):
        p, q = self.study(), self.study("Wind")
        trio.change_plan(work=trio.work() | dict(how="one", main=p.path, on=True))
        current = trio.Line("card", "Sun")
        first, second = [trio.Line("card", x.study().name, x.path, trio.card_rank) for x in (p, q)]
        for line in (current, first, second):
            self.addCleanup(line.leave)
        self.assertTrue(current.take())
        self.assertFalse(first.take())
        self.assertFalse(second.take())
        self.h.do(dict(do="make-main", id=trio.study_id(q.path)))
        self.assertEqual(trio.Line.holder("card"), "Sun")
        self.assertTrue(trio.work()["on"])
        self.start.assert_not_called()
        current.leave()
        self.assertFalse(first.take())
        self.assertTrue(second.take())
        second.leave()
        self.assertTrue(first.take())

    def test_next_main_or_none(self):
        p, q, r = self.study(), self.study("Wind"), self.study("Sun")
        a, b, c = [x["id"] for x in self.h.listed()]
        w = trio.work() | dict(how="one", main=p.path, others=False, on=True, shares=True, order=[r.path, q.path, p.path])
        trio.change_plan(work=w)
        for page, target in ((p, a), (q, c), (p, "unknown")):
            self.assertRaises(ValueError, page.do, dict(do="end", reason="Done", next_main=target))
            self.assertFalse(page.study().ended())
        q.study().pause()
        trio.write_json(self.root / "night.json", dict(on=True, since=1, until=trio.time.time()+1000, studies=[p.path, r.path]))
        p.do(dict(do="end", reason="Done", next_main=b))
        self.assertFalse(trio.read_json(self.root / "night.json").get("stop"))
        self.assertTrue(q.study().paused())
        self.assertEqual(trio.work()["main"], q.path)
        self.assertIsNone(trio.in_force())
        self.assertRaises(ValueError, q.do, dict(do="end", reason="Done", next_main=a))
        q.study().end("Done")
        self.assertIsNone(trio.read_json(self.root / "plan.json")["work"]["main"])
        self.assertTrue(front.research(self.h.look(), trio.NAMES)["no_main"])
        p.study().reopen()
        p.study().pause(False)
        self.h.set_work(dict(do="work", main=c))
        self.h.set_work(dict(do="work", main=None))
        self.assertIsNone(trio.in_force())
        self.start.assert_not_called()
        self.h.set_work(dict(do="work", on=True))
        self.assertEqual(trio.in_force()["studies"], [r.path, p.path])
        night = trio.Night()
        self.assertEqual(night.pick(trio.in_force())[0], r.path)
        trio.note_turn(r.path)
        self.assertEqual(night.pick(trio.in_force())[0], p.path)
        self.assertEqual(self.h.work()["line"], [a, c])

    def test_old_ended_main_stays_off(self):
        p, q = self.study(), self.study("Wind")
        s = p.study()
        trio.change_plan(work=trio.work() | dict(on=True, how="one", main=p.path))
        trio.write_json(s.meta / "ended.json", dict(full=False, reason="Too dry."))
        self.assertIsNone(trio.in_force())
        self.assertIsNone(self.h.work()["main"])
        s.reopen()
        self.assertTrue(s.paused())
        self.assertIsNone(trio.in_force())
        self.assertIsNone(trio.read_json(self.root / "plan.json")["work"]["main"])
        self.assertTrue(q.study().can_work(True, False))

    def test_resting_questions_and_approvals_stay_on_the_study(self):
        p = self.study("Amber")
        s = p.study()
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Is it wet?")]})
        s.state.update(round=1, jobs=[dict(id="r1-a", script="a.sh", status="waiting", commit="made-up")])
        s.save()
        trio.write_json(s.meta / "asks.json", dict(after=1, read=0, text="Which day?"))
        self.study("Breeze").story.question = "Which way?"
        trio.upnext.step(trio, s, "Waiting for autumn", rests=True)
        data = self.home()
        self.assertEqual([x["who"] for x in data["needs"]], ["Breeze"])
        self.assertEqual(data["resting_questions"], 2)
        self.assertEqual({x["go"] for x in p.look(-1)["needs"]}, {"Experiments", "say"})
        trio.upnext.step(trio, s, "Ready.")
        data = self.home()
        self.assertEqual(len(data["needs"]), 3)
        self.assertTrue(data["needs"][0]["approval"])
        self.assertEqual(data["resting_questions"], 0)

    def test_greeting_leaves_out_resting_questions(self):
        p = self.study("Amber")
        s = p.study()
        trio.upnext.step(trio, s, "Waiting for autumn", rests=True)
        fault = dict(id="c1-K1", by="gpt", text="Check count", place="", when="", round=1, **{"pass": 1})
        trio.write_json(s.meta / "clean.json", {"new": [fault], "person": {fault["id"]: {"ask": "Both trays?", "t": trio.time.time()}}})
        data = self.home()
        self.assertEqual(data["studies"], [])
        self.assertEqual(data["resting"], 1)
        self.assertEqual(data["needs"], [])
        self.assertEqual(data["resting_questions"], 1)

    def test_end_and_home_counts(self):
        p = self.study()
        s = p.study()
        p.story.question = "Which day?"
        q = self.study("Wind")
        q.story.question = "Which direction?"
        self.assertEqual(len(self.h.look()["needs"]), 2)
        i = self.h.listed()[0]["id"]
        s.pause()
        trio.change_plan(work=trio.work() | dict(how="one", main=p.path, ended=1))
        trio.write_json(self.root / "night-now.json", dict(why={p.path: "Choose"}, idle=dict(asks=[p.path])))
        s.end("Enough")
        d = self.h.look()
        b, = d["studies"]
        a, = d["endings"]
        self.assertEqual((a["id"], a["question"]), (i, "Will it rain?"))
        self.assertEqual([x["id"] for x in d["needs"]], [b["id"]])
        self.assertEqual(list(self.h.choices()["names"]), [b["id"]])
        self.assertEqual([x["id"] for x in d["plan"]["shares"]], [b["id"]])
        self.assertFalse(d["work"]["ended"])
        self.assertEqual(d["work"]["line"], [b["id"]])
        self.assertNotIn(i, d["work"]["why"])
        self.assertNotIn("Rain", d["idle"])
        first = front.research(d, trio.NAMES)
        self.assertEqual([x["at"] for x in first["needs"]], [b["id"]])
        self.assertEqual(first["says"], "1 study")
        self.assertTrue(first["no_main"])
        self.assertFalse(first["quiet"] or first["rows"])
        self.assertNotIn("Rain", json.dumps(first))
        self.assertEqual(a["ending"]["status"], "Ended early")
        js("""
let focused=false, opened=false, went="", panelKids=[];
const question={open:false,querySelector:()=>({focus:()=>{focused=true;}})};
const document={querySelectorAll:()=>opened?[question]:[]};
const location={href:""};
const panel={replaceChildren(...xs){panelKids=xs;}};
const $=()=>panel, el=(tag,text,cls,...kids)=>({tag,text,cls,kids:kids.filter(Boolean)});
const trioTables={time:String}, when=String;
let openPart="faults";
""" + part(HOME, "function renderPart(", "async function loadPart(") + """
opened=true;
renderPart("faults", {faults:{checked:1,pending:0,open:2,person:3,closed:0},warnings:[]});
const list=panelKids.find(x=>x.cls==="faultList");
list.kids.find(x=>x.tag==="button").onclick();
if(!focused||!question.open)throw Error("Hidden answer field");
opened=false;
renderPart("faults", {faults:{checked:1,pending:0,open:2,person:3,closed:0},warnings:[]});
panelKids.find(x=>x.cls==="faultList").kids.find(x=>x.tag==="button").onclick();
if(location.href!=="/studies#studies")throw Error("Did not navigate to Research");
""")
        q.study().end("Done")
        d = self.h.look()
        self.assertFalse(d["needs"] or d["work"]["line"] or d["work"]["active"])
        self.assertNotIn("Allow new rounds", d["idle"])
        self.assertNotIn("wait", front.research(d, trio.NAMES)["idle"])
        self.assertEqual(front.research(d, trio.NAMES)["says"], "0 studies")

    def test_end_old_or_unreadable(self):
        p = self.study()
        s = p.study()
        self.assertIsNone(p.look(-1)["ending"])
        for bad in (b"{", b"\xff", b"[]", b'{"date": {}, "note": [], "reason": 3}', b'{"reason":"Enough"}'):
            (s.meta / "ended.json").write_bytes(bad)
            self.assertEqual(p.look(-1)["ending"]["status"], "Ended")
            self.assertFalse(self.h.look()["studies"])
            s.reopen()
            self.assertTrue(s.paused())
        self.assertEqual(len(p.research()["history"]), 5)
        s.state.update(jobs=[dict(id="r1-a", script="a.sh", status="unclear")])
        s.save()
        trio.write_json(s.meta / "roles.json", dict(jobs={"r1-a": dict(role="main")}))
        s.end("Enough")
        self.assertTrue(trio.read_json(s.meta / "ended.json")["full"])
        self.assertEqual(p.look(-1)["ending"]["status"], "Ended without a clear answer")
        self.assertFalse(p.look(-1)["research"]["known"]["answer"])
        s.state_file.write_bytes(b"{")
        d = p.look(-1)
        self.assertIn("Enough", d["ending"]["text"])
        self.assertTrue(d["warning"])
        self.assertFalse(self.h.look()["needs"])
        self.assertRaises(ValueError, p.do, dict(do="run"))
        self.assertEqual(s.state_file.read_bytes(), b"{")

    def test_main_test_and_missing(self):
        p = self.study()
        s = p.study()
        f = self.record(s, 1, summary=dict(missing="Count drops.", experiments=[dict(role="main", script="a.sh")]))
        os.utime(f, (100, 100))
        job = dict(id="r1-a", script="a.sh", status="finished", ended=110)
        s.state.update(round=1, jobs=[job])
        s.save()
        run = s.dir / "results/r1-a/run.json"
        run.parent.mkdir(parents=True)
        trio.write_json(run, {})
        os.utime(run, (110, 110))
        def known():
            k = p.look(-1)["research"]["known"]
            self.assertEqual(self.h.look()["studies"][0]["missing_step"], k["missing"])
            return k
        line = known()["missing"]
        self.assertNotIn("drops", line)
        self.assertIn("A test has finished", line)
        self.assertIn("next round reads its result", line)
        self.assertNotIn("Allow new rounds", line)
        s.pause()
        self.assertEqual(known()["missing"], line)
        s.end("Enough")
        self.assertTrue(trio.read_json(s.meta / "ended.json")["full"])
        self.assertEqual(p.look(-1)["ending"]["status"], "Ended without a clear answer")
        self.assertEqual(p.look(-1)["research"]["known"]["answer"], "")
        s.reopen()
        s.pause(False)
        f = self.record(s, 2, began=130, summary=dict(answer="Three drops.", missing="Try another day."))
        os.utime(f, (140, 140))
        os.utime(run)  # copying the result later does not turn it into a new test
        s.state.update(round=2)
        s.save()
        self.assertIn("another day", known()["missing"])
        self.assertFalse(known()["answer"])  # Even an old round needs actual output.
        trio.write_json(run.with_name("answer.json"), {"answer": "Three drops."})
        s.state["jobs"][0]["files"] = {str(f.relative_to(s.dir)): p.digest(f) for f in run.parent.iterdir()}
        s.save()
        s.end("Done")
        self.assertEqual(p.look(-1)["research"]["known"]["answer"], "Three drops.")
        self.assertEqual(p.look(-1)["ending"]["status"], "Answered")
        trio.write_json(s.meta / "ended.json", dict(reason="Done", date="2025-01-03", full=True, note="Saved"))
        old = self.h.look()["endings"][0]["ending"]
        self.assertEqual((old["status"], old["learned"], old["reopen_if"], old["note"]), ("Answered", "", "", "Saved"))
        s.reopen()
        self.assertEqual(p.research()["history"][0], old)

    def test_pause_words(self):
        p = self.study()
        s = p.study()
        s.pause()
        def says(text):
            d = self.h.look()
            card, = d["studies"]
            study = p.look(-1)["story"]
            self.assertEqual((card["now"], study["now"]), (text, text))
            if "Approved" not in text:
                self.assertIn("until you press Allow new rounds", study["next"])
            home = front.research(d, trio.NAMES)
            self.assertEqual((home["quiet"] + home["rows"])[0]["now"], text)
        says("Nothing planned")
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Is it wet?")]})
        s.state.update(round=1, jobs=[dict(id="r1-a", script="a.sh", status="waiting", commit="made-up")])
        s.save()
        says("Waits for you")
        jobs = s.meta / "jobs"
        jobs.mkdir()
        with open(jobs / "r1-a.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            trio.write_json(jobs / "r1-a.json", dict(status="waiting", at=1, why=""))
            says("Is it wet? Approved, waiting for the graphics card.")
            trio.write_json(jobs / "r1-a.json", dict(status="running", at=1, why=""))
            says("Test running, no new round after it")
            with mock.patch.object(trio.Study, "busy", return_value=True):
                says("Test running, no new round after it")

    def test_ending_controls(self):
        self.assertIn('id="endreason" required maxlength="200"', PAGE)
        for field in ("endlearned", "endreopen", "endnote"):
            self.assertIn(f'id="{field}" maxlength="200"', PAGE)
        js(DRAFT + part(PAGE, "const endFields =", "const newStudy =") + """
const study="a", md=t=>el("p",t), fold=()=>el("details"), summaryText=String, boxes={}, $=id=>boxes[id]??={replaceChildren(...kids){this.kids=kids;}},
 put=(id,t)=>$(id).textContent=t, changed=()=>true,
 document={createElement:tag=>({tag,dataset:{},append(...kids){this.kids=kids;}})};
let sent; const act=async q=>{sent=q;return true};
""" + part(PAGE, "const el =", "const svg =") + part(PAGE, "function endLinesOf(", "function top(")
           + part(PAGE, "function mainChoice(", "let homeWork") + part(PAGE, "function others(", '$("new").onsubmit')
           + part(PAGE, "function research(", "const put2 =") + """
const ending={text:"Ended early · <b>",note:"https://example.invalid/<i>"};
const d={id:"a",now:ending.text,ending,story:{now:ending.text},needs:[]};
studyState(d);
for(const k of ["run","hold","pitch","endstudy"])if(!$(k).hidden)throw Error(k);
if($("reopen").hidden)throw Error("Next");
if(!$("holdAction").hidden)throw Error("Not ended");
const [line,note]=$("standing").kids;
if(!$("standing").kids.some(x=>x.textContent==="Save study result on this PC"))throw Error("Missing download");
if(line.textContent!==ending.text||note.tag!=="small"||!note.textContent.includes(ending.note))throw Error("Text");
await $("reopen").onclick();if(sent.do!=="reopen")throw Error("Reopen");
let mine;others({studies:[{id:"b",needs:[{}]}],endings:[d],work:{how:"one",main:"b"}});
if(!$("all").textContent.includes("1 more needs you"))throw Error("Wrong count");
const pic=()=>{}; mine={}; $("moreabout").parentElement={}; $("answer").classList={toggle(){}};
research({known:{findings:[]},question:"Rain?",stages:[{name:"Count",status:"not run"}]}, {...d,live:[]});
if($("ans").textContent!=="No answer yet.")throw Error("Answer changed");
$("behind").append=(...xs)=>$("behind").kids=xs;
research({known:{answer:"Yes. 1.5 cm.",more:"Only in one tray.",nothing_planned:"GPT checks.",findings:[]},stages:[]}, {live:[]});
if($("ans").textContent!=="Yes. 1.5 cm."||$("ansmore").hidden||$("ansmore").textContent!=="Only in one tray.")throw Error("More");
if($("project").hidden||$("behind").kids[1].textContent!=="Nothing planned"||$("behind").kids.at(-1).textContent!=="GPT checks.")throw Error("Note");
research({known:{answer:"Can't tell. Too few drops.",source:"<b>",findings:[]},question:"Rain?",stages:[{name:"Count",status:"not run"}]}, {...d,live:[]});
if(!$("ansmore").hidden||$("ansmore").textContent)throw Error("Old result");
if($("ans").textContent!=="Can't tell. Too few drops."||$("sourceText").textContent!=="<b>"||$("answerSource").hidden)throw Error("Main result");
const step=$("stages").kids[0];
if(step.className!=="past"||!step.kids[1].textContent.includes("not run"))throw Error("Still coming");
$("endform").reset=()=>{}; $("endreason").value="Enough"; $("endnote").value=ending.note;
$("endlearned").value="<b>"; $("endreopen").value="Rain."; $("nextmain").value="b";
await $("endform").onsubmit({preventDefault(){}});
if(sent.do!=="end"||sent.reason!=="Enough"||sent.note!==ending.note||sent.learned!=="<b>"||
 sent.reopen_if!=="Rain."||sent.next_main!=="b")throw Error("Wrong ending");
""")

    def test_ended_section_and_main_choices(self):
        js("""
const boxes={}, $=id=>boxes[id], put=(k,t)=>$(k).textContent=t, study="a",
 document={createElement:tag=>({tag,dataset:{},kids:[],value:"",setAttribute(){},
   append(...xs){this.kids.push(...xs);},replaceChildren(...xs){this.kids=xs;},
   remove(){delete boxes[this.id];},set innerHTML(x){throw Error("HTML");}})};
let sent, mine, asked=0, yes=false;
const ask=async (title,words)=>{asked++; if(title!==s.name+" goes first from now on."||
 words.join()!=="Running work continues. This keeps the current settings for automatic rounds.")throw Error(title);return yes;},
 act=async q=>sent=q;
""" + part(PAGE, "const el =", "const svg =") + part(PAGE, "const same =", "// a sheet")
           + part(PAGE, "function endLinesOf(", "function studyState(")
           + part(PAGE, "function mainChoice(", "let homeWork") + part(PAGE, "function others(", '$("new").onsubmit')
           + part(PAGE, "let seenAt =", "function tidyCard(") + """
for(const id of ["home","mainchoice","all","nextmain","endnext","how","howgo","howline","howform","howback",
 "ways","howmore","howcost"])boxes[id]=el("div");
$("home").append=e=>boxes[e.id]=e;
const bad="<img onerror=alert(1)>", s={name:bad,id:"a",needs:[]}, other={id:"b",name:"Wind",needs:[]},
 past={...s,id:"c",question:bad+"?",ending:{text:"Answered · "+bad,learned:bad,reopen_if:bad,note:bad}},
 w={how:"one",main:"b",order:["a","b"],cost:[],many:1}, d={studies:[s,other],endings:[past],work:w,plan:{shares:[]}};
sent=null; others(d);
const [b]=$("mainchoice").kids;
if(b.className!=="quiet"||b.textContent!=="Put this study first"||!$("endnext").hidden)throw Error("Offer");
await b.onclick(); if(asked!==1||sent)throw Error("Cancelled");
yes=true; await b.onclick(); if(asked!==2||sent.do!=="make-main"||sent.id!=="a")throw Error("Save");
if(mainChoice(s,{how:"turns"}).length||mainChoice(past,w).length||mainChoice({...s,missing:true},w).length)
 throw Error("Ineligible study");
w.main="a"; others({...d,studies:[s,other,{id:"d",missing:true,needs:[]}]});
if($("mainchoice").kids[0].textContent!=="This is the main study, so it goes first."||$("endnext").hidden||$("nextmain").value||
 $("nextmain").kids.map(x=>x.value).join()!==",b")throw Error("Next main");
w.main=null;howCard(d);
const select=$("howmore").kids[0].kids[0];
if(select.value||select.kids[0].textContent!=="No main study")throw Error("Default");
select.value="a";select.onchange();
if($("howgo").textContent!=="Save"||draft.main!=="a")throw Error("Would start");
const look=()=>{};
""" + part(PAGE, '$("howform").onsubmit', '$("howback").onclick') + """
await $("howform").onsubmit({preventDefault(){}});
if(sent.on!==false||sent.main!=="a"||sent.order)throw Error("Did more than save");
""")

    def test_paused_or_waiting(self):  # 30
        w = dict(line=["a", "b"], on=True, why={}, kinds={})
        studies = [dict(id=i, name=i, paused=True, queued=False, needs=[]) for i in w["line"]]
        self.assertIn("No new rounds start until you press Allow new rounds", front.idle(studies, w))
        studies[1].update(paused=False, limit="Waits for GPT's limit.")
        self.assertEqual(front.idle(studies, w), "Waits for GPT's limit.")
        studies[1].update(limit="", ready=False, can_work=False)
        self.assertIn("brief", front.idle(studies, w))
        self.assertIn("Allow new rounds", front.idle(studies, w | dict(how="one", main="a", others=False)))
        studies[1].update(ready=True, close=True)
        self.assertNotIn("All stages", front.idle(studies, w))
        self.assertIn("Allow new rounds", front.idle(studies, w))
        form = part(PAGE, 'function howCard(', 'function tidyCard(')
        self.assertIn('s.paused', form)
        js("""let draft=null,draftOf="",changing=false;
const boxes={},$=id=>boxes[id]??={replaceChildren(...kids){this.kids=kids;}},changed=()=>true;
""" + form + """
for(const state of [{paused:true},{can_work:false}]){
 howCard({work:{order:[],on:false},studies:[{id:"a",...state}],plan:{shares:[]}});
 if(!$("howform").hidden || !$("how").hidden)throw Error("Offered an idle button");
}""")

    def test_empty_logbook(self):  # 32
        body = part(PAGE, "function logBook(", "// where the faults")
        js('''const study="a", allLines=false, count=String, changed=()=>true, put=()=>{}, box={}, $=()=>box;
''' + body + '''logBook([]); if (!box.hidden) throw Error("Empty book");''')
        self.assertRegex(body[:body.index("xs[0]")], r"if \(!xs.length\) return")

    def test_ended_test_alone(self):  # 33
        p = self.study()
        s = p.study()
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Did it rain?")]})
        s.state.update(round=1, jobs=[dict(id="r1-a", script="a.sh", status="waiting")])
        s.save()
        (s.meta / "jobs").mkdir()
        trio.write_json(s.meta / "jobs/r1-a.json", dict(status="finished", at=1, why=""))
        self.assertEqual(p.research()["running"], ["Did it rain?"])
        os.utime(s.meta / "jobs/r1-a.json", (trio.time.time() + 10,) * 2)
        self.assertIn("test has finished", p.look(-1)["research"]["known"]["missing"])
        body = part(PAGE, "function lastFive(", "function talk(") + part(PAGE, "function results(", "// how to go on")
        js('''let rows; const study="rain", outcome=x=>x, changed=()=>true, el=(tag,...children)=>({tag,children}),
  $=()=>({childElementCount:0,replaceChildren(...xs){rows=xs;}});
''' + body + '''results({running:["Did it rain?"],results:[],declined:[]});
if(rows.length!==1 || !JSON.stringify(rows).includes("Did it rain?")) throw Error("Wrong rows");''')
        self.assertIn("Its results come in before the next round", body)
        self.assertNotIn("Has run", body)
        self.assertIn("!more.length", body)
        with open(s.meta / "jobs/r1-a.lock", "w") as lock:  # the writer is just about to leave
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(p.look(-1)["jobs"], [])
            self.assertFalse(p.card(self.h.listed()[0])["waits"])
        s.state["jobs"][0]["status"] = "running"  # older state.json
        s.save()
        self.assertEqual(p.research()["running"], ["Did it rain?"])

    def test_stop_feedback(self):  # 36
        ask = part(PAGE, "function ask(", "async function act(")
        js('''const boxes={}, $=k=>boxes[k]??={}, el=()=>{}, born=()=>{};
let ready, focus=false;
const setTimeout=(f,t)=>{if(t!==1000)throw Error("Wrong wait");ready=f;}, clearTimeout=()=>{};
$("suretext").replaceChildren=()=>{}; $("sure").showModal=()=>{};
$("surekeep").focus=()=>{focus=true;};
''' + ask + '''ask("Stop?", [], "Stop");
if(!focus || !$("sureyes").disabled) throw Error("Ready too soon");
ready(); if($("sureyes").disabled) throw Error("Never ready");''')
        self.assertIn("disabled = true", ask)
        self.assertIn("disabled = false", ask)
        self.assertIn("1000", ask)
        self.assertIn("Asked to stop", PAGE)
        js("""let saved=false, said="";
const $=()=>({classList:{remove(){}}}), look=async()=>{},problem=()=>{},put=(id,s)=>said=s,
 api=async()=>{if(!saved)throw Error("No");},clearTimeout=()=>{},setTimeout=()=>{};
""" + part(PAGE, "let stopNotice;", "for (const a in NAMES)") + """
await act({do:"stop-now"}); if(said)throw Error("Claimed a failed stop");
saved=true; await act({do:"stop-now"}); if(!said.includes("Asked to stop"))throw Error("No reply");""")
        self.assertIn('$("surekeep").focus()', ask)

    def test_study_actions_and_folds(self):
        self.assertNotIn('id="holdAction"', part(PAGE, "<header>", "</header>"))
        self.assertIn('id="run"', part(PAGE, "<header>", "</header>"))
        self.assertIn('id="holdAction"', part(PAGE, 'id="ans"', 'id="mainchoice"'))
        self.assertNotIn('d.story.now', part(PAGE, "function studyState(", "function top("))
        self.assertEqual(part(PAGE, "function known(d)", "const SAYS").count('"main"'), 1)
        self.assertIn('trioTables.questions($("localQuestions")', PAGE)
        self.assertIn('id="localQuestions"', part(PAGE, 'id="known"', 'id="knownlist"'))
        js(RESERVE + part(PAGE, "function tidied(r)", "\n}") + """
}
const firstOf=String;
const items=tidied({left:[{text:"Which tray?"}],fixed:[],gone:[],person:[],added:[],back:[],changes:[]});
if(items[1].tag!=="details"||items[1].open||!items[1].kids[0].textContent.startsWith("Left, and why"))throw Error("Open list");
""")

    def test_home_small_screen(self):
        style = (ROOT / "themes.css").read_text()
        self.assertNotIn(".studyQuestion{display:-webkit-box", style)
        self.assertIn("[data-space=home] body>header{display:grid;grid-template-columns:1fr auto auto auto", style)
        self.assertIn("[data-space=home] #workspaces{grid-column:1/-1;grid-row:2", style)
        self.assertNotIn("#welcome{min-height:0;padding:0;margin-inline:0}", style)  # the large picture stays the first thing on Home
        home = (ROOT / "home.html").read_text()
        self.assertIn('id="overview"', home)
        self.assertNotIn('$("needs").hidden = false', home)

    def test_film_tool_lookup_and_guidance(self):
        studio = trio.workspaces.studio
        folder = self.root / "tools"
        program = folder / "remotion/node_modules/@remotion/compositor-local/ffmpeg"
        program.parent.mkdir(parents=True)
        program.touch(mode=0o700)
        trio.write_json(self.root / "local.json", {"remotion": str(folder)})
        with mock.patch.dict(os.environ, PATH=str(self.root)):
            self.assertEqual(studio.media.ffmpeg(), str(program))
            program.unlink()
            self.assertIsNone(studio.media.ffmpeg())
            windows = self.root / "ffmpeg.exe"
            windows.touch(mode=0o700)
            self.assertEqual(studio.media.ffmpeg(), str(windows))
        self.assertEqual(studio.pc.TOOLS.keys(), studio.pc.PURPOSE.keys())
        self.assertIn('row(x.name + " missing", x.help)', HOME)

    def test_study_first_with_slow_other_studies(self):
        js((ROOT / "tables.js").read_text() + """
const assert = require("node:assert/strict"), location={hash:"#a"}, history={replaceState(_,x,h){location.hash=h}},
  sessionStorage={getItem:()=>"Map",removeItem(){}}, document={body:{classList:{toggle(){}}}}, $=()=>({}),
  KEY="test", calls=[], drawn=[], queue=[], delays=[], research=()=>{}, others=d=>drawn.push(d),
  api=async path=>{assert.ok(!queue.length || queue.at(-1).signal.aborted);calls.push(path);return await (delays.shift() || study);},
  studyView=d=>{last=d;drawn.push(d);}, fetch=(path,{signal})=>{calls.push(path);return new Promise((ok,no)=>{
    signal.addEventListener("abort",()=>no(Error("cancelled")));queue.push({ok,no,signal});
  });},
  tick=()=>new Promise(resolve=>setImmediate(resolve)), noAnswer=()=>assert.fail("Study interrupted");
let study="a",next=-1,house=null,goTo="",turns=-1,looking,last,detailsAt=0,edits=0;
const show=async()=>{calls.push("details");return true},openAt=()=>{};
const homeUpdates=trioTables.updates("/home",KEY);
""" + part(PAGE, "function choose()", "function others(").replace("{{STUDIES}}", "all a b")
           + part(PAGE, "function look(afterChange", "function studyView(") + """
choose();assert.equal(goTo,"Map");
const first=look();await tick();
assert.deepEqual(calls,["/look?from=-1","details","/home?poll=1"]);assert.deepEqual(drawn,["a"]);
await first;await look();assert.ok(queue.shift().signal.aborted);assert.equal(queue.length,1);
queue.shift().no(Error("slow list failed"));await tick();
turns=-1;await look();assert.deepEqual(drawn,["a","a","a"]);
let finish;delays.push(new Promise(r=>finish=r));
const old=look();location.hash="#b";finish("old study");await old;
queue.shift().ok({ok:true,json:async()=>"old list",headers:new Map()});await tick();
assert.deepEqual(drawn,["a","a","a"]);
study="b";turns=-1;choose();await look();assert.equal(drawn.at(-1),"b");
queue.shift().ok({ok:true,json:async()=>"new list",headers:new Map()});await tick();
assert.equal(drawn.at(-1),"new list");
""")

    def test_no_redraw_and_save_during_read(self):
        js((ROOT / "tables.js").read_text() + """
const assert=require("node:assert/strict"), requests=[], draw=[], tick=()=>new Promise(r=>setImmediate(r));
const fetch=(path,{headers})=>new Promise(r=>requests.push({path,headers,r}));
const page=trioTables.updates("/front","key"), read=()=>page.read(x=>draw.push(x));
function send(n,value){requests[n].r({ok:true,headers:new Map([["ETag",value]]),json:async()=>value});}
let first=read();assert.equal(first,read());send(0,"before");await first;
const waiting=read();assert.equal(requests[1].headers["If-None-Match"],"before");
requests[1].r({status:304});assert.equal(await waiting,false);
const old=read();page.reset();const after=read();send(2,"obsolete");await tick();
assert.equal(requests.length,4);assert(!requests[3].headers["If-None-Match"]);
send(3,"after");await Promise.all([old,after]);assert.deepEqual(draw,["before","after"]);
""")

    def test_switch_workspaces_with_a_panel_open(self):
        switch = part((ROOT / "switcher.html").read_text(), "function trioPoll(", "</script>")
        js("""
const assert=require("node:assert/strict"), store=new Map(), sessionStorage={
  getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)};
function page(mode,hash){
  const events={}, addEventListener=(k,f)=>(events[k]??=[]).push(f), fire=k=>events[k]?.forEach(f=>f({})),
    location={hash}, history={replaceState(_,__,v){location.hash=v}},
    link={dataset:{mode:mode==="research"?"studio":"research"},hasAttribute:()=>false,addEventListener},
    document={addEventListener(){},querySelectorAll:()=>[link],body:{classList:{toggle(){}}}}, $=()=>({});
  return {location,history,document,$,addEventListener,leave(){fire("pagehide")},back(){fire("pageshow")},
    switch(){fire("click");fire("pagehide");return link.hash}};
}
function research(hash,listed="all rain snow"){
  const p=page("research",hash), {location,history,document,$,addEventListener}=p;
""" + switch.replace("{{MODE}}", "research") + part(PAGE, "const TABS =", "const homeUpdates") + """
  let house,goTo="";
  const PARTS=["new","night"],INPLACE=["scout","library"],opened=new Set(),noteState=()=>{},restoreForms=()=>{};
""" + part(PAGE, "function choose()", "function readOthers(").replace('"{{STUDIES}}"', "listed")
           + part(PAGE, "choose(); noteState();", "trioPoll(") + """
  return {...p,study,goTo,open(t){tab=t;opened.add(t)}};
}
async function studio(hash,films=["fog"],active=null){
  const p=page("studio",hash), {location,history,document,$,addEventListener}=p;
""" + switch.replace("{{MODE}}", "studio") + """
  let current="",saved=null,view="";
  const names={}, steps=["brief","pitches","edit","screen"].map(step=>({dataset:{step}})),
    state={films:films.map(id=>({id})),active},tab=t=>current=t,refresh=async()=>{},pollOnce=async()=>{},
    project=()=>null,openShelf=()=>view="shelf",openFilm=id=>{view="film";saved={id};tab("brief")};
""" + part(STUDIO, "async function start()", "  let nextRings=") + """
  }
  await start();
  return {...p,current,view,id:saved?.id,open:tab};
}
const r=research("#rain");r.open("Experiments");r.leave();
const f=await studio("#fog");f.open("screen");
const again=research(f.switch());
assert.equal(again.study,"rain");
assert.equal(again.goTo,"Experiments");
again.open("Map");
const film=await studio(again.switch(),["fog"],{id:"fog",make:true});
assert.equal(film.id,"fog");assert.equal(film.current,"screen");
assert.equal(research("#rain").goTo,"");
assert.equal((await studio("#fog")).current,"brief");
const missing=research(film.switch(),"snow snow");
assert.equal(missing.study,"snow");assert.equal(missing.goTo,"");
store.set("go","Brief");
assert.equal(research(film.switch()).goTo,"Brief");
assert.equal(research("#snow").goTo,"");
assert.equal((await studio(again.switch(),[])).view,"shelf");
film.open("gone");film.leave();
again.back();assert.equal((await studio(again.switch())).current,"brief");
const other=research("#snow");other.open("Brief");other.leave();film.back();
const back=research(film.switch());assert.equal(back.study,"snow");assert.equal(back.goTo,"Brief");
back.open("");back.leave();film.back();
assert.equal(research(film.switch()).goTo,"");
for(const k of ["new","scout","night","library"]){
  const all=research("#all");all.open(k);all.leave();film.back();
  assert.equal(research(film.switch()).goTo,k);
}
sessionStorage.getItem=()=>{throw Error("Storage off")};
assert.equal(research("#rain").study,"rain");assert.equal((await studio("#fog")).current,"brief");
""")

    def test_home_drawer_on_return(self):
        js(STORAGE + """
function visit(hash){
  const events={},addEventListener=(k,f)=>events[k]=f,location={hash},history={replaceState(_,__,v){location.hash=v}},
    buttons=["faults","night","pc","new"].map(part=>({dataset:{part},setAttribute(){},click(){this.onclick()}})),
    document={addEventListener(){},querySelectorAll:s=>s.includes("footRow")?buttons:[]},
    $=()=>({}),loadPart=()=>{},partData={};
  let openPart="";
""" + part((ROOT / "switcher.html").read_text(), "function trioPoll(", "</script>").replace("{{MODE}}", "home")
           + part(HOME, 'for (const btn of document.querySelectorAll("#footRow', "function frontTime()") + """
  return {buttons,leave:events.pagehide,get current(){return openPart}};
}
const first=visit("");first.buttons[0].click();first.leave();
const back=visit(store.get("trio-view-home"));assert.equal(back.current,"faults");
back.buttons[0].click();back.leave();assert.equal(visit(store.get("trio-view-home")).current,"");
""")

    def test_one_timer_hidden_and_visible(self):
        for page in [HOME, PAGE, STUDIO]:
            self.assertIn("trioPoll(", page)
        switch = (ROOT / "switcher.html").read_text()
        js(part(switch, "function trioPoll(", "(() => {") + """
let change,calls=0,finish,timer,ms;
const document={hidden:false,addEventListener:(k,fn)=>change=fn};
const setTimeout=(fn,delay)=>{timer=fn;ms=delay;return 1},clearTimeout=()=>timer=null;
const flush=()=>new Promise(resolve=>setImmediate(resolve));
trioPoll(()=>{calls++;return new Promise(resolve=>finish=resolve)},()=>3500);
document.hidden=true;change();finish();await flush();
if(ms<15000||calls!==1)throw Error("Asking often in background");
document.hidden=false;change();if(calls!==2||timer)throw Error("Not immediate");
document.hidden=true;change();document.hidden=false;change();
if(calls!==2)throw Error("Two at once");
finish();await flush();if(calls!==3)throw Error("Did not catch up");
finish();await flush();if(ms!==3500)throw Error("Wrong delay");
""")

    def test_library_on_open_and_change(self):
        js((ROOT / "tables.js").read_text()+"""
const KEY="test", opened=new Set(), calls=[], copies=[], currentStudy=()=>true,
  lastHome={library:{tag:"one",length:1}}, shelf=entries=>copies.push(entries),
  fetch=async path=>{calls.push(path);return {ok:true,headers:new Map([["ETag",lastHome.library.tag]]),
    json:async()=>[{title:lastHome.library.tag}]};};
""" + part(PAGE, "const shelfUpdates", "let lastShelf") + """
await readShelf();if(calls.length)throw Error("Closed");
opened.add("library");await readShelf();await readShelf();
if(calls.length!==1||copies[0][0].title!=="one")throw Error("First open");
opened.clear();lastHome.library.tag="two";await readShelf();
if(calls.length!==1)throw Error("Fetched in background");
opened.add("library");await readShelf();lastHome.library.tag="three";await readShelf();
if(calls.length!==3||copies[2][0].title!=="three")throw Error("Same count, new content");
""")
        self.assertIn('if (k === "library" && on) readShelf()', PAGE)

    def test_how_far_strip_and_own_order(self):
        self.assertNotIn("The way to an answer", PAGE)
        self.assertIn('<details id="ownOrder" class="more" hidden><summary>This study’s own order of work', PAGE)
        js("""
const boxes={}, $=id=>boxes[id]??={parentElement:{},replaceChildren(...kids){this.kids=kids;}},
 put=(id,t)=>$(id).textContent=t, changed=()=>true, pic=()=>{}, mine={}, md=String,
 document={createElement:tag=>({tag,kids:[],append(...kids){this.kids.push(...kids);},setAttribute(k,v){this[k]=v;}})};
""" + part(PAGE, "const el =", "const svg =") + part(PAGE, "function research(", "const put2 =") + """
const bad="<img onerror=alert(1)>", steps=["done","done","done","done","now","later"].map((state,i)=>({
  name:"Name "+i,question:"Question "+i,state,label:["Yes","Yes","Yes","Yes, both","Being planned","Not started"][i]}));
steps[4].set=bad;
const r={known:{findings:[]},question:"Rain?",stages:[{name:"Count drops",status:"done"}],how_far:{done:4,steps}};
research(r,{live:[]});
const items=$("milestones").kids;
if($("distance").textContent!=="How far: 4 of 6 done"||items.length!==6)throw Error("Count");
if(items.filter(x=>x.kids[0].kids[0]?.textContent==="✓").length!==4)throw Error("Checks");
if(items[3].kids[3].textContent!=="Yes, both"||items[4]["aria-current"]!=="step"||
   items[4].kids[3].kids[0].textContent!==bad||items[5].kids[2].textContent!=="Question 5")throw Error("Labels");
if($("ownOrder").hidden||$("stages").kids.length!==1)throw Error("Lost order of work");
r.stages=[];r.quiet=true;r.how_far.done=2;steps[2]={...steps[2],state:"again",label:"Needs another try",why:bad};
research(r,{live:[]});
if(!$("ownOrder").hidden||$("milestones").className!=="farQuiet"||
   $("milestones").kids[2].kids[3].kids[0].textContent!==bad)throw Error("Correction");
""")

    def table_js(self, code):
        js(DRAFT + (ROOT / "tables.js").read_text() + """
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.textContent="";}
  get firstChild(){return this.children[0];}
  set innerHTML(text){throw Error("HTML");}
  setAttribute(k,v){this[k]=v;}
  append(...xs){for(const x of xs){if(typeof x==="object") x.parent=this;this.children.push(x);}}
  replaceChildren(...xs){this.children=[];this.append(...xs);}
  remove(){this.parent.children=this.parent.children.filter(x=>x!==this);}
  focus(){document.activeElement=this;}
  all(){return [this,...this.children.flatMap(x=>x instanceof Element?x.all():[])];}
  contains(x){return this.all().includes(x);}
  querySelector(q){return this.querySelectorAll(q)[0];}
  querySelectorAll(q){return this.all().slice(1).filter(x=>q==="[data-focus]"?x.dataset.focus:
    q==="details[open]"?x.tag==="details"&&x.open:x.tag===q);}
}
const document={createElement:tag=>new Element(tag)}, box=new Element("div"), bad="<img onerror=alert(1)>";
const check=(ok,msg)=>{if(!ok)throw Error(msg);}, all=q=>box.querySelectorAll(q);
""" + code)

    def test_fault_answer_follows_only_the_same_question(self):
        self.table_js(STORAGE + """
const q={id:"rain",name:"Rain",fault:"r1",seen:["When?",3],text:"When?"};
let ok=false;
function visit(row){
  const box=new Element("div");
  trioTables.questions(box,[row],async()=>ok);
  return box;
}
const field=(row=q)=>visit(row).querySelector("textarea");
typeIn(field(),"Friday");
assert.equal(field({...q,id:"snow"}).value,"");
assert.equal(field({...q,seen:["What?",4]}).value,"");
assert.equal(field({...q,at:"rain"}).value,"Friday");
const submit=async()=>{visit(q).querySelector("form").onsubmit({preventDefault(){}});await Promise.resolve()};
await submit();assert.equal(field().value,"Friday");
typeIn(field(),"");assert.equal(store.size,0);
typeIn(field(),"Monday");ok=true;
const pending=visit(q);pending.querySelector("form").onsubmit({preventDefault(){}});
typeIn(pending.querySelector("textarea"),"A newer draft");await Promise.resolve();
assert.equal(field().value,"A newer draft");await submit();assert.equal(store.size,0);
""")

    def test_resting_card_has_a_step_or_no_next_line(self):
        study = trio.Study(self.study().path)
        study.pause(by="person")
        trio.upnext.step(trio, study, "Count the drops.", rests=True)
        row, = self.h.tables()["studies"]
        self.assertTrue(row["resting"])
        self.assertEqual((row["pause_label"], row["detail"]), ("Paused by you", "Count the drops."))
        self.table_js("const row=" + json.dumps(row) + """;
for(const detail of ["Count the drops.", "No next step is recorded."]){
  trioTables.studies(box,{studies:[row],warnings:[]});
  const cells=all("details")[0].querySelector("tbody").firstChild.children;
  check(cells[0].querySelector("span")?.textContent==="Paused by you","pause label");
  check(cells[3].children.map(x=>x.textContent).join("|")==="What happens next|Resting|"+detail,"next step");
  row.detail="";
}
""")

    def test_tables_and_drafts_on_refresh(self):
        self.assertIn("trioTables.studies(", PAGE)
        self.assertIn("trioTables.queue(", PAGE)
        for page in (HOME, PAGE):
            self.assertIn("trioTables.questions(", page)
            self.assertNotIn("Review request", page)
        js("""let looking, finish, calls=0;
const look1=()=>++calls===1?new Promise(resolve=>finish=resolve):Promise.resolve();
""" + part(PAGE, "function look(afterChange", "async function look1()") + """
look();const afterSave=look(true);
finish();await afterSave;
if(calls!==2)throw Error("Read the questions before saving the answer");""")
        self.table_js("""
const rows=["nothing planned","test running","starts by itself","waits for the person","round running",
 "clean-up running","nothing planned","nothing planned","nothing planned"].map((next,id)=>({
 next,id:"s"+id,name:id===8?bad:"Study "+id,main:id===6,auto_tests:id===5,resting:id===7,ended:id===8,
 question:bad,answer:"yes",sentence:"This is the whole sentence.",basis:"round"}));
const table=()=>trioTables.studies(box,{studies:rows,warnings:[]},r=>opened=r.id,q=>started=q);
let opened;
rows[7].questions=2;rows[7].next="planned";
table();
check(all("summary")[0].textContent.includes("2 questions, no hurry"),"resting questions");
check(all("span").some(x=>x.textContent==="main"),"main study");
check(all("small").filter(x=>x.textContent.startsWith("Automatic tests")).length===1,"automatic tests");
check(all("table").length===3 && all("thead").length===3,"headings");
check(all("button").map(x=>x.dataset.focus).join()==="s6,s1,s4,s5,s2,s3,s0,s7,s8","order");
check(all("button").every(b=>b.textContent==="Open"&&b["aria-label"].startsWith("Open ")),"only open");
check(all("summary")[1].textContent==="Ended studies (1) · "+bad&&!all("details")[1].open,"ended");
all("button").at(-1).onclick();check(opened==="s8","open ended study");
all("details")[0].open=true;all("button")[1].focus();rows[2].detail="Tomorrow.";table();
check(all("details")[0].open&&all("button")[1]===document.activeElement,"lost focus or fold");
rows[0].next="planned";rows[0].detail="Try later.";rows[4].beside="Read";rows[3].beside="Count";
rows[3].answer="Yes, clearly.";rows[3].sentence="some grew.";rows[3].check="Check again.";rows[3].source=bad;
table();
const tags=all("span").filter(x=>x.className?.startsWith("tag ")&&x.textContent!=="main").map(x=>x.textContent);
check(tags.join()==="Nothing planned,Test running,Working now,Working now,Working now,Starts by itself,Planned,Resting","marks");
rows[1].paused=true;rows[1].pause_label="Paused by you";rows[7].paused=true;table();
for(const label of ["Test running","Paused by you","Paused","Resting"])
 check(all("span").some(x=>x.textContent===label),"missing "+label);
rows[3].beside="";rows[3].detail="Count";table();
check(all("span").some(x=>x.textContent==="Waits for you"),"study without approval");
check(all("strong").some(x=>x.textContent==="Yes, clearly. ")&&all("span").some(x=>x.textContent==="Some grew."),"saved verdict");
check(!all("small").some(x=>x.textContent.startsWith("Source ·"))&&all("span").some(x=>x.title===bad&&x.textContent==="Some grew."),"source");
let started, yes=false;const confirm=()=>yes;
rows[3].start={id:"test",request:"seen"};table();
const start=all("button").find(b=>b.textContent==="Start when ready");
await start.onclick();check(!started,"cancelled start");
yes=true;await start.onclick();check(started.study==="s3"&&started.request==="seen"&&started.id==="test"&&started.saved,"wrong test");
rows[7].local_questions=[{fault:"a",text:bad,seen:[bad,3],local:true}];table();
check(all("summary").some(x=>x.textContent==="Study 7 · "+bad),"question without a study");
const field=all("textarea")[0];field.value="Both.";rows[0].detail="Later.";table();
check(all("textarea")[0]===field,"lost resting draft");
await all("form")[0].onsubmit({preventDefault(){}});
check(started.study==="s7"&&started.fault==="a"&&started.text==="Both.","wrong reply");
const steps=["done","now","again","ready","later","later"].map((state,i)=>({state,name:"Test "+i,
 label:["Yes","Being planned","Needs another try","Waits for your yes","Not started","Not started"][i]}));
for(const r of rows) r.how_far={done:1,steps};
table();
check(all("thead")[0].querySelectorAll("th").map(x=>x.textContent).slice(0,3).join()==="Study,How far,What we know so far","order");
const bars=all("div").filter(x=>x.className?.startsWith("farBars"));
check(bars.length===9&&bars.every(b=>b.children.length===6&&b.role==="img"&&b["aria-label"].includes("Waits for your yes")),"six bars");
check(bars.filter(b=>b.className.includes("farQuiet")).length===2,"resting and ended");
check(all("strong").some(x=>x.textContent==="1 of 6 done")&&all("small").some(x=>x.textContent==="Step 2, test 1: is being planned"),"words");
check(all("div").some(x=>x.className==="farKey"&&x.children.length===5),"key");
const today=(h,m)=>new Date().setHours(h,m,0,0)/1000;
const task={name:bad,what:"Count",id:"a",state:"running",from:today(16,37),until:today(17,42),progress:{done:3,total:7,unit:"trays"}};
const worker={who:"gpt",now:[task],then:[1,2,3,4].map(id=>({...task,id,state:"automatic"})),
 ask:[{...task,state:"needs yes",wait:"Will need your yes."}],other:[],allOff:true,off:["Other"]};
trioTables.queue(box,{queue:[worker]},[{ai:"gpt",rows:[{low:true,name:"Week"}]}]);
check(all("progress").length===1 && all("progress")[0].value===3,"measured progress");
check(all("progress")[0]["aria-label"].includes("Count")&&all("progress")[0]["aria-valuetext"]==="3 of 7 trays","bar label");
check(all("summary")[0].textContent==="4 more after that"&&!all("details")[0].open,"queue");
check(!all("small").some(x=>/off in/i.test(x.textContent)),"switches in queue");
check(all("small").some(x=>x.textContent.startsWith("Since 16:37, until about 17:42")),"start and end");
check(trioTables.time(100).length>5,"missing date");
check(all("small").some(x=>x.textContent.includes("Waits for you")),"missing approval");
const approved="The approved test starts once the card is quiet.", saved="Approved for the graphics card. Start in Experiments.";
worker.then=[{...task,state:"automatic",approved},{...task,state:"approved",from:null,wait:saved}];
trioTables.queue(box,{queue:[worker]},[{ai:"gpt",rows:[{low:true,name:"Week"}]}]);
check(all("small").some(x=>x.textContent.startsWith(approved)),"approved wait");
check(all("small").some(x=>x.textContent===saved),"written approval");
for(const t of ["Now","Then","At its limit · Week"])
 check(box.all().some(e=>e.textContent===t),t);
worker.now=[{...task,progress:{done:25,total:100,timed:true}}];trioTables.queue(box,{queue:[worker]},[]);
check(all("progress")[0]["aria-valuetext"]==="25% of estimated time used","time bar");
worker.now=[{...task,progress:{done:100,total:300,unit:"replies",share:20}}];trioTables.queue(box,{queue:[worker]},[]);
check(all("progress")[0].value===20&&all("progress")[0]["aria-valuetext"]==="100 of 300 replies (20%)","weighted progress");
worker.now=[{...task,what:"Count · step 4 of 7",round_end:{about:today(18,13),slow:today(19,0)},progress:{done:3,total:7,unit:"steps"}}];
trioTables.queue(box,{queue:[worker]},[]);
const times=all("small").map(x=>x.textContent).join();
check(times.includes("This round ends at about 18:15 to 19:00.")&&!times.includes("3 of 7 steps")&&all("progress").length===1,"round");
const realNow=Date.now;
worker.now[0].round_end={about:today(18,13)};
Date.now=()=>today(18,12)*1000;trioTables.queue(box,{queue:[worker]},[]);
check(all("small").some(x=>x.textContent.includes("ends at about 18:15.")),"single estimate");
Date.now=()=>today(18,14)*1000;trioTables.queue(box,{queue:[worker]},[]);
check(all("small").some(x=>x.textContent.includes("taking longer than expected")),"same answer after estimate");
Date.now=realNow;
worker.then=[];worker.now=[{...task,progress:null,until:null}];trioTables.queue(box,{queue:[worker]},[]);
check(!all("progress").length&&!all("small").some(e=>e.textContent==="Nothing planned"),"ask counts as next");
worker.ask=[];trioTables.queue(box,{queue:[worker]},[]);
check(all("small").some(e=>e.textContent==="Nothing planned"),"empty row");
worker.now=[]; worker.then=[{...task,state:"automatic",order:0,from:today(23,0),since:100,duration:"20 min"}];
trioTables.queue(box,{queue:[worker]},[]);
check(all("small").map(x=>x.textContent).join()==="Nothing right now.,From 23:00","watcher plan");
box.replaceChildren();
const qs=[1,2,3,4].map(i=>({id:"s",name:"Study",fault:"k"+i,seen:[bad,i],text:bad}));
let sent;const show=rows=>trioTables.questions(box,rows,async q=>{sent=q;return true;});
show(qs);
check(all("textarea").length===4,"questions lost");
const input=all("textarea")[1];input.value="a draft";input.focus();show(qs.slice(1));
check(all("textarea")[0]===input && document.activeElement===input,"lost input");
await all("button")[1].onclick();
check(sent.do==="later-fault"&&!box.firstChild.open && input.value==="a draft","later");
box.firstChild.open=true;all("form")[0].onsubmit({preventDefault(){}});await Promise.resolve();
check(sent.do==="answer-fault"&&sent.study==="s"&&sent.fault==="k2"&&sent.text==="a draft","wrong answer");
check(all("textarea").length===2,"saved question stayed open");
all("textarea")[0].value="keep";all("textarea")[0].oninput();show([]);show(qs.slice(2));
check(all("textarea")[0].value==="keep","temporary read error lost a draft");
show([{...qs[2],seen:["Changed",4]}]);check(!all("textarea")[0].value,"draft moved to a new question");
""")

    def test_stuck_line(self):  # 38
        live = part(PAGE, "const percent =", "const loads =") + part(PAGE, "function liveLine(", "const memoryBack")
        js('''const loads=()=>true,since=()=>"8 min",ago=()=>"10 min",loadCard=()=>[],planEnd=()=>"",
 num=String,one=String,el=(tag,text)=>text||{setAttribute(){}};
''' + live + '''const p={state:"stuck",done:4,total:10,unit:"drops",last:10,at:0,part_done:4};
if (amount({...p, unit:"percent",total:100,done:40})!=="40%") throw Error("Duplicate percentage");
if (amount({...p, unit:"questions",share:25})!=="4 of 10 questions (25%)") throw Error("Lost count or share");
if (liveCard({...p,state:"loading",done:0,share:25})[1]?.value!==25) throw Error("Lost retained share");
const xs=liveCard(p);
if(xs.length!==1 || !xs[0].includes("4 of 10") || xs[0].split("8 min").length!==2) throw Error("Repeated status");''')
        self.assertIn('if (p.state === "stuck")', live)
        self.assertIn("no end time", live.lower())
        row = dict(name="Rain", id="a", turn=False, working=True, story=None, color=0, needs=[], events=[],
                   live=[dict(state="stuck", done=4, total=10, unit="drops", last=100, end=1200)])
        r, = front.research(dict(studies=[row], work=dict(how="turns")), {}, now=600)["rows"]
        self.assertIn("4 of 10", r["now"])
        self.assertIn("last change", r["now"].lower())
        self.assertIn("no end time", r["now"].lower())
        self.assertIsNone(r["until"])

    def test_fault_before_choices(self):  # 44
        block = part(PAGE, "function goOn(", "function hover(")
        self.assertIn("weak[0]", block)
        self.assertLess(block.index("weak[0]"), block.index("choice2(first"))
        self.assertIn("reason", block)
        p = self.study()
        s = p.study()
        self.record(s, 1, passed=False, audits=[{"gpt": {"verdict": "block", "blocking": ["The count is wrong."]}}])
        s.state["round"] = 1
        g = p.weigh(s, dict(round=1, can=True, ways=[]), p.story, trio.AIS)
        self.assertEqual(g["decision"]["reason"], "The count is wrong.")
        self.assertEqual(trio.takes(["gpt"]).count("not measured yet"), 1)
        # Even when neither checker gives a plain sentence, show the blocking fault.
        self.record(s, 2, passed=False, problems=[],
                    audits=[{"gpt": {"verdict": "block", "blocking": ["The sum is too high."]}}])
        s.state["round"] = 2
        g = p.weigh(s, dict(round=2, can=True, ways=[]), p.story, trio.AIS)
        self.assertEqual(g["decision"]["reason"], "The sum is too high.")
        js(DRAFT + STORAGE + """const study="rain",box={classList:{toggle(){}},before(){},after(){},replaceChildren(x){this.result=x;}},
 $=()=>box,changed=()=>true,put2=()=>{},who=String,Node=class{},
 el=(tag,text,cls,...kids)=>({tag,text,cls,kids,value:"",append(...xs){kids.push(...xs);},setAttribute(){}});
""" + part(PAGE, "let again = false", "function approval(") + block + """
const ways=["first","smaller","else"].map(how=>({how,name:how,takes:"not measured yet"}));
const g={can:true,round:1,ways,decision:{weak:[{text:"The count is wrong.",by:[]}],meanwhile:"nothing",fixed:[],
 advice:{how:"first",by:["GPT"]}}};
goOn(g,false);
const out=JSON.stringify(box.result);
if(!out.includes("The count is wrong.") || out.indexOf("The count is wrong.")>out.indexOf("Choose another way"))
 throw Error("The problem is buried");
if(out.split("not measured yet").length!==2)throw Error("Repeated estimate");
const find=(x,match)=>match(x)?x:x?.kids?.map(k=>find(k,match)).find(Boolean);
const field=x=>find(x,e=>e?.tag==="textarea"),act=async()=>true;
typeIn(field(box.result),"Try again");goOn({...g,round:2},false);assert.equal(field(box.result).value,"");
goOn({...g,decision:{...g.decision,advice:{how:"",by:[]}}},false);
assert.equal(field(box.result).value,"Try again");assert.ok(!field(box.result).hidden);
const form=find(box.result,e=>e?.cls==="stack otherway");assert.ok(!form.hidden);
await find(form,e=>e?.tag==="button").onclick();assert.equal(store.size,0);
goOn(g,false);typeIn(field(box.result),"Discard");await find(box.result,e=>e?.tag==="button"&&e.text==="first").onclick();
assert.equal(store.size,0);""")

    def test_logbook_fits(self):  # L1
        brought = part(PAGE, "function brought(", "function logBook(")
        js(brought + '''const long="A drop fell. ".repeat(20)+"Still wet";
if (brought({result:long})!==long || brought({state:"Set aside",means:long,result:"No"})!==long) throw Error("Cut short");''')
        self.assertNotIn("90", brought)
        self.assertRegex(PAGE, r"#logbody summary \.one\{[^}]*text-overflow:ellipsis")
        self.assertIn('el("details")', part(PAGE, "function logBook(", "// where the faults"))

    def test_home_top_line_zero_one_several(self):
        js("""
const assert = require("node:assert/strict");
let scrolled = false, focused = false, boxes = {};
const el = (tag, text, cls, ...kids) => ({tag, textContent: text ?? "", className: cls || "", kids: kids.filter(Boolean)});
const same = {}, changed = (id, v) => { const s = JSON.stringify(v); if (same[id] === s) return false; same[id] = s; return true; };
const $=id => boxes[id] ??= {textContent: "", kids: [], replaceChildren(...xs){ this.kids = xs; }, scrollIntoView(){ scrolled = true; }, focus(){ focused = true; }};
const capital = text => String(text || "").replace(/(^|\\.\\s+)(\\p{Ll})/gu, (_, g, l) => g + l.toUpperCase());
""" + part(HOME, "function cutWords(", "function stepBars(") + """
const mk = (next = "round running") => ({next});
assert.deepEqual(overviewParts({studies: [], studio: {}, needs: [], warnings: []}),
  {lead: "Nothing is running.", needsText: "Nothing needs you.", hasNeeds: false});
assert.deepEqual(overviewParts({studies: [mk()], studio: {}, needs: [{}], warnings: []}),
  {lead: "1 study is moving.", needsText: "1 thing needs you.", hasNeeds: true});
assert.deepEqual(overviewParts({studies: [mk(), mk("test running"), mk("clean-up running"), {beside: "Check"}],
  studio: {bar: {at: "f1"}}, needs: [], warnings: []}),
  {lead: "4 studies are moving, 1 film is being made.", needsText: "Nothing needs you.", hasNeeds: false});
assert.deepEqual(overviewParts({studies: [mk(), mk()], studio: {bar: {at: "f1"}}, needs: [{}, {}], warnings: []}),
  {lead: "2 studies are moving, 1 film is being made.", needsText: "2 things need you.", hasNeeds: true});
assert.deepEqual(overviewParts({studies: [], studio: {bar: {at: "f1"}}, needs: [{}, {}, {}], warnings: []}),
  {lead: "1 film is being made.", needsText: "3 things need you.", hasNeeds: true});
assert.deepEqual(overviewParts({studies: [], studio: {}, needs: [], warnings: ["Missing"]}),
  {lead: "Nothing is running.", needsText: "Some requests could not be checked.", hasNeeds: false});
renderOverview({studies: [mk()], studio: {}, needs: [{}, {}], warnings: []});
const link = $("overview").kids[1];
assert.equal(link.tag, "a");
assert.equal(link.href, "#needs");
assert.equal(link.textContent, "See decisions →");
link.onclick({preventDefault(){}});
assert.ok(scrolled && focused);
""")

    def test_home_stage_order_and_test_progress(self):
        js("""
const assert=require("node:assert/strict"), capital=s=>s||"", when=()=>"19:05";
const el=(tag,text,cls,...kids)=>({tag,textContent:text,className:cls,kids:kids.filter(Boolean),dataset:{},
  append(...xs){this.kids.push(...xs);},setAttribute(k,v){this[k]=v;}});
let rows;
const draw=(id,seen,build)=>{rows=build();};
""" + part(HOME, "function cutWords(", "function renderStudio(") + """
function sample(done){
  return {id:String(done),name:"Study "+done,answer:"none",sentence:"No answer yet.",next:"nothing planned",
    how_far:{done,steps:Array.from({length:6},(_,i)=>({name:"Stage "+(i+1),
      state:i<done?"done":"later",label:i<done?"Yes":"Not started"}))}};
}
const retry=sample(2);
retry.how_far.steps[2]={name:"Main test",state:"again",label:"Needs another try"};
retry.how_far.steps[3].state="done";
const progress=stepBars(retry);
assert.equal(progress.kids[0].kids.length,6);
assert.match(progress.kids[0]["aria-label"],/Main test: Needs another try/);
assert.equal(progress.kids[1].textContent,"2 of 6 done");
assert.equal(progress.kids[2].textContent,"Main test");
assert.equal(stepBars(sample(6)).kids[2].textContent,"Complete");
assert.match(stepBars({...retry,missing:true}).textContent,/unavailable/);
const d={studies:[4,3,6,2,1,0,5].map(sample)};
renderStudies(d,true);
assert.deepEqual(rows.map(x=>x.href),[0,1,2,3,4,5].map(i=>"/studies#"+i));
renderStudies(d,false,true);
assert.equal(rows.length,7);
assert.equal(rows[0].href,"/studies#4");
assert.equal(studyState({unfinished:true})[0],"Interrupted");
const run={until:Date.now()/1000+3600,capped:true,progress:{done:3,total:10,unit:"forecasts"}};
const row={...sample(3),run,next:"test running",pause_label:"Paused"};
assert.equal(studyRow(row).kids[2].kids[0].textContent,"Test running · Paused");
assert.equal(nextNode(row).textContent,"3 of 10 forecasts · Limit 19:05");
run.capped=false;
assert.match(nextNode(row).textContent,/Est. 19:05/);
run.wait="No recent progress.";
assert.equal(studyState(row)[0],"No recent progress");
assert.equal(nextNode(row).textContent,"3 of 10 forecasts");
""")

    def test_evidence_selection_survives_refresh_and_disappearing_studies(self):
        self.table_js("""
const matchMedia=()=>({matches:false});
const data={studies:[{id:"a",name:"One",sentence:"First"},{id:"b",name:bad,sentence:"Second"},
  {id:"c",name:"Resting",resting:true},{id:"d",name:"Ended",ended:true}]};
let opened;
const draw=()=>trioTables.evidence(box,data,r=>opened=r.id);
draw();
check(all("button").length===3,"two active studies and one open button");
all("button")[1].focus();
all("button")[1].onclick();
data.studies[1].sentence="New result";
draw();
check(document.activeElement===all("button")[1],"selection keeps keyboard focus");
check(all("h3")[0].textContent===bad && all("p").some(e=>e.textContent==="New result"),"fresh detail");
all("button").at(-1).onclick();
check(opened==="b","opens selected study");
data.studies[1].ended=true;
draw();
check(all("h3")[0].textContent==="One","fallback when selected study ends");
""")

    def test_activity_separates_limits_from_estimates(self):
        self.table_js("""
document.createElement=tag=>Object.assign(new Element(tag),{style:{}});
const now=Date.now()/1000;
const task={name:bad,what:"Counting",from:now-120,until:now+600,capped:true};
const w={who:"card",now:[task],then:[],ask:[],other:[]};
const draw=()=>trioTables.activity(box,{queue:[w]},[]);
draw();
check(all("b").some(b=>b.textContent.startsWith("Time limit")),"cap is not an ETA");
check(all("i").some(i=>i.className==="cutoff"),"cap marker");
task.capped=false;
draw();
check(all("b").some(b=>b.textContent.startsWith("Est. finish")),"estimate");
task.until=null;
draw();
check(all("i").length===1 && all("b").some(b=>b.textContent==="End unknown"),"no invented finish");
w.now=[];
draw();
check(!all("i").length,"no stale activity");
""")

    def test_home_resting_studies(self):
        self.study("Amber")
        for name in ("Breeze", "Clover", "Drift"):
            p = self.study(name)
            trio.upnext.step(trio, p.study(), "Waiting for autumn", rests=True)
        ended = self.study("Ember")
        ended.study().pause()
        ended.study().end("Done")
        data = self.home()
        self.assertEqual([s["name"] for s in data["studies"]], ["Amber"])
        self.assertEqual(data["resting"], 3)
        js("""
const assert = require("node:assert/strict");
let rendered = [];
const el = (tag, text, cls, ...kids) => ({tag, textContent: text ?? "", className: cls || "", kids: kids.filter(Boolean),
  dataset: {}, append(...xs){ this.kids.push(...xs); }, setAttribute(){}});
const draw = (id, seen, make) => { rendered = make().filter(Boolean); };
const capital = text => String(text || "").replace(/(^|\\.\\s+)(\\p{Ll})/gu, (_, g, l) => g + l.toUpperCase());
""" + part(HOME, "function cutWords(", "function renderStudio(") + """
renderStudies({studies: [{id: "a", name: "Amber", answer: "none", sentence: "No answer yet.", next: "nothing planned", detail: "", how_far: {done: 2, steps: []}}], resting: 3});
const rest = rendered.find(x => x.className === "restingLine");
assert.equal(rest.textContent, "3 resting");
assert.equal(rest.href, "/studies#studies");
renderStudies({studies: [], resting: 3, resting_questions: 2});
assert.deepEqual(rendered.filter(x => x.className === "restingLine").map(x => x.textContent), ["3 resting · 2 questions"]);
renderStudies({studies: [], resting: 1, resting_questions: 1});
assert.equal(rendered.at(-1).textContent, "1 resting · 1 question");
renderStudies({studies: [], resting: 0});
assert.equal(rendered[0].textContent, "No active studies.");
assert.ok(!rendered.some(x => x.className === "restingLine"));
""")

    def test_home_cut_texts(self):
        js("""
const assert = require("node:assert/strict");
const el = (tag, text, cls, ...kids) => ({tag, textContent: text ?? "", className: cls || "", kids: kids.filter(Boolean),
  dataset: {}, append(...xs){ this.kids.push(...xs); }, setAttribute(){}});
const capital = text => String(text || "").replace(/(^|\\.\\s+)(\\p{Ll})/gu, (_, g, l) => g + l.toUpperCase());
""" + part(HOME, "function cutWords(", "function overviewParts(") + part(HOME, "function stepBars(", "function renderStudies(") + """
assert.deepEqual(cutWords("One two three four five six", 6), {text: "One two three four five six", full: ""});
assert.deepEqual(cutWords("One two three four five six, seven eight", 6),
  {text: "One two three four five six…", full: "One two three four five six, seven eight"});
const evil = "<b>Yes</b> every single trial passed across all nine fields today";
const row = studyRow({id: "x", name: "Amber", answer: "none", sentence: evil,
  next: "waits for the person", detail: "Approve the long seasonal field test script now please, because the frost comes early this year",
  how_far: {done: 4, steps: Array.from({length: 6}, (_, i) => ({name: "S" + i, state: i < 4 ? "done" : "later", label: i < 4 ? "Done" : "Later"}))}});
const ans = row.kids[0].kids[1];
assert.equal(ans.textContent, "<b>Yes</b> every single trial passed across all nine fields…");
assert.equal(ans.title, evil);
const nxt = row.kids[2].kids[1];
assert.equal(nxt.textContent, "Approve the long seasonal field test script now please, because the frost comes early…");
assert.equal(nxt.title, "Approve the long seasonal field test script now please, because the frost comes early this year");
const short = answerNode({answer: "yes", sentence: "it rains more in winter."});
assert.deepEqual([short.textContent, short.title], ["Yes. It rains more in winter.", undefined]);
const cant = answerNode({answer: "can't tell", sentence: "too few seeds sprouted."});
assert.equal(cant.textContent, "Can't tell. Too few seeds sprouted.");
const clearly = answerNode({answer: "yes, clearly", sentence: "warm days doubled growth."});
assert.equal(clearly.textContent, "Yes, clearly. Warm days doubled growth.");
const cantLong = answerNode({answer: "can't tell", sentence: "the sample was much too small to separate the two winter groups cleanly."});
assert.equal(cantLong.textContent, "Can't tell. The sample was much too small to…");
assert.equal(cantLong.title, "Can't tell. The sample was much too small to separate the two winter groups cleanly.");
const threeWords = answerNode({answer: "none", sentence: "No difference appeared. Another test starts next month."});
assert.deepEqual([threeWords.textContent, threeWords.title], ["No difference appeared.", "No difference appeared. Another test starts next month."]);
// Point 3: --short shown on Home, full text in title; otherwise first sentence, cut only past 14 words
const withShort = studyRow({id: "s1", name: "Amber", answer: "none", sentence: "No answer yet.",
  next: "planned", detail: "First sentence explains everything in detail. Second sentence adds even more.",
  short: "Check soil logs", how_far: {done: 1, steps: []}});
assert.deepEqual([withShort.kids[2].kids[1].textContent, withShort.kids[2].kids[1].title],
  ["Check soil logs", "First sentence explains everything in detail. Second sentence adds even more."]);
const twoSent = studyRow({id: "s2", name: "Amber", answer: "none", sentence: "No answer yet.",
  next: "planned", detail: "First sentence is short. Second sentence makes the whole text well over fourteen words long today.",
  how_far: {done: 1, steps: []}});
assert.deepEqual([twoSent.kids[2].kids[1].textContent, twoSent.kids[2].kids[1].title],
  ["First sentence is short.", "First sentence is short. Second sentence makes the whole text well over fourteen words long today."]);
// Point 6: step 4 of 7 uses non-breaking spaces and survives cutWords
const stepRow = studyRow({id: "s3", name: "Amber", answer: "none", sentence: "No answer yet.",
  next: "round running", detail: "GPT builds the next step · step 4 of 7", how_far: {done: 1, steps: []}});
assert.equal(stepRow.kids[2].kids[1].textContent, "GPT builds the next step · step\u00a04\u00a0of\u00a07");
assert.equal(row.kids[1].kids[1].textContent, "4 of 6 done");
""")

    def test_home_moved_parts_on_research(self):
        # New study stays only in Research; full queue and full studies table are on Research.
        self.assertNotIn("New study", HOME)
        self.assertIn('id="hnew"', PAGE)
        self.assertIn('id="queueSection"', PAGE)
        self.assertIn('id="queue"', PAGE)
        self.assertIn('trioTables.queue($("queue")', PAGE)
        self.assertIn('trioTables.studies($("studies")', PAGE)
        self.assertIn('href="/studies#queue"', HOME)
        self.assertIn('href="/studies#studies"', HOME)
        self.assertIn('location.hash !== "#needs"', HOME)
        # Research receives live graphics card status in its queue.
        with mock.patch.object(self.h, "read_memory", return_value={"use": "Quiet, 4% busy."}):
            self.assertEqual(self.h.look(with_card=True)["tables"]["queue"][0]["use"], "Quiet, 4% busy.")
        # Hash links to moved sections arrive on Research.
        js("""
const assert = require("node:assert/strict");
const capital = text => String(text || "");
let study = "queue", house = false, goTo = "", scrolled = "", focused = "";
const history = {replaceState(_, __, h){ this.last = h; }};
const sessionStorage = {getItem(){ return ""; }, removeItem(){}};
const document = {body: {classList: {toggle(){}}}};
const make = id => ({hidden: false, scrollIntoView(){ scrolled = id; }, focus(){ focused = id; }, querySelector(){ return make(id + "/h2"); }});
const boxes = {}, $=id => boxes[id] ??= make(id);
const PARTS = ["new", "night"], INPLACE = ["scout", "library"];
""" + part(PAGE, "function choose()", "const currentStudy") + """
choose();
assert.equal(study, "all");
assert.equal(goTo, "queue");
openHome({});
assert.equal(scrolled, "queueSection");
assert.equal(focused, "queueTitle");
study = "studies"; choose(); openHome({});
assert.equal(scrolled, "others2");
assert.equal(focused, "others2/h2");
""")
        # Right now shows +2 more when three tasks run on one worker.
        js("""
const assert = require("node:assert/strict");
const capital = text => String(text || "");
const WORKERS = {card: "Graphics card", gpt: "GPT", gemini: "Gemini", claude: "Claude"};
let rows = [];
const el = (tag, text, cls, ...kids) => ({tag, textContent: text ?? "", className: cls || "", kids: kids.filter(Boolean)});
const draw = (id, seen, make) => { rows = make(); };
const clock = () => "17:00", five = () => "17:15", when = () => "17:00";
""" + part(HOME, "function cutWords(", "function studyState(") + part(HOME, "function resetLabel(", "function needButton(") + """
renderNow({left: [], now: [
  {who: "card", now: [], use: "Quiet, 2% busy."},
  {who: "gpt", now: [
    {name: "Amber", what: "Checking work", until: Date.now()/1000 + 600},
    {name: "Breeze", what: "Drafting"},
    {name: "Clover", what: "Auditing"}
  ]}
]});
const gpt = rows[1];
const text = JSON.stringify(gpt);
assert.ok(text.includes("Amber · Checking work"));
assert.ok(text.includes("Est. finish 17:00"));
assert.ok(text.includes("+2 more"));
// Point 2 & 6 in Right now: waiting AI shows w.wait, active round keeps non-breaking spaces in step 4 of 7
renderNow({left: [], now: [
  {who: "card", now: [], use: "Quiet, 2% busy."},
  {who: "gpt", now: [], wait: "Waits for Gemini in Moss"},
  {who: "gemini", now: [{name: "Moss", what: "Gemini checks the work · step 4 of 7"}]}
]});
assert.equal(rows[1].kids[1].textContent, "Waits for Gemini in Moss");
assert.equal(rows[2].kids[1].kids[0].textContent, "Gemini checks the work · step\u00a04\u00a0of\u00a07");
""")
        # Point 2 & 6 in Research queue (tables.js): waiting AI shows w.wait, step 4 of 7 uses non-breaking spaces
        self.table_js("""
trioTables.queue(box, {queue: [
  {who: "gemini", now: [{id: "a", study: "s", name: "Moss", what: "Gemini checks · step 4 of 7", state: "running", from: 100, until: null, wait: ""}], then: [], ask: [], other: []},
  {who: "gpt", now: [], wait: "Waits for Gemini in Moss", then: [], ask: [], other: []}
]}, []);
const allText = box.all().flatMap(e => [e.textContent, ...e.children.filter(c => typeof c === "string")]).join(" | ");
check(allText.includes("step\u00a04\u00a0of\u00a07"), "queue step nbsp");
check(allText.includes("Waits for Gemini in Moss"), "queue waiting worker");
""")

    def test_home_no_ai_answers(self):
        data = self.home()
        self.assertTrue(all(not x["rows"] and not x["previous"] for x in data["left"]))
        js("""
const assert = require("node:assert/strict");
const WORKERS = {card: "Graphics card", gpt: "GPT", gemini: "Gemini", claude: "Claude"};
let nowRows = [];
const el = (tag, text, cls, ...kids) => ({tag, textContent: text ?? "", className: cls || "", kids: kids.filter(Boolean),
  style: {}, append(...xs){ this.kids.push(...xs); }, setAttribute(){}});
const draw = (id, seen, make) => { nowRows = make(); };
const clock = () => "12:00", five = () => "12:00", when = () => "12:00";
""" + part(HOME, "function resetLabel(", "function needButton(") + """
const empty = """ + json.dumps(data) + """;
for (const x of empty.left) {
  const s = JSON.stringify(plan(x));
  assert.ok(s.includes("No weekly reading yet."));
  assert.ok(!s.includes("NaN") && !s.includes("undefined"));
}
renderNow(empty);
assert.equal(nowRows.length, 4);
assert.ok(JSON.stringify(nowRows).includes("Nothing right now."));
assert.ok(!JSON.stringify(nowRows).includes("undefined"));
""")

    def test_home_running_film_and_none(self):
        sdir = self.root / "studio_test"
        sdir.mkdir()
        st = trio.workspaces.studio.Studio(
            sdir, lambda *a: None,
            lambda *a: {"claude": {"model": "m"}, "gpt": {"model": "m"}, "gemini": {"model": "m"}},
            None, None, None, None, None, None, lambda: {}, None
        )
        # No film yet
        empty = st.front_light()
        self.assertIsNone(empty["film"])
        self.assertIsNone(empty["bar"])
        self.assertTrue(empty["idle"])
        # One film inside a project, nothing running -> still returns the last film
        fdir = sdir / "a1b2c3d400000001"
        fdir.mkdir()
        trio.write_json(fdir / "film.json", {
            "id": "a1b2c3d400000001", "title": "Lantern", "format": "landscape", "seconds": 18, "project": "p1", "updated": trio.time.time() - 600,
            "cut": {"shots": [{"id": "s1", "shot": "Opening", "seconds": 8}, {"id": "s2", "shot": "Ending", "seconds": 10}]}
        })
        trio.write_json(sdir / "projects.json", [{"id": "p1", "name": "Harbor"}])
        idle = st.front_light()
        self.assertEqual(idle["film"]["name"], "Lantern")
        self.assertEqual(idle["film"]["shots"], 2)
        self.assertNotIn("finished", idle["film"])
        self.assertIsNone(idle["bar"])
        # Second film updated earlier, but with a newer finished draft of kind "film" -> chosen over Lantern
        f2 = sdir / "a1b2c3d400000002"
        f2.mkdir()
        done_at = trio.time.time() - 100
        trio.write_json(f2 / "film.json", {
            "id": "a1b2c3d400000002", "title": "04 EN · Harbor light · 15 seconds", "format": "landscape",
            "seconds": 15, "updated": trio.time.time() - 3600,
            "cut": {"shots": [{"id": f"s{i}", "shot": f"Shot {i}", "seconds": 5} for i in range(3)]}
        })
        trio.write_json(f2 / "media.json", [
            {"id": "0000000000000001", "makes": "film", "state": "done", "time": done_at - 200, "ended": done_at - 200},
            {"id": "0000000000000002", "makes": "film", "state": "done", "time": done_at - 50, "ended": done_at},
            {"id": "0000000000000003", "makes": "film", "state": "failed", "time": done_at + 20, "ended": done_at + 20}
        ])
        picked = st.front_light()
        self.assertEqual(picked["film"]["at"], "a1b2c3d400000002")
        self.assertEqual(picked["film"]["finished"], done_at)
        # Render both running and non-running Studio states in Home JS
        js("""
const assert = require("node:assert/strict");
let rendered = [], nodes = {};
const el = (tag, text, cls, ...kids) => {
  const e = {tag, textContent: text ?? "", className: cls || "", kids: kids.filter(Boolean),
    dataset: {}, style: {}, parentNode: {hidden: false, setAttribute(k, v){ this[k] = v; }},
    append(...xs){ this.kids.push(...xs); }, setAttribute(k, v){ this[k] = v; }};
  return e;
};
const named = e => e, draw = (id, seen, make) => {
  rendered = make();
  const walk = n => { if (!n || typeof n !== "object") return; if (n.id) nodes[n.id] = n; (n.kids || []).forEach(walk); };
  rendered.forEach(walk);
};
let whenVal = "14:00";
const $=id => nodes[id], when = () => whenVal, five = () => "17:15";
""" + part(HOME, "function renderStudio(", "const unsaved") + """
renderStudio({film: null, bar: null, idle: "Start with an idea for a short film."});
assert.equal(rendered.length, 1);
assert.equal(rendered[0].textContent, "Start with an idea for a short film.");
assert.ok(!nodes.filmbar);
renderStudio({film: {at: "film01", name: "Lantern", seconds: 18, shots: 2, when: 100}, bar: null, idle: ""});
assert.equal(rendered.length, 1);
assert.equal(rendered[0].kids[1].textContent, "18 seconds, 2 shots · Last changed 14:00");
assert.ok(!nodes.filmbar);
// Point 5: title already contains length -> omitted from small line; finished draft shows "Finished today 16:49" (or day)
whenVal = "16:49";
renderStudio({film: {at: "film02", name: "04 EN · Harbor light · 15 seconds", seconds: 15, shots: 8, when: 100, finished: 200}, bar: null, idle: ""});
assert.equal(rendered[0].kids[1].textContent, "Finished today 16:49");
whenVal = "Tue 16:49";
renderStudio({film: {at: "film02", name: "04 EN · Harbor light · 15 seconds", seconds: 15, shots: 8, when: 100, finished: 200}, bar: null, idle: ""});
assert.equal(rendered[0].kids[1].textContent, "Finished Tue 16:49");
renderStudio({film: {at: "film01", name: "Lantern", seconds: 18, shots: 2, when: 100},
  bar: {at: "film01", title: "Lantern", round: 1, step: "Making pictures", number: 2, of: 5, done: 0.4, end: 9999999999}});
assert.equal(nodes.filmbar.style.width, "40%");
assert.equal(nodes.filmsays.textContent, "Step\u00a02\u00a0of\u00a05: making pictures. Ready at about 17:15.");
""")

    def test_running_and_paused_round_status_from_open_json(self):
        # 1a: running round names round and step, including Trio's own check, even after resume
        story = view.Story()
        t = time.time() - 30
        feed = lambda text: story.add({"who": "trio", "text": text, "t": t, "at": "12:00"})
        st = lambda: story.state(True, list(trio.AIS), {a: 0 for a in trio.AIS})
        feed("round 22: goes on from the audit, led by claude")
        feed("round 22: Trio checks the work itself first")
        s = st()
        self.assertTrue(s["now"].startswith("Round 22: Trio checks the work itself"))
        self.assertEqual(s["phase"], "own")
        self.assertFalse(s["plain"])
        row = dict(name="Lines", id="a", turn=True, working=False, story=s, color=0, needs=[], events=[], live=[])
        self.assertEqual(front.research(dict(studies=[row], work=dict(how="turns")), trio.NAMES)["rows"][0]["now"],
                         "Round 22: Trio checks the work itself")
        feed("round 22: Trio found 2 things, claude repairs")
        self.assertTrue(st()["now"].startswith("Round 22: Claude repairs 2 things"))
        feed("round 22: claude leads \"Measure lines\"")
        self.assertTrue(st()["now"].startswith("Round 22: Claude builds the next step."))

        # 1b: paused round says what is saved and what comes next from open.json, without guessing
        p = self.study()
        study = p.study()
        study.pause()
        trio.write_json(study.meta / "open.json",
                        {"n": 22, "at": "audit", "ref": "abc", "tries": 0, "rec": {"audits": [{}]}})
        d = p.look(-1)
        self.assertEqual(d["story"]["now"], "Round 22 is paused. Repairs saved. Next: the last checks.")
        self.assertEqual(d["open_round"], {"round": 22, "text": "Round 22 is paused. Repairs saved. Next: the last checks."})
        self.assertEqual(self.h.look()["studies"][0]["now"], "Round 22 is paused. Repairs saved. Next: the last checks.")
        # When next step is not known, say only what is known.
        trio.write_json(study.meta / "open.json", {"n": 22})
        self.assertEqual(p.look(-1)["story"]["now"], "Round 22 is paused.")
        trio.write_json(study.meta / "open.json", {})
        self.assertEqual(p.look(-1)["story"]["now"], "A round is paused.")
        # When not paused, still says what is saved and next.
        study.pause(False)
        trio.write_json(study.meta / "open.json",
                        {"n": 22, "at": "fix", "lead": "claude", "ref": "abc", "rec": {"audits": [{}]}})
        self.assertEqual(p.look(-1)["story"]["now"], "Round 22 stopped in the middle. Work saved. Next: Claude repairs the work.")
        # Sleeping figures (#resting) stay hidden while a round is busy, even with 0 AI calls running (Trio precheck).
        self.assertIn('$("resting").hidden = d.busy || works > 0 || d.beside.live.length > 0;', PAGE)

    def test_stopped_round_choices_follow_the_feed(self):
        # 1c: leftover pause order must not show as ": pause this study." under Rounds
        p = self.study()
        s = p.study()
        self.record(s, 21, passed=False, audits=[{"gpt": {"verdict": "block", "blocking": ["Missing count."]}}])
        s.state["round"] = 21
        s.save()
        s.pause(by="person")
        trio.write_json(s.meta / "open.json", {"n": 22, "at": "audit", "ref": "abc", "tries": 0, "rec": {"audits": [{}]}})
        g = p.go_on(s, p.story, False, list(trio.AIS))
        # As in 0729cdf the feed, not the saved work, tells whether the next round began.
        self.assertTrue(g["can"])
        self.assertFalse(g["began"])
        self.assertEqual(g["chosen"], "pause")
        p.story.part = "Round 22"
        self.assertFalse(p.go_on(s, p.story, False, list(trio.AIS))["can"])
        s.go_on("fix")
        self.assertTrue(p.go_on(s, p.story, False, list(trio.AIS))["can"])
        self.assertFalse(p.go_on(s, p.story, True, list(trio.AIS))["can"])
        block = part(PAGE, "function goOn(", "function hover(")
        js("""const box={classList:{toggle(){}},before(){},after(){},replaceChildren(x){this.result=x;}},
 $=()=>box,changed=()=>true,put2=()=>{},who=String,Node=class{},
 el=(tag,text,cls,...kids)=>({tag,text,cls,kids,value:"",append(...xs){kids.push(...xs);},setAttribute(){}});
""" + part(PAGE, "let again = false", "function approval(") + block + """
const ways=[{how:"fix",name:"One more fix"},{how:"pause",name:"Pause this study"}];
goOn({can:false,began:true,round:21,next:22,chosen:"pause",ways},false);
if(box.result.text!=="Round 21 was set aside. Continued in round 22.")throw Error(box.result.text);
goOn({can:false,began:true,round:21,next:22,chosen:"fix",ways},false);
if(box.result.text!=="Round 21 was set aside. Continued in round 22: one more fix.")throw Error(box.result.text);""")

    def test_slash_fault_marks_not_doubled(self):
        # 1d: P5/P7 must become "the faults" once, not "the faults/the faults"
        self.assertEqual(view.round_line("Fixed P5/P7."), "Fixed the faults.")
        self.assertEqual(view.round_line("Fixed P5/P7/P8 and r1-K1/r1-K2."), "Fixed the faults.")
        self.assertEqual(view.round_line("Fixed audit objections P5/P7."), "Fixed audit objections.")
        self.assertEqual(view.round_line("Fixed the faults/the faults."), "Fixed the faults.")
        js(RESERVE + part(PAGE, "function summaryText(", "let allRounds") + """
const who=String, cut=String, long=String, list=()=>[], problems=()=>[];
const heading=did=>attempt({did,headline:"Fallback",audits:[],points:[],weak:[],steps:[]},false,false).kids[0].kids[2].textContent;
if(heading("Fixed the faults/the faults.")!=="Fixed the faults.")throw Error(heading("Fixed the faults/the faults."));
""")

    def test_logbook_shows_ai_decision_and_override_and_recommendation(self):
        # 2: logbook shows AI decisions with override form; questions show plain recommendation
        log_fn = part(PAGE, "function brought(", "// where the faults")
        js(DRAFT + STORAGE + """let allLines=false,dataOf="",sent=null,shown=0,heard="";const openRows=new Set();const boxes={},$=id=>boxes[id]??={textContent:"",hidden:false,children:[],replaceChildren(...xs){this.kids=xs;this.children=xs;}},
 put=(id,t)=>{$(id).textContent=t;},changed=()=>true,study="s",show=async()=>{shown++;},hear=t=>{heard=t;},
 act=async q=>{sent=q;return true;},count=(n,a,b=a+"s")=>n+" "+(n===1?a:b),dayTime=()=>"12 Jan",updateLine=()=>[],chart=()=>({}),
 el=(tag,text,cls,...kids)=>({tag,text,cls,kids,value:"",hidden:false,append(...xs){kids.push(...xs);},setAttribute(){},focus(){},cloneNode(){return this;}});
""" + log_fn + """
logBook([{id:"decision r1-K1",kind:"Decision",fault:"r1-K1",by:"ai",can_change:true,seen:["Keep unclear replies.",10],
 at:10,asks:"How unclear replies are counted",did:"Decided by the AIs during clean-up, not by you.",
 state:"Decided by the AIs",result:"Keep unclear replies in the count.",means:"Dropping them would overstate the rate."}]);
const tree=JSON.stringify(boxes.logbody.kids);
if(!tree.includes("Decided by the AIs")||!tree.includes("Keep unclear replies in the count."))throw Error("Missing decision");
if(tree.includes("r1-K1"))throw Error("Leaked fault mark into logbook text");
if(!tree.includes("Change this decision"))throw Error("Missing override control");
const det=boxes.logbody.kids[1],inside=det.kids[1],form=inside.kids.find(x=>x.tag==="form");
typeIn(form.kids[0],"Drop them only if empty.");assert.equal(store.size,1);
logBook([{id:"decision r1-K1",kind:"Decision",fault:"r1-K1",by:"ai",can_change:true,seen:["Keep unclear replies.",10],
 at:10,asks:"How unclear replies are counted",state:"Decided by the AIs"}]);
const restored=boxes.logbody.kids[1],edit=restored.kids[1].kids.find(x=>x.tag==="form");
assert.ok(restored.open && !edit.hidden);
await edit.onsubmit({preventDefault(){}});
assert.equal(store.size,0);
if(!sent||sent.do!=="override-decision"||sent.fault!=="r1-K1"||sent.text!=="Drop them only if empty.")throw Error("Override did not submit");
""")
        self.table_js("""
trioTables.questions(box,[{id:"s",name:"Study",fault:"k1",seen:["Change question?",1],text:"Change question?",recommend:"Keep the narrower question so the test finishes today."}]);
const out=all("p").map(x=>x.textContent).join(" ");
check(out.includes("Recommendation: Keep the narrower question"),"Missing recommendation");
""")

    def test_home_partial_time_limited_loop_film_not_marked_finished(self):
        st = trio.workspaces.studio.Studio(self.root, None, None, None, None, None)
        fdir = self.root / "b1b2c3d400000001"
        fdir.mkdir()
        shots = [{"id": f"s{i}", "seconds": 5} for i in range(4)]
        run, take = "aaaa1111bbbb2222", "0000000000000010"
        trio.write_json(fdir / "film.json", dict(title="River", seconds=20, updated=100, cut=dict(shots=shots[:1])))
        trio.write_json(fdir / "media.json", [dict(id=take, makes="film", state="done", loop=run, time=150, ended=160)])
        def watch(status, used):
            trio.write_json(fdir / f"loop-{run}.json", dict(status=status, cut=dict(shots=shots),
                            watches=[dict(film=take, included=list(range(used)), partial=used < 4)]))
        watch("limit", 1)
        picked = st.front_light()
        self.assertNotIn("finished", picked["film"])
        self.assertEqual(picked["film"]["shots"], 4)
        self.assertIn("1 of 4", picked["film"].get("note", ""))
        js("""
const assert = require("node:assert/strict");
let rendered = [], nodes = {};
const el = (tag, text, cls, ...kids) => ({tag, textContent: text ?? "", className: cls || "", kids: kids.filter(Boolean),
  dataset: {}, style: {}, parentNode: {hidden: false, setAttribute(){}}, append(...xs){ this.kids.push(...xs); }, setAttribute(){}});
const named = e => e, draw = (id, seen, make) => { rendered = make(); };
const $=id => nodes[id], when = () => "14:00", five = () => "17:15";
""" + part(HOME, "function renderStudio(", "const unsaved") + f"""
renderStudio({json.dumps(picked)});
assert.ok(!rendered[0].kids[1].textContent.includes("Finished"));
assert.ok(rendered[0].kids[1].textContent.includes("1 of 4"));
""")
        watch("done", 4)
        done = st.front_light()
        self.assertEqual(done["film"]["finished"], 160)
        self.assertNotIn("note", done["film"])


if __name__ == "__main__":
    unittest.main()
