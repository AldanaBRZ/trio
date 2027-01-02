"""Offline DOM checks. Set CHROME_HEADLESS_SHELL to run with a local headless Chrome."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from test_studio import ROOT
from video_cases import PAIRS
import studio_video
import workspaces


CHROME = os.environ.get("CHROME_HEADLESS_SHELL") or shutil.which("chrome-headless-shell")
if not CHROME and os.environ.get("TRIO_TEST_BROWSER"):
    kit = Path(os.environ["TRIO_TEST_BROWSER"])
    CHROME = next((p for p in kit.rglob("chrome-headless-shell") if p.is_file()), None)
SETUP = """
const first={id:"one",project:"sky",title:"04 Lantern",languages:"English",video:{media:"new",seconds:8,time:100,
  number:4,language:"en",older:[{media:"old",seconds:7,time:50}]}};
const other={id:"two",project:"sky",title:"05 Red Kite",seconds:8};
const films=[first,other,...Array.from({length:7},(_,i)=>({id:"l"+i,title:"Cloud "+i,project:"",seconds:8}))];
const data={films,order:films.map(f=>f.id),projects:[{id:"sky",name:"Paper Skies",same:{},plans:[],films:2,updated:100}],google:{},models:{}};
const projectData={team:[],messages:[],ready:[{...first.video,id:first.id,title:first.title}]};
let confirmed;
request=async (q,query={})=>{
  if(q?.do==="video-confirm")confirmed=q.pairs;
  if(q?.do==="video-find")return {search:"find"};
  if(query.search)return {pairs:[{film:first.id,media:"ar",older:["us"],clear:true}],
    files:[{media:"ar",seconds:8,time:1700000200,name:"es-AR/04_Lantern.mp4"},
           {media:"us",seconds:7,time:1700000100,name:"en-US/04_Lantern.mp4"}]};
  return query.project ? projectData : data;
};
const check=(ok,why)=>{if(!ok)throw Error(why);};
const play=id=>{
  $(id).querySelector('button[aria-label^="Play "]').click();
  const video=document.querySelector("video[aria-label^='Play ']");
  check(video?.hasAttribute("src"),"no player for "+id);
  return video;
};
await refresh();
await openProject("sky",false);
await projectPage.load();
"""


@unittest.skipUnless(CHROME, "Needs chrome-headless-shell")
class VideoPage(unittest.TestCase):
    def run_page(self, checks, width=1280, height=800):
        # Exercise the assembled Studio page with invented responses in place of its startup poll.
        page = workspaces.pages(ROOT)["/studio"]
        script = "(async()=>{" + SETUP + checks + """
          document.body.dataset.test="passed";
        })().catch(e=>document.body.dataset.test=e.message);
        """
        page = re.sub(r"^start\(\).*", lambda _: script, page, flags=re.M)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "studio.html"
            path.write_text(page)
            result = subprocess.run([CHROME, "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
                                     "--user-data-dir=" + tmp, f"--window-size={width},{height}", "--dump-dom",
                                     path.as_uri()], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])
        status = re.search(r'<body[^>]* data-test="([^"]*)"', result.stdout)
        self.assertIsNotNone(status, result.stderr[-500:])
        self.assertEqual(status[1], "passed")

    def test_pairs_including_letter_suffix_and_title_words(self):
        films = []
        for title, field in PAIRS:
            number, language = studio_video.identity(dict(title=title, languages=field))
            ident = f"{number}{language}"
            films.append(dict(id=ident, title=title, video=dict(number=number, language=language, seconds=8, time=100, media=ident)))
        self.run_page("const filmsToGroup=" + json.dumps(films) + """;
        const pairs=movies.groups(filmsToGroup);
        check(pairs.length*2===filmsToGroup.length,"missing pairs");
        for(const group of pairs){
          const menu=movies.entry(group,"list").querySelector("select");
          check([...menu.options].map(o=>o.text).join()==="EN,ES","wrong languages");
          check(group[0].id.slice(0,-2)===group[1].id.slice(0,-2),"wrong number");
        }
        """)

    def test_only_link_what_i_tick(self):
        self.run_page("""
        $("findVideos").open=true;
        const box=$("reviewVideos");
        await movies.search("Releases",true);
        const link=box.querySelector("button");
        check(!box.querySelector("input:checked") && link.disabled,"video picked in advance");
        for(const [folder,seconds] of [["es-AR","8 s"],["en-US","7 s"]]){
          const row=[...box.querySelectorAll(".videoPair")].find(x=>x.innerText.includes(folder+"/04_Lantern.mp4"));
          check(row?.offsetHeight && [first.title,"English",seconds,"2023"].every(x=>row.innerText.includes(x)),"missing details");
          if(folder==="en-US")row.querySelector("input").click();
        }
        link.click();
        check(confirmed.length===1 && confirmed[0].media==="us","unexpected link");
        """,390,640)

    def test_choose_other_videos_after_a_fresh_search(self):
        self.run_page("""
        const box=$("reviewVideos");
        await movies.search("Releases",true);
        box.querySelector("input").click();
        await movies.search("Releases",true);
        const more=box.querySelector("details");
        more.open=true;
        more.dispatchEvent(new Event("toggle"));
        check(!box.querySelector("input:checked"),"old selection kept");
        for(const tick of more.querySelectorAll("input"))tick.click();
        box.querySelector("button").click();
        check(confirmed.length===2 && confirmed.every(p=>p.film===other.id),"missing chosen versions");
        """)

    def test_automatic_offer_shows_both_paths_and_waits_for_yes(self):
        self.run_page("""
        await movies.search();
        const box=$("offers");
        check(!confirmed && box.innerText.includes("es-AR/04_Lantern.mp4"),"missing first offer");
        const row=[...box.querySelectorAll(".videoPair")].find(x=>x.innerText.includes("en-US/04_Lantern.mp4"));
        check(row?.offsetHeight,"missing second offer");
        row.querySelector("button").click();
        check(confirmed.length===1 && confirmed[0].media==="us","wrong file");
        """)

    def test_screening_columns(self):
        for width in (1280,390):
            with self.subTest(width=width):
                self.run_page("""
                place("film");tab("screen");
                const pair=document.querySelector("#screen > .pair"), [left,right]=pair.children;
                check(getComputedStyle(pair).display==="grid","Screening grid overridden");
                check((left.offsetTop===right.offsetTop)===(innerWidth>980),"wrong column count");
                """, width)

    def test_project_player_from_both_lists_and_older_versions(self):
        for width, height in ((1280,800),(390,640)):
            with self.subTest(width=width):
                self.run_page("""
                $("allFilms").open=true;
                for(const id of ["watchList","pfilms"]){
                  const video=play(id);
                  video.style.aspectRatio="16/9";
                  check(video.offsetWidth>=$("inside").clientWidth*.9,"narrow "+id);
                  video.style.aspectRatio="9/16";
                  check(video.offsetHeight<innerHeight && document.body.scrollWidth<=innerWidth,"overflow");
                  const close=[...$("inside").querySelectorAll("button")].find(b=>b.textContent==="Close");
                  check(close && close.parentElement.textContent.includes(first.title),"missing player header");
                  close.click();
                  check(!video.isConnected && !video.hasAttribute("src"),"not closed");
                }
                $("watchList").querySelector("details").open=true;
                $("watchList").querySelector("details button").click();
                check($("inside").querySelector("video").src.endsWith("media=old"),"wrong version");
                await openShelf();
                check(!$("inside").querySelector("video"),"left playing after navigation");
                """, width, height)

    def test_refresh_keeps_project_playback(self):
        self.run_page("""
        $("allFilms").open=true;
        other.title="04 ES Flor de Sal";
        other.video={...first.video,language:"es",media:"translation"};
        await refresh();
        const menu=$("pfilms").querySelector("select");
        menu.value=other.id;
        menu.dispatchEvent(new Event("change"));
        const video=play("pfilms");
        data.active={id:"two",title:other.title,step:"Working",bar:{step:1,of:2,end:200,done:.5}};
        await refresh();
        data.active.bar.end++;
        await refresh();
        check(video.isConnected && video.src.endsWith("media=translation"),"project playback interrupted");
        $("closeMovie").click();
        check(document.activeElement===$("pfilms").querySelector('button[aria-label="Play '+other.title+'"]'),
              "focus lost on translated film");
        """)

    def test_close_after_poll_focuses_same_list_and_version(self):
        for box in ("pfilms", "watchList"):
            with self.subTest(box=box):
                self.run_page("""
                $("allFilms").open=true;
                const list=$("%s");
                const older=list.querySelector("details");
                older.open=true;
                older.querySelector("button").click();
                const video=$("projectPlayer").querySelector("video");
                other.title="Blue Kite";
                projectData.ready.push({...first.video,id:other.id,title:other.title,number:5,media:"kite"});
                await refresh();
                check(video.isConnected && video.src.endsWith("media=old"),"old version stopped");
                $("closeMovie").click();
                check(document.activeElement===list.querySelector("details").querySelector("button"),"focus lost after refresh");
                """ % box)

    def test_project_playback_error_stays_visible_after_poll(self):
        for box in ("pfilms", "watchList"):
            with self.subTest(box=box):
                self.run_page("""
                $("allFilms").open=true;
                const video=play("%s");
                other.title="Blue Kite";
                projectData.ready.push({...first.video,id:other.id,title:other.title,number:5,media:"kite"});
                await refresh();
                video.dispatchEvent(new Event("error"));
                await refresh();
                const error=[...document.querySelectorAll(".error")].find(x=>x.textContent.includes("Can’t play"));
                const rect=error?.getBoundingClientRect();
                check(rect?.height && rect.top>=0 && rect.bottom<=innerHeight,"playback error out of sight");
                check(!video.isConnected && !video.hasAttribute("src"),"failed video retained");
                play("%s");
                check(!error.getClientRects().length,"stale error");
                """ % (box, box),390,640)

    def test_tall_film_under_wrapped_title(self):
        self.run_page("""
        projectData.ready[0].title="04 EN The Paper Lantern That Drifted Behind the Clouds and Came Back in Spring";
        await projectPage.load();
        const video=play("watchList");
        video.style.aspectRatio="9/16";
        const rect=video.getBoundingClientRect();
        check(rect.top>=0 && rect.bottom<=innerHeight && rect.height>innerHeight/2,"player outside window");
        """,390,640)

    def test_refresh_keeps_film_playback(self):
        for box in ("finished", "films"):
            with self.subTest(box=box):
                self.run_page("""
                place("film");saved=first;list();
                const video=play("%s");
                other.title="Blue Kite";
                await refresh();
                check(video.isConnected && video.hasAttribute("src"),"playback interrupted");
                check($("films").textContent.includes(other.title),"stale side list");
                """ % box)

    def test_editing_translation_keeps_playback_and_updates_language_menu(self):
        self.run_page("""
        other.video={...first.video,language:"es",media:"translation"};
        place("film");saved=first;list();
        const video=play("films");
        data.films=films.map(f=>f===other?{...other,title:"04 ES Flor de Sal"}:f);
        await refresh();
        check(video.isConnected && video.hasAttribute("src"),"translation interrupted playback");
        const menu=$("films").querySelector("select");
        menu.value=other.id;
        menu.dispatchEvent(new Event("change"));
        check(!video.isConnected && $("films").textContent.includes("Flor de Sal"),"stale translation");
        """)

    def test_other_films_starts_open(self):
        self.run_page("""
        await openProject("",false);
        check($("allFilms").open && $("pfilms").children.length===7,"hidden loose films");
        """)
