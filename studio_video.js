// One native player for the project, list and editor. Read one visible still at a time.
const movies=(()=>{
  let playing=null, job="", generation=0, loading=false;
  const waiting=new Set(),pictures=new Map();
  const projectPlayer=$("projectPlayer");
  const projectError=make("p","","error");
  projectError.setAttribute("role","alert");
  const url=(id,v)=>"/api/studio/video?"+new URLSearchParams({id,media:v.media});
  const length=v=>v.seconds<60?Number(v.seconds.toFixed(1))+" s":Math.floor(v.seconds/60)+":"+String(Math.floor(v.seconds%60)).padStart(2,"0");
  const visible=new IntersectionObserver(entries=>{
    for(const e of entries)if(e.isIntersecting)waiting.add(e.target);else waiting.delete(e.target);
    next();
  });
  function next(){
    if(loading || !waiting.size)return;
    const [pic]=waiting,source=pic.dataset.url;
    waiting.delete(pic);visible.unobserve(pic);
    if(!pic.isConnected)return next();
    function show(blob){
      if(!blob)return;
      if(pictures.size>=80)pictures.delete(pictures.keys().next().value);
      pictures.set(source,blob);
      const url=URL.createObjectURL(blob);
      pic.onload=pic.onerror=()=>URL.revokeObjectURL(url);
      pic.src=url;
    }
    if(pictures.has(source)){show(pictures.get(source));return next();}
    loading=true;
    const clip=make("video");
    clip.muted=true;clip.playsInline=true;clip.preload="metadata";
    const timer=setTimeout(done,8000);
    function done(){
      clearTimeout(timer);
      clip.onseeked=clip.onerror=clip.onloadedmetadata=null;
      clip.removeAttribute("src");clip.load();loading=false;next();
    }
    clip.onerror=done;
    clip.onloadedmetadata=()=>{clip.currentTime=Math.min(1,clip.duration*.2);};
    clip.onseeked=()=>{
      const canvas=make("canvas");canvas.width=160;canvas.height=96;
      const w=clip.videoWidth,h=clip.videoHeight,k=Math.min(canvas.width/w,canvas.height/h);
      canvas.getContext("2d").drawImage(clip,(canvas.width-w*k)/2,(canvas.height-h*k)/2,w*k,h*k);
      canvas.toBlob(show);done();
    };
    clip.src=source;
  }
  function stop(){
    projectError.remove();
    if(playing){
      const {video,play}=playing;playing=null;
      video.pause();video.removeAttribute("src");video.load();video.remove();play.hidden=false;
      projectPlayer.hidden=true;
    }
  }
  $("closeMovie").onclick=()=>{
    const play=playing?.play;
    stop();
    if(!play?.isConnected){$("back").focus();return;}
    for(let fold=play.closest("details");fold;fold=fold.parentElement.closest("details"))fold.open=true;
    play.focus();
  };
  function row(f,v,mode,source=mode){
    const box=make("div","","movie"),line=make("div","","movieLine"),title=mode==="editor"?"Made by you":f.title;
    const name=mode==="editor"||mode==="older"?make("strong",title):button(title,()=>openFilm(f.id).catch(fail),"movieTitle quiet");
    const detail=make("div","","movieDetail");
    detail.append(name,make("small",[mode==="editor"||mode==="older"?"":v.change||"Made by you",length(v),day(v.time)].filter(Boolean).join(" · ")));
    if(v.problem){
      line.append(detail,button("Look again",again));
      box.append(line,make("small",v.problem,"error"));
      return box;
    }
    const pic=make("img");pic.alt="";pic.width=160;pic.height=96;pic.dataset.url=url(f.id,v);visible.observe(pic);
    const play=button("▶ Play",()=>{
      stop();
      const video=make("video","","slate");
      playing={video,play,film:f,source,media:v.media};play.hidden=true;
      video.controls=true;video.playsInline=true;video.tabIndex=0;
      video.setAttribute("aria-label","Play "+f.title);
      video.onkeydown=e=>{
        if(e.altKey||e.ctrlKey||e.metaKey||!video.readyState)return;
        if(e.key===" ")video.paused?video.play().catch(()=>{}):video.pause();
        else if(e.key==="ArrowLeft"||e.key==="ArrowRight")
          video.currentTime=Math.max(0,Math.min(video.duration,video.currentTime+(e.key==="ArrowLeft"?-5:5)));
        else if(e.key==="f"&&document.fullscreenEnabled)
          (document.fullscreenElement?document.exitFullscreen():video.requestFullscreen()).catch(()=>{});
        else return;
        e.preventDefault();
      };
      video.onerror=()=>{
        if(playing?.video!==video)return;
        stop();
        const reason="Can’t play this video. Check the file or browser.";
        if(view==="project"){
          projectError.textContent=reason;
          projectPlayer.after(projectError);
          projectError.scrollIntoView({block:"center"});
        }else box.append(make("small",reason,"error"));
        refresh().catch(fail);
      };
      if(view==="project"){
        $("playingTitle").textContent=f.title;
        projectPlayer.append(video);projectPlayer.hidden=false;
        projectPlayer.scrollIntoView({block:"start"});
      }else line.after(video);
      video.src=pic.dataset.url;video.focus();video.play().catch(()=>{});
    },"next mini");
    // A project poll can replace the source row while the separate player stays put.
    if(playing?.source===source && playing.film.id===f.id && playing.media===v.media){
      playing.play=play;play.hidden=true;
    }
    play.setAttribute("aria-label","Play "+f.title);
    line.append(pic,detail,play);box.append(line);
    if(mode!=="side" && v.older?.length){
      const older=make("details","","small");
      older.append(make("summary","Older versions"));
      for(const old of v.older)older.append(row(f,old,"older",source));
      box.append(older);
    }
    return box;
  }
  function groups(items){
    const byNumber=new Map();
    for(const f of items){
      const v=f.video;
      if(v?.number==null || !v.language)continue;
      if(!byNumber.has(v.number))byNumber.set(v.number,[]);
      byNumber.get(v.number).push(f);
    }
    return items.flatMap(f=>{
      const group=byNumber.get(f.video?.number);
      if(!group?.includes(f) || new Set(group.map(x=>x.video.language)).size!==group.length)return [[f]];
      return group[0]===f?[group]:[];
    });
  }
  function entry(group,mode,active=null){
    const box=active||make("div","","movieGroup"),select=make("select");
    select.setAttribute("aria-label","Language");
    function show(f){
      clear(box);
      const item=row(f,f.video,mode);
      if(group.length>1)item.querySelector(".movieDetail").append(select);
      if(mode==="side" && f.id===saved?.id)item.querySelector("button").setAttribute("aria-current","true");
      if(mode==="editor")item.append(button("Unlink",async()=>{
        if(!await confirmAction("Unlink this film?","All versions stay on this PC. Trio will forget their links.","Unlink"))return;
        try{await request({do:"video-unlink",id:f.id,media:f.video.media});stop();await refresh();}
        catch(e){fail(e);}
      },"quiet mini way"));
      box.replaceChildren(item);
    }
    for(const f of group)select.add(new Option(f.video.language?.toUpperCase()||"",f.id));
    select.onchange=()=>{show(group[select.selectedIndex]);select.focus();};
    if(active){
      // Another language may have changed while this one was playing.
      const detail=box.querySelector(".movieDetail");
      detail.querySelector("select")?.remove();
      select.value=playing.film.id;
      if(group.length>1)detail.append(select);
    }else{
      if(mode==="side" && group.some(f=>f.id===saved?.id))select.value=saved.id;
      if(playing?.source===mode && group.some(f=>f.id===playing.film.id))select.value=playing.film.id;
      show(group[select.selectedIndex]);
    }
    return box;
  }
  function clear(box){
    if(playing && box.contains(playing.video))stop();
    for(const pic of box.querySelectorAll("img[data-url]")){visible.unobserve(pic);waiting.delete(pic);}
    box.replaceChildren();
  }
  // Keep the playing row attached while a poll replaces its neighbours.
  function render(box,groups,mode,other){
    const active=playing?.video.closest(".movieGroup");
    const keep=active?.parentElement===box && groups.find(g=>g.some(f=>
      f.id===playing.film.id && f.title===playing.film.title && JSON.stringify(f.video)===JSON.stringify(playing.film.video)));
    if(!keep)clear(box);
    else for(const child of [...box.children]){
      if(child!==active){clear(child);child.remove();}
    }
    let before=keep?active:null;
    for(const group of groups){
      if(group===keep){entry(group,mode,active);before=null;continue;}
      const item=group[0].video?entry(group,mode):other(group[0]);
      box.insertBefore(item,before);
    }
  }
  function leave(){
    stop();cancel();$("findVideos").open=false;$("videoFolder").value="";
    clear($("pfilms"));
    for(const id of ["offers","filmOffers","reviewVideos"])$(id).replaceChildren();
  }
  async function again(){
    if(view!=="project")await openProject(here,false);
    if(view==="project"){
      $("findVideos").open=true;$("videoFolder").focus();
      if(inProject(here).some(f=>f.video))search(null,true);
    }
  }
  function cancel(){
    generation++;
    if(job)request({do:"video-stop",search:job}).catch(()=>{});
    job="";
  }
  function review(result,box,manual){
    const films=inProject(here).filter(f=>view!=="film"||f.id===saved?.id);
    const files=new Map(result.files.map(v=>[v.media,v]));
    const label=v=>v.name+" · "+length(v)+" · "+new Date(v.time*1000).toLocaleString("en-GB",{dateStyle:"medium",timeStyle:"short"});
    const note=make("small",result.warning), picks=new Map(result.pairs.map(p=>[p.film,p]));
    box.replaceChildren();
    if(result.warning)box.append(note);
    if(manual && !files.size){if(!result.warning)box.append(make("p","No finished videos found here."));return;}
    const action=button("Link selected videos",()=>confirmLinks(rows.filter(x=>x.tick.checked&&x.menu.value),action),"primary");
    async function confirmLinks(chosen,b){
      b.disabled=true;
      try{
        const pairs=chosen.map(x=>({film:x.id,media:x.menu?.value||x.media}));
        await request({do:"video-confirm",search:job,pairs});
        if(manual){box.replaceChildren();$("findVideos").open=false;$("videoFolder").value="";}
        else for(const x of chosen)x.line.remove();
        await refresh();
      }catch(e){b.disabled=false;note.textContent=e.message;box.append(note);}
    }
    const rows=[];
    function count(){
      const n=rows.filter(x=>x.tick.checked&&x.menu.value).length;
      action.disabled=!n;
      action.textContent=n?"Link "+many2(n,"video"):"Link selected videos";
    }
    function choice(f,p,where){
      const line=make("div","","videoPair");
      where.append(line);
      if(!manual){
        const yes=button("Yes",()=>confirmLinks([{id:f.id,media:p.media,line}],yes),"next mini");
        line.append(make("span","Link "+label(files.get(p.media))+" to “"+f.title+"”?"),yes,button("No",()=>line.remove()));
        return;
      }
      const tick=make("input"),menu=make("select"),name=make("label","","line");
      tick.type="checkbox";tick.checked=where===box && !!p?.clear;
      menu.setAttribute("aria-label","Video for "+f.title);
      menu.add(new Option("Choose a video",""));
      for(const v of files.values())menu.add(new Option(label(v),v.media));
      menu.value=p?.media||"";
      const item={id:f.id,tick,menu,line};
      menu.onchange=()=>{tick.checked=!!menu.value;count();};
      tick.onchange=()=>{if(!menu.value){tick.checked=false;menu.focus();}count();};
      name.append(tick,make("strong",f.title));
      if(p&&!p.clear)name.append(make("small","Unclear"));
      line.append(name,menu);rows.push(item);
      return item;
    }
    const other=make("details");other.append(make("summary","Choose other videos"));
    for(const f of films){
      const p=picks.get(f.id);
      if(!p){if(manual)choice(f,null,other);continue;}
      const top=choice(f,p,box);
      if(manual && p.older.length){
        const older=make("details","","small");older.append(make("summary","Older versions"));
        const past=p.older.map(media=>choice(f,{media,clear:p.clear},older));
        for(const event of [top.tick,top.menu])event.addEventListener("change",()=>{
          for(const row of past)row.tick.checked=false;
          count();
        });
        box.append(older);
      }
    }
    if(manual){
      if(other.children.length>1){other.open=!picks.size;box.append(other);}
      count();box.append(action);
    }
  }
  async function search(folder=null,manual=false){
    cancel();
    const n=generation,box=$(manual?"reviewVideos":view==="film"?"filmOffers":"offers");
    $("offers").replaceChildren();$("filmOffers").replaceChildren();
    if(!manual&&!inProject(here).some(f=>f.video))return;
    box.replaceChildren(make("div","Looking for videos…","line small"));
    box.firstChild.append(button("Stop",()=>{cancel();box.replaceChildren();}));
    try{
      const data=await request({do:"video-find",id:here,folder});
      if(n!==generation){await request({do:"video-stop",search:data.search});return;}
      job=data.search;
      while(n===generation){
        const result=await request(null,{search:job});
        if(n!==generation)return;
        if(result.error)throw Error(result.error);
        if(!result.looking){
          review(result,box,manual);
          return;
        }
        await new Promise(resolve=>setTimeout(resolve,300));
      }
    }catch(e){if(n===generation)box.replaceChildren(make("p",e.message,"error"));}
  }
  $("videoGo").onclick=()=>search($("videoFolder").value,true);
  $("videoFolder").onkeydown=e=>{if(e.key==="Enter")$("videoGo").click();};
  addEventListener("pagehide",stop);
  return {groups,entry,render,clear,leave,search,again};
})();
