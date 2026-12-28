"""Offline checks for what the three pages say and do. No server or real studies."""
import fcntl, json, os, shutil, subprocess, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import temporary
import front, trio

HOME, PAGE, STUDIO = [(ROOT / f).read_text() for f in ("home.html", "page.html", "studio.html")]


def part(page, start, end):
    return page[page.index(start):page.index(end, page.index(start))]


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
    replaceChildren(...xs){this.kids=xs;},focus(){document.activeElement=this;}};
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
        self.h = trio.Home(None)
        self.h.limits.refresh = lambda *a: None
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

    def test_settings_in_header(self):  # 27
        self.assertNotIn("#settings>div{max-width:calc(100vw", (ROOT / "themes.css").read_text())
        self.assertRegex(PAGE, r"header\{[^}]*position:relative")
        self.assertNotIn("#settings{position:relative}", PAGE)
        self.assertRegex(PAGE, r"#settings>div\{[^}]*right:0;[^}]*max-width:100%")

    def test_last_reading_beside_warning(self):
        js(RESERVE + part(HOME, "function plan(x)", "function needButton(") + """
const clock=t=>"time"+t;
const card=JSON.stringify(plan({...x,warning:"Try again",previous:[{name:"Week",left:13,read:41}]}));
for(const word of ["Try again","Old","13%","time41"])if(!card.includes(word))throw Error(word);
if(card.includes("Low:")||card.includes("Runs out"))throw Error("Treated as current");
""")
        js(RESERVE + part(PAGE, "const usableLimits =", "function limits(") + """
const clockAt=t=>"time"+t, a="gpt", fable=true, failed={failed:true,warning:"Try again",at:0,
 windows:{Week:41,"5-hour":81},rows:[{name:"Week",left:0},{name:"5-hour",left:40},{name:"other",left:null}]};
if(usableLimits(failed).length)throw Error("Used a failed reading");
function quick(x) {
""" + part(PAGE, "    const visible = (x?.rows", '    return el("section", null, a, kid') + """
 return rows;
}
for(const rows of [allLimits(a,failed),quick(failed)]) {
 const words=JSON.stringify(rows);
 for(const word of ["Try again","Old","0%","40%","time41","time81"])if(!words.includes(word))throw Error(word);
 if(words.includes("other")||words.includes("Low:"))throw Error("Not an old reading");
}
""")

    def test_night_ignores_failed_readings(self):
        js(part(PAGE, "const usableLimits =", "// everything that is known") + """
const boxes={}, $=id=>boxes[id]??={replaceChildren(...kids){this.kids=kids;}},
 put=(id,t)=>$(id).text=t, el=(tag,text,cls,...kids)=>({tag,text,kids,dataset:{}}),
 NAMES={gpt:"GPT",claude:"Claude"}, who=a=>NAMES[a], showParts=()=>{}, nightRows=()=>{}, nightFaults=()=>{},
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
        draw = part(HOME, "function draw1()", "async function look()")
        js(RESERVE + part(HOME, "function reserve(" if "function reserve(" in HOME else "async function keep(", "function needButton(")
           + "function draw1(){const d=last;" + next(line for line in draw.splitlines() if 'draw("left"' in line) + "}"
           + """draw1(); const b=find("button"); b.focus(); b.onclick();
const input=find("input");
if(!input||document.activeElement!==input) throw Error("No focused field");
input.value=42; input.onkeydown({key:"Escape",preventDefault(){}});
if(find("input")||!find("button").textContent.includes("20%")) throw Error("Did not cancel");""")
        self.assertNotIn('editing && $("left").contains(document.activeElement)', draw)
        self.assertIn('querySelector("input")', draw)
        edit = part(HOME, "function plan(x)", "const rows = x.rows")
        self.assertLess(edit.index("draw1()"), edit.index("i.focus()"))
        self.assertIn('"Escape"', HOME)
        self.assertIn('"Enter"', HOME)

    def test_reserve_reply(self):  # 28
        self.assertNotIn('await keep(x.ai, +i.value); s.textContent = "% ✓"', HOME)
        field = part(HOME, "function reserve(", "function plan(x)")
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
        self.assertGreaterEqual(HOME.count("reserve(x"), 3)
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
 unseen=()=>({fresh:{rounds:[]}}),saw=()=>{},show=()=>{},api=async path=>path;
""" + part(PAGE, 'let data = null, dataOf', 'async function show()') + part(PAGE, 'let allRounds =', '// The paper page') + """
summary({rounds:Array.from({length:50},(_,i)=>({round:65-i,passed:true})),total:65,passed:63,accepted:1,
 cheaper:{rounds:2,blocked:1},main:{rounds:63,blocked:2}});
if(!box.rows.some(x=>x.text?.includes("2 rounds, 1 blocked")))throw Error("Missed the older counts");
if(!box.rndsay.startsWith("Latest 50 of 65. 63 of 65 passed"))throw Error("Wrong count");
if(await load()!=="/research")throw Error("Loaded all at once");
box.rows.find(x=>x.text==="Load 15 older rounds").onclick();
if(!allRounds || await load()!=="/research?older=1")throw Error("No earlier rounds");""")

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
        p.do(dict(do="end", reason=reason, note=note, full=True))
        saved = trio.read_json(s.meta / "ended.json")
        self.assertEqual(saved, dict(reason=reason, note=note, date=trio.now()[:10], full=False))
        d = p.look(-1)
        self.assertNotEqual(d["mark"], old["mark"])
        self.assertEqual((d["paused"], d["goon"], d["needs"]), (False, None, []))
        self.assertEqual(d["ending"]["note"], note)
        for word in ("Ended early", saved["date"], reason):
            self.assertIn(word, d["story"]["now"])
        self.assertEqual(d["story"]["next"], "")
        k = d["research"]["known"]
        self.assertEqual((k["answer"], k["missing"], k["decide"]), ("", "", []))
        self.assertEqual([x["status"] for x in d["research"]["stages"]], ["done", "not run", "not run"])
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
        with mock.patch.object(sys, "argv", ["trio.py", "end", str(s.dir), "New reason", "--note", note]), mock.patch("builtins.print"):
            trio.main()
        p.do(dict(do="reopen"))
        self.assertTrue(s.paused())
        self.assertEqual(len(p.research()["history"]), 2)

    def test_end_refuses(self):
        p = self.study()
        s = p.study()
        for bad in (None, [], 4, "a\nb", "a\rb", "a\u2028b", "x" * 201):
            self.assertRaises(ValueError, p.do, dict(do="end", reason=bad))
            self.assertRaises(ValueError, p.do, dict(do="end", reason="Enough", note=bad))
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
        s.end("x" * 200, "y" * 200)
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
        a, b = d["studies"]
        self.assertEqual([x["id"] for x in d["needs"]], [b["id"]])
        self.assertEqual((a["needs"], a["paused"], a["waits"], a["can_work"]), ([], False, False, False))
        self.assertFalse(d["work"]["ended"])
        self.assertEqual(d["work"]["line"], [b["id"]])
        self.assertNotIn(i, d["work"]["why"])
        self.assertNotIn("Rain", d["idle"])
        first = front.research(d, trio.NAMES)
        self.assertEqual([x["at"] for x in first["needs"]], [b["id"]])
        self.assertEqual(first["quiet"][0]["now"], a["now"])
        self.assertIn("Ended early", a["now"])
        self.assertIn("Enough", a["now"])
        self.assertFalse(first["rows"])
        js("""const card=""" + json.dumps(first) + """;
card.key="research";
const box={}, $=()=>box, draw=()=>{}, greet=()=>{}, signal=()=>null, emblem=()=>null,
 link=()=>({dataset:{},style:{setProperty(){}},append(...kids){this.kids=kids;}}),
 el=(tag,text,cls,...kids)=>({tag,text,kids});
""" + part(HOME, "function welcome(", "function mode(") + part(HOME, "function rowLink(", "let nickname") + """
welcome({modes:[card],needs:card.needs});
if(box.textContent!=="1 item needs you")throw Error(box.textContent);
const line=JSON.stringify(rowLink(card,card.quiet[0]));
if(line.includes("Waiting")||!line.includes("Ended early")||!line.includes("Enough"))throw Error(line);
""")
        q.study().end("Done")
        d = self.h.look()
        self.assertFalse(d["needs"] or d["work"]["line"] or d["work"]["active"])
        self.assertNotIn("Go on", d["idle"])
        self.assertNotIn("wait", front.research(d, trio.NAMES)["idle"])

    def test_end_old_or_unreadable(self):
        p = self.study()
        s = p.study()
        self.assertIsNone(p.look(-1)["ending"])
        for bad in (b"{", b"\xff", b"[]", b'{"date": {}, "note": [], "reason": 3}', b'{"reason":"Enough"}'):
            (s.meta / "ended.json").write_bytes(bad)
            self.assertTrue(p.look(-1)["ending"]["text"].startswith("Ended"))
            self.assertFalse(self.h.look()["studies"][0]["can_work"])
            s.reopen()
            self.assertTrue(s.paused())
        self.assertEqual(len(p.research()["history"]), 5)
        s.state.update(jobs=[dict(id="r1-a", script="a.sh", status="unclear")])
        s.save()
        trio.write_json(s.meta / "roles.json", dict(jobs={"r1-a": dict(role="main")}))
        s.end("Enough")
        self.assertTrue(trio.read_json(s.meta / "ended.json")["full"])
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
        job = dict(id="r1-a", script="a.sh", status="finished")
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
        self.assertNotIn("Go on", line)
        s.pause()
        self.assertIn("when you press Go on", known()["missing"])
        s.end("Enough")
        self.assertTrue(trio.read_json(s.meta / "ended.json")["full"])
        self.assertTrue(p.look(-1)["story"]["now"].startswith("Ended ·"))
        self.assertEqual(known()["answer"], "")
        s.reopen()
        s.pause(False)
        f = self.record(s, 2, began=130, summary=dict(answer="Three drops.", missing="Try another day."))
        os.utime(f, (140, 140))
        s.state.update(round=2)
        s.save()
        self.assertIn("another day", known()["missing"])
        s.end("Done")
        self.assertEqual(known()["answer"], "Three drops.")

    def test_pause_words(self):
        p = self.study()
        s = p.study()
        s.pause()
        def says(text):
            d = self.h.look()
            card, = d["studies"]
            study = p.look(-1)["story"]
            self.assertEqual((card["now"], study["now"]), (text, text))
            self.assertIn("until you press Go on", study["next"])
            home = front.research(d, trio.NAMES)
            self.assertEqual((home["quiet"] + home["rows"])[0]["now"], text)
        says("Nothing planned")
        self.record(s, 1, summary={"experiments": [dict(script="a.sh", asks="Is it wet?")]})
        s.state.update(round=1, jobs=[dict(id="r1-a", script="a.sh", status="waiting", commit="made-up")])
        s.save()
        says("Next step waits for you")
        jobs = s.meta / "jobs"
        jobs.mkdir()
        with open(jobs / "r1-a.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            trio.write_json(jobs / "r1-a.json", dict(status="waiting", at=1, why=""))
            says("Approved test waits for its turn")
            trio.write_json(jobs / "r1-a.json", dict(status="running", at=1, why=""))
            says("Test running, no new round after it")
            with mock.patch.object(trio.Study, "busy", return_value=True):
                says("Test running, no new round after it")

    def test_ending_controls(self):
        self.assertIn('id="endreason" required maxlength="200"', PAGE)
        self.assertIn('id="endnote" maxlength="200"', PAGE)
        js("""
const study="a", boxes={}, $=id=>boxes[id]??={replaceChildren(...kids){this.kids=kids;}},
 put=(id,t)=>$(id).textContent=t, changed=()=>true,
 document={createElement:tag=>({tag,dataset:{},append(...kids){this.kids=kids;}})};
let sent; const act=async q=>{sent=q;return true};
""" + part(PAGE, "const el =", "const svg =") + part(PAGE, "function endLinesOf(", "function top(")
           + part(PAGE, "function progressOf(", "let homeWork") + part(PAGE, "function others(", '$("new").onsubmit')
           + part(PAGE, "function research(", "const put2 =") + """
const ending={text:"Ended early · <b>",note:"https://example.invalid/<i>"};
const d={id:"a",now:ending.text,ending,story:{now:ending.text},needs:[]};
studyState(d);
for(const k of ["run","hold","pitch","endstudy"])if(!$(k).hidden)throw Error(k);
if($("reopen").hidden||hold(d).textContent!=="Reopen"||progressOf(d).length!==1)throw Error("Next");
if(status(d,[])[0]!==ending.text)throw Error("Not ended");
const [line,note]=$("standing").kids;
if(line.textContent!==ending.text||note.tag!=="small"||!note.textContent.includes(ending.note))throw Error("Text");
await $("reopen").onclick();if(sent.do!=="reopen")throw Error("Reopen");
let mine;others({studies:[{id:"b",needs:[{}]},{...d,id:"c"}]});
if(!$("all").textContent.includes("1 more needs you"))throw Error("Wrong count");
const pic=()=>{}; mine={}; $("moreabout").parentElement={}; $("answer").classList={toggle(){}};
research({known:{findings:[]},question:"Rain?",stages:[{name:"Count",status:"not run"}]}, {...d,live:[]});
if($("ans").textContent!=="We don't know yet.")throw Error("Answer changed");
const step=$("stages").kids[0];
if(step.className!=="past"||!step.kids[1].textContent.includes("not run"))throw Error("Still coming");
$("endform").reset=()=>{}; $("endreason").value="Enough"; $("endnote").value=ending.note;
await $("endform").onsubmit({preventDefault(){}});
if(sent.do!=="end"||sent.reason!=="Enough"||sent.note!==ending.note)throw Error("Wrong ending");
""")

    def test_paused_or_waiting(self):  # 30
        w = dict(line=["a", "b"], on=True, why={}, kinds={})
        studies = [dict(id=i, name=i, paused=True, queued=False, needs=[]) for i in w["line"]]
        self.assertIn("No new rounds start until you press Go on", front.idle(studies, w))
        studies[1].update(paused=False, limit="Waits for GPT's limit.")
        self.assertIn("goes on", front.idle(studies, w))
        studies[1].update(limit="", ready=False, can_work=False)
        self.assertIn("brief", front.idle(studies, w))
        self.assertIn("Go on", front.idle(studies, w | dict(how="one", main="a", others=False)))
        studies[1].update(ready=True, close=True)
        self.assertNotIn("All stages", front.idle(studies, w))
        self.assertIn("Go on", front.idle(studies, w))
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

    def test_three_requests(self):  # 37
        for page in (HOME, PAGE):
            self.assertIn("and $", page)
            self.assertIn("groupNeeds(", page)
            self.assertIn(".slice(0, 3)", page)
            group = part(page, "function groupNeeds(", "function draw1(" if page == HOME else "function homeView(")
            js('''const el=(tag,text,cls,...kids)=>({tag,textContent:text,kids,setAttribute(){}}),
 named=x=>x, needButton=()=>el("button","Open"), files=()=>"";
const rows=Array.from({length:36},(_,id)=>({id,at:id,mode:"Study",name:"N"+id+"!",who:"N"+id+"!",text:"Needs rain"}));
''' + group + '''for(const n of [3,36]){
 const out=JSON.stringify(groupNeeds(rows.slice(0,n)));
 if(out.split("Needs rain").length!==2) throw Error("Repeated reason");
 for(let i=0;i<36;i++)if(out.includes("N"+i+"!")!==(i<n))throw Error("Wrong names");
}''')
        self.assertNotIn("Math.max(3, n.filter", HOME)
        js("""let moreNeeds=false;
const needs=Array.from({length:36},(_,id)=>({id})),total=36,stopped=false,groupNeeds=rows=>rows,
 box={replaceChildren(...kids){this.kids=kids;}}, $=()=>box,
 el=(tag,text,cls,...kids)=>({text,kids,setAttribute(){},focus(){}});
""" + part(PAGE, "  const listNeeds = ()", "  homeStudies = d.studies") + """
const toggle=()=>box.kids.at(-1).kids[0];
if(box.kids.length!==4 || toggle().text!=="and 33 more")throw Error("Not the first three");
toggle().onclick(); if(box.kids.length!==37)throw Error("Not all");
toggle().onclick(); if(box.kids.length!==4)throw Error("Cannot fold");""")

    def test_stuck_line(self):  # 38
        live = part(PAGE, "function liveLine(", "const memoryBack")
        js('''const loads=()=>false,percent=()=>40,since=()=>"8 min",ago=()=>"10 min",
 num=String,one=String,el=(tag,text)=>text||{setAttribute(){}};
''' + live + '''const p={state:"stuck",done:4,total:10,unit:"drops",last:10,at:0,part_done:4};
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
        js("""const box={classList:{toggle(){}},before(){},after(){},replaceChildren(x){this.result=x;}},
 $=()=>box,changed=()=>true,put2=()=>{},who=String,Node=class{},
 el=(tag,text,cls,...kids)=>({tag,text,cls,kids,value:"",append(...xs){kids.push(...xs);},setAttribute(){}});
""" + part(PAGE, "let again = false", "function approval(") + block + """
const ways=["first","smaller","else"].map(how=>({how,name:how,takes:"not measured yet"}));
goOn({can:true,round:1,ways,decision:{weak:[{text:"The count is wrong.",by:[]}],meanwhile:"nothing",fixed:[],
 advice:{how:"first",by:["GPT"]}}},false);
const out=JSON.stringify(box.result);
if(!out.includes("The count is wrong.") || out.indexOf("The count is wrong.")>out.indexOf("Choose another way"))
 throw Error("The problem is buried");
if(out.split("not measured yet").length!==2)throw Error("Repeated estimate");""")

    def test_logbook_fits(self):  # L1
        brought = part(PAGE, "function brought(", "function logBook(")
        js(brought + '''const long="A drop fell. ".repeat(20)+"Still wet";
if (brought({result:long})!==long || brought({state:"Set aside",means:long,result:"No"})!==long) throw Error("Cut short");''')
        self.assertNotIn("90", brought)
        self.assertRegex(PAGE, r"#logbody summary \.one\{[^}]*text-overflow:ellipsis")
        self.assertIn('el("details")', part(PAGE, "function logBook(", "// where the faults"))


if __name__ == "__main__":
    unittest.main()
