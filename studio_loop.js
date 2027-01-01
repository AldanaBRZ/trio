// Loaded only with Studio's film loop. Keep the existing brief, editor and saved pitches.
planner = (() => {
  const panel=$("loopPlan"), wish=$("loopWish"), words=$("loopWords"), startButton=$("startPlan");
  const fields=$("wishFields"), brief=$("brief"), menu=document.querySelector("nav.tabs");
  for(const child of [...brief.children]){
    if(child!==panel && !child.contains($("delete")))fields.append(child);
  }
  $("pitch").closest(".nextstep").hidden=true;
  $("new").className="mini";
  steps[0].textContent="Film plan";
  steps[1].textContent="Saved pitches";
  brief.after(menu);

  const verbs={propose:"Proposed a film",attack:"Challenged the ideas",reply:"Answered the others",
    score:"Scored the revised ideas",decide:"Wrote the final shot list",table:"Chose tools",
    object:"Checked the tools",settle:"Settled the choices",note:"Read your message",
    compare:"Compared a piece",watch:"Listed faults",vote:"Checked the faults",route:"Chose where to go back"};
  const where={pc:"This PC",plan:"Your plan",hand:"By hand"};
  const types={picture:"Picture",clip:"Clip",voice:"Voice",sound:"Sound",music:"Music",moving:"Moving text"};
  const pending=(run,id=saved?.id)=>trioDraft("loop",id,run);
  const mediaUsers=new Map();
  let record=null, generation=0, previous="", loading=false, sending=false, wasRunning=false;
  let runs=[], uploads={}, gaps={}, disk=0, selectedRun="latest", selectedFilm="";
  const routes={2:"Debate",3:"Who makes what",4:"Make",5:"Watch and criticise"};
  const selected=()=>record?.watches.find(w=>w.film===(selectedFilm||record.best))||record?.watches.at(-1)||record?.previous;
  const handover=()=>record && !dirty && !state.active && ["your turn","done"].includes(record.status);
  const canKeep=()=>record?.status==="limit" && record.watches.length && !dirty && !state.active;
  const mine=()=>state.active?.loop && state.active.id===saved?.id ? state.active : null;
  const owns=()=>view==="film" && current==="brief" && !!mine();
  const resume=()=>record && !dirty && record.film_version===saved?.version && ["paused","stopped","limit","ready to make"].includes(record.status);
  const author=a=>names[record.authors[a]]||a;
  const piece=k=>{
    const p=record.pieces[k];
    if(!p)return k;
    return (p.shot?p.shot+" · ":"")+types[p.kind]+(p.lang?" "+p.lang.toUpperCase():"");
  };
  function fold(title, body){
    const box=make("details");
    box.append(make("summary",title),make("p",body));
    return box;
  }
  function cutWords(c){
    return [c.hook,...c.shots.map((s,i)=>[i+1+" · "+s.seconds+" s · "+s.shot,s.voice,s.fx].filter(Boolean).join("\n")),
      c.music,c.question].filter(Boolean).join("\n\n");
  }
  function entry(r){
    if(r.reason)return r.reason;
    const a=r.answer,lines=[];
    if(a.cut)lines.push(cutWords(a.cut));
    switch(r.phase){
      case "propose":lines.push("First to go — "+a.drop);break;
      case "attack":
        for(const [b,x] of Object.entries(a))lines.push(author(b)+" · "+x.score+"/10\n"+x.objection+"\nWorth keeping — "+x.steal);
        break;
      case "reply":
        for(const [b,x] of Object.entries(a.answers))lines.push("To "+author(b)+" — "+x);
        break;
      case "score":
        for(const [b,x] of Object.entries(a))lines.push([author(b)+" · "+x.score+"/10",x.why,x.dissent].filter(Boolean).join("\n"));
        break;
      case "decide":
        lines.unshift(a.why);
        for(const [n,x] of Object.entries(a.moving))lines.push("Moving text in shot "+n+" — "+x);
        break;
      case "note":lines.push(a.note);break;
      case "route":lines.push(routes[a.step],...Object.entries(a.changes).map(([k,x])=>piece(k)+" · "+x));break;
      case "compare":lines.push(piece(r.piece)+(a.reason?"":" · "+a.score+"/10"),a.reason||a.change||"Fits the evidence");break;
      case "watch":lines.push(...a.map(f=>piece(f.piece)+" · "+f.wrong));if(!a.length)lines.push("No faults named.");break;
      case "vote":lines.push(...Object.entries(a).map(([k,v])=>k+" · "+(v.agree?"Agree":v.why)));if(!lines.length)lines.push("No other faults.");break;
      default:
        for(const [k,x] of Object.entries(a)){
          const tool=x.tool==="hand"?"Your own file":record.tool_names?.[x.tool]||"Unavailable";
          lines.push(piece(k)+" · "+tool+" · "+x.minutes+" min\n"+x.why);
        }
        if(!lines.length)lines.push(r.phase==="object"?"No objections.":"The choices stand.");
    }
    return lines.join("\n\n");
  }
  function conversation(){
    const log=$("loopEntries"), items=[];
    for(const [i,r] of record.requests.entries()){
      if(r.state==="pending")continue;
      items.push({id:"r"+i,at:r.finished,title:author(r.by)+" · "+(r.reason?"No usable answer":verbs[r.phase]),body:entry(r)});
    }
    for(const m of record.nudges){
      items.push({id:m.id,at:m.time,title:"You · "+(routes[m.step]||"Choosing a step"),body:m.text});
    }
    for(const m of record.messages){
      const got=record.requests.filter(r=>r.messages.includes(m.id)), sent=[...new Set(got.map(r=>r.by))].map(a=>author(a)+(got.some(r=>r.by===a && r.state!=="unknown")?"":" (unknown)"));
      items.push({id:m.id,at:m.time,title:"You · "+(sent.length?"Sent to "+listed(sent):"Saved for the next turn"),body:m.text});
    }
    $("loopTalk").hidden=!items.length;
    const opened=new Set([...log.children].filter(x=>x.open).map(x=>x.id));
    log.replaceChildren(...items.sort((a,b)=>a.at-b.at).map(item=>{
      const box=fold("",item.body),head=box.firstChild,label=make("span",item.title);
      label.append(make("small",item.body.replace(/\s+/g," ")));
      head.append(label,make("small",day(item.at)));
      box.id="talk-"+item.id;box.open=opened.has(box.id);
      return box;
    }));
  }
  const durationText=seconds=>{
    seconds=Math.ceil(seconds);
    return seconds<60?seconds+" s":Math.floor(seconds/60)+" min "+seconds%60+" s";
  };
  const space=()=>disk<10000?Math.ceil(disk/1000)+" KB":(disk/1e6).toFixed(2)+" MB";
  const allFaults=w=>Object.values(w.watch).flat();
  function preview(id,kind,label){
    const tag=kind==="picture"?"img":["clip","moving","film"].includes(kind)?"video":"audio";
    const el=make(tag);
    if(tag==="img")el.alt=label;
    else{el.controls=true;el.preload="metadata";el.setAttribute("aria-label",label);}
    el.load_=()=>{
      if(!el.isConnected)return;
      el.dataset.take=id;
      mediaUsers.set(id,(mediaUsers.get(id)||0)+1);
      asset({id}).then(url=>{
        if(el.isConnected)el.src=url;
      }).catch(()=>{forget(el);el.replaceWith(make("small","File unavailable."));});
    };
    seen.observe(el);
    return el;
  }
  function forget(el){
    const id=el.dataset.take;
    if(!id)return;
    delete el.dataset.take;
    const left=mediaUsers.get(id)-1;
    if(left){mediaUsers.set(id,left);return;}
    mediaUsers.delete(id);
    // Only loop media uses these IDs. Free old films as soon as the last
    // player leaves, even when the person keeps the same brief open.
    const key=id+false;
    urls.get(key)?.then(url=>URL.revokeObjectURL(url),()=>{});
    urls.delete(key);
  }
  function release(box){
    for(const x of box.querySelectorAll("img,video,audio")){
      seen.unobserve(x);
      if(x.pause)x.pause();
      x.removeAttribute("src");
      forget(x);
    }
    box.replaceChildren();
  }
  function versionPlayer(id,kind,label){
    if(kind==="picture")return preview(id,kind,label);
    // Load large clips only on demand.
    const play=button("Play",()=>{
      const el=preview(id,kind,label);
      el.autoplay=true;
      play.replaceWith(el);
    });
    play.setAttribute("aria-label","Play "+label);
    return play;
  }
  function weekUsed(d,a){
    return d.unmeasured?.includes(a) || !d.usage[a] ? "Weekly use not read yet" : d.usage[a].used+"% of the week so far";
  }
  function report(w){
    const d=record, player=$("loopPlayer"), box=$("loopReport");
    if(player.dataset.film!==w?.film){
      release(player);
      player.dataset.film=w?.film||"";
      if(w){
        const el=preview(w.film,"film","Your film");
        el.className="slate";player.append(el);
      }
    }
    if(!w)return;
    $("loopHeading").textContent=d.status==="done" && w.film===d.best?"Finished film":"Draft";
    const was=d.previous, change=[], weak=[], split=[], use=[];
    if(was && d.nudges.length){
      const m=d.nudges.at(-1);
      change.push(m.text);
      if(m.step)change.push("Went back to "+routes[m.step]+(m.forced?" at your request.":"."));
      for(const r of d.requests.filter(r=>r.phase==="route" && r.answer && r.answer.step!==m.step))
        split.push(author(r.by)+" wanted to go back to "+routes[r.answer.step]+".");
    }
    for(const [k,id] of Object.entries(w.takes)){
      const p=w.pieces[k];
      if(id && was?.takes[k]!==id){
        const v=d.pieces[k]?.versions.find(x=>x.take===id);
        change.push(piece(k)+" · "+(v?.sent_text||v?.wording||p.direction));
      }
      if(!id && was?.takes[k])change.push(piece(k)+" now has a stand-in.");
      if(p.objection)weak.push(piece(k)+" · "+p.objection);
    }
    if(was){
      for(const k of Object.keys(was.takes))if(!(k in w.takes))change.push(k+" removed");
      if(JSON.stringify(was.cut)!==JSON.stringify(w.cut)){
        change.push("The shot list changed.");
        w.cut.shots.forEach((s,i)=>{
          const before=was.cut.shots.find(x=>x.id===s.id);
          if(before && before.seconds!==s.seconds)change.push("Shot "+(i+1)+" · "+before.seconds+" s → "+s.seconds+" s");
        });
      }
    }
    if(w.notes)weak.push(w.notes);
    for(const [a,s] of Object.entries(d.decision?.dissent||{}))split.push(author(a)+" on the plan · "+s);
    for(const f of allFaults(w)){
      if(f.agree?.length || !Object.keys(f.disagree||{}).length)weak.push(piece(f.piece)+" · "+f.wrong+(f.only?" · "+f.only:""));
      for(const [a,why] of Object.entries(f.disagree||{}))split.push(piece(f.piece)+" · "+f.wrong+"\n"+author(a)+" disagrees · "+why);
    }
    if(!w.rank)weak.push("The group has not finished checking this film.");
    if(d.requests.some(r=>["watch","vote","compare"].includes(r.phase)&&!r.retry_about&&["unknown","invalid"].includes(r.state)))weak.push("Some reviews are missing.");
    const viewers=w.evidence?.viewers||[];
    weak.push(viewers.length?"Stills supplied to "+listed(viewers.map(author))+" only.":"No stills supplied.");
    weak.push("Nobody heard the sound. "+(w.evidence?.levels?"They got measured levels.":"No levels available."));
    if(!w.evidence?.words?.length)weak.push("No recognised speech.");
    if(w.evidence?.language)weak.push("Voice track · "+w.evidence.language.toUpperCase());
    for(const a of Object.keys(d.authors)){
      const count=d.requests.filter(r=>r.by===a).length+(d.orders||[]).filter(o=>o.by===a && o.runs==="plan" && o.state!=="interrupted").length;
      use.push(author(a)+" · "+count+" requests this turn · "+weekUsed(d,a));
    }
    use.push(durationText(d.elapsed)+" including waits and earlier turns", space()+" for this film and all its versions");
    const fresh=fold("What is new",change.join("\n")||"Same pieces.");
    fresh.append(fold("Shot list for this film",cutWords(w.cut)));
    const issues=fold("Where they disagree",split.join("\n\n")||"No disagreements recorded.");
    issues.append(make("strong","Weak points"),make("p",weak.join("\n")));
    box.replaceChildren(fresh,issues,fold("What it used",use.join("\n")));
  }
  function pieceRow(k,p,w){
    const wrapper=make("div","","loopPiece"), box=make("details"), label=piece(k);
    const chosen=w?w.takes[k]:p.take, last=p.versions.at(-1);
    const active=record.orders?.find(o=>o.piece===k && ["pending","sent"].includes(o.state));
    const state=record.status==="working" && active?"Making":
      ({todo:"Waiting",checking:"Checking",kept:"Ready",needs:"Needs you"})[p.state]||"Waiting";
    const head=make("summary",label+" · "+(w?(chosen?"Ready":"Missing"):state));
    box.append(head);
    if((w?.pieces[k]||p).objection)box.append(make("p",(w?.pieces[k]||p).objection,"small"));
    if(!p.versions.length)box.append(make("p",p.direction));
    for(const [i,v] of p.versions.entries()){
      const line=make("div","","loopVersion"), by=[v.maker,v.scene && v.by?"Written by "+author(v.by):"",v.took?durationText(v.took):""].filter(Boolean).join(" · ");
      line.append(make("strong","Version "+(i+1)+(chosen===v.take?" · Selected":"")),make("small",by),make("p",v.sent_text||v.wording));
      for(const c of v.comparisons){
        const review=[c.by?author(c.by):"",c.score!=null?c.score+"/10":"",c.verdict==="fits"?"Fits the evidence":c.verdict==="deferred"?(c.about==="sound"?"For sound · ":"For the clip · ")+c.change:c.change,c.reason,c.scope].filter(Boolean);
        line.append(make("p",review.join(" · "),"small"));
      }
      if(v.scene)line.append(button("Save scene text",async()=>{
        try{
          const source=await asset({id:v.scene},true);
          const link=make("a","Save scene text");
          link.href=source;link.download="scene-"+v.scene+".json";link.click();
        }catch(e){fail(e);}
      }));
      if(v.evidence?.word_check)line.append(make("small","Words · "+v.evidence.word_check));
      if(v.evidence?.levels)line.append(make("small",v.evidence.seconds+" s · "+v.evidence.levels.slice(0,8).join(", ")+" dBFS"));
      else if(["voice","music","sound"].includes(p.kind) && v.evidence)line.append(make("small","Loudness unavailable."));
      line.append(versionPlayer(v.take,p.kind,label));
      box.append(line);
    }
    wrapper.append(box);
    const id=(!w && p.state==="checking"?last?.take:chosen)||(!w&&last?.take);
    if(id)wrapper.append(versionPlayer(id,p.kind,label));
    return wrapper;
  }
  function watchLines(w,i){
    const block=make("div","","loopReview"), items=allFaults(w);
    block.append(make("h3","Watch "+(i+1)+(record.best===w.film?" · Chosen":"")));
    if(!items.length)block.append(make("small",w.rank?"No faults listed.":"Checking…"));
    for(const f of items){
      const agreed=f.agree||Object.keys(w.vote).filter(a=>w.vote[a][f.id]?.agree);
      const short=make("details"),summary=make("summary");
      const note=agreed.length?listed(agreed.map(author))+" agreed":w.rank?"No agreement":"Awaiting votes";
      summary.append(make("span",piece(f.piece)+" · "+f.wrong),make("small",note));
      const detail=[author(f.id[0])+" · "+f.weight+"/5",f.only,f.wrong,
        ({cut:"Change the cut",plan:"Change the plan",remake:"Remake"})[f.action]+" · "+f.change,
        f.applied?"Chosen for the next film":"",...Object.entries(f.disagree||{}).map(([a,s])=>author(a)+" · "+s)];
      short.append(summary,make("p",detail.filter(Boolean).join("\n")));
      block.append(short);
    }
    return block;
  }
  function need(k,p){
    const box=make("details","","loopBring"), file=make("input");
    box.append(make("summary",piece(k)+" · "+(uploads[k]?"File ready":p.bring.split(" · ")[0])),make("p",p.bring));
    if(uploads[k])box.append(make("small","Send a message to use this file in the next film."));
    else if(record.status==="your turn"){
      file.type="file";file.accept=({picture:".jpg,.jpeg,.png",clip:".mp4",moving:".mp4"})[p.kind]||".mp3,.m4a,.wav";
      file.setAttribute("aria-label","Bring "+piece(k));
      const use=async f=>{
        if(!f || busy || state.active || sending)return;
        if(f.size>2e8)return fail(Error("This file is larger than Studio takes."));
        busy=true;controls();
        try{
          await request(f,{id:saved.id,name:f.name,loop:record.run,piece:k});
          await load();
          message("File saved. Send a message to use it in the next film.");
        }catch(e){fail(e);}finally{busy=false;controls();}
      };
      file.onchange=()=>use(file.files[0]);
      box.ondragover=e=>{e.preventDefault();box.classList.add("drop");};
      box.ondragleave=()=>box.classList.remove("drop");
      box.ondrop=e=>{e.preventDefault();box.classList.remove("drop");use(e.dataTransfer.files[0]);};
      box.append(file);
    }
    return box;
  }
  function production(){
    const d=record, w=selected(), visible=w && !mine() && d.status!=="working";
    $("loopFilm").hidden=!visible;
    report(visible?w:null);
    const summary=$("loopSummary");
    summary.hidden=!d || !!mine() || d.status==="working";
    if(!summary.hidden){
      const missing=gaps[w?.film]||gaps.current||[];
      const steps={waiting:"Waiting",plan:"Planning",pieces:"Making and checking pieces",cut:"Cutting",review:"Reviewing the film"};
      const time=Object.entries(steps).filter(([k])=>d.spent?.[k]!=null)
        .map(([k,title])=>title+" · "+durationText(d.spent[k]));
      const earlier=d.elapsed-Object.values(d.spent||{}).reduce((a,b)=>a+b,0);
      if(earlier>.001)time.unshift("Earlier work without step times · "+durationText(earlier));
      time.push("Total so far · "+durationText(d.elapsed));
      if(d.unmeasured?.length)time.push("The last requests still need a weekly reading.");
      for(const old of d.earlier||[]){
        const use=Object.keys(old.usage).map(a=>author(a)+" "+weekUsed(old,a));
        time.push("Before continuing · "+[durationText(old.elapsed),...use].join(" · "));
      }
      summary.replaceChildren();
      if(missing.length)summary.append(make("h3","What is missing or still open"),...missing.map(x=>make("p",x)));
      summary.append(fold("Time spent",time.join("\n")));
    }
    const history=$("loopHistory"), plans=$("loopRuns"), cuts=$("loopCuts");
    history.hidden=!d || !!mine() || runs.length<2 && d.watches.length<2;
    if(!history.hidden){
      plans.parentElement.hidden=runs.length<2;cuts.parentElement.hidden=d.watches.length<2;
      plans.replaceChildren(...runs.map((id,i)=>new Option("Plan "+(runs.length-i)+(i===0?" · latest":""),id)));
      plans.value=d.run;
      cuts.replaceChildren(...d.watches.map((x,i)=>new Option("Film "+(i+1)+(x.film===d.best?" · chosen":""),x.film)));
      cuts.value=w?.film||"";
    }
    const takes=$("loopTakes"), faults=$("loopFaults"), needs=$("loopNeeds");
    $("loopWatch").hidden=!d?.watches.length;
    $("loopPieces").hidden=!d || d.step<4 || !Object.keys(d.table).length;
    const previousRows=new Map([...takes.children].map(x=>[x.dataset.piece,x]));
    const openNeeds=new Set([...needs.children].filter(x=>x.open).map(x=>x.dataset.piece));
    faults.replaceChildren();needs.replaceChildren();needs.hidden=true;
    if(!d)release(takes);
    if(!d)return;
    if(!$("loopPieces").hidden){
      for(const [k,p] of Object.entries(d.pieces)){
        const old=previousRows.get(k), order=d.orders?.find(o=>o.piece===k && ["pending","sent"].includes(o.state));
        const mark=JSON.stringify([d.run,d.status,visible?w?.film:null,p.state,p.take,p.versions.length,p.objection,
          p.versions.at(-1)?.evidence!==undefined,order?.piece===k && order.state]);
        if(old?.dataset.mark!==mark){
          const row=pieceRow(k,p,visible?w:null);
          row.dataset.mark=mark;row.dataset.piece=k;
          if(old && old.dataset.run===d.run)row.firstChild.open=old.firstChild.open;
          row.dataset.run=d.run;
          if(old){release(old);old.replaceWith(row);}else takes.append(row);
        }
        previousRows.delete(k);
        if(p.bring){
          const bring=need(k,p);bring.dataset.piece=k;bring.open=openNeeds.has(k);needs.append(bring);
        }
      }
    }
    for(const row of previousRows.values()){release(row);row.remove();}
    d.watches.forEach((x,i)=>faults.append(watchLines(x,i)));
    for(const x of d.needs){
      needs.append(fold(piece(x.piece)+" · "+x.name+" · about "+usd(x.price),x.why+"\nNothing bought. Planned instead · "+d.table[x.piece].name));
    }
    if(needs.children.length){needs.hidden=false;needs.prepend(make("h2","Needs you"));}
  }
  function result(){
    const d=record, choice=$("loopChoice"), rows=$("loopRows");
    production();
    const film=!$("loopFilm").hidden?selected():null, cut=film?.cut||d?.cut;
    choice.hidden=!cut || !!film;
    $("loopTable").hidden=!d || !Object.keys(d.table).length;
    if(!d){$("loopTalk").hidden=true;return;}
    if(!choice.hidden && choice.dataset.run!==d.run+d.watches.length){
      choice.dataset.run=d.run+d.watches.length;
      const v=d.decision, title=author(v.winner)+"’s shot list", explanation=[
        ...Object.entries(v.totals).map(([a,n])=>a+" · "+author(a)+" · "+n+" points"),v.tied?"Tie. "+d.tie:d.tie,
        ...Object.entries(v.reasons).map(([a,x])=>author(a)+" — "+x),
        ...Object.entries(v.dissent).map(([a,x])=>author(a)+" still disagrees\n"+x)];
      choice.replaceChildren(make("h2",title),make("p",d.cut.hook),fold("See the shots",cutWords(d.cut)),
        fold("Why it won and who disagreed",explanation.join("\n\n")));
    }
    const revision=d.run+d.requests.length+(film?.film||"");
    if(!$("loopTable").hidden && rows.dataset.run!==revision){
      rows.dataset.run=revision;
      rows.replaceChildren(...Object.entries(d.table).map(([k,x])=>{
        const box=fold("",piece(k)+" · "+x.name+" · "+where[x.runs]+"\n"+x.why+"\n"+(film?.pieces[k]?.direction||d.pieces[k].direction)),head=box.firstChild;
        const v=d.pieces[k].versions.find(v=>v.take===(film?film.takes[k]:d.pieces[k].take));
        const duration=v?.took?durationText(v.took):"—";
        for(const value of [piece(k),x.name,where[x.runs],duration,x.why])head.append(make("span",value));
        return box;
      }));
    }
    conversation();
  }
  function activity(){
    const job=mine(), d=record;
    $("loopNow").hidden=!d && !job || !!handover();
    $("loopActions").hidden=!job || !["working","paused","limit"].includes(d?.status);
    $("pausePlan").hidden=d?.status!=="working";
    const live=job && !job.batch && d?.status==="working" && d.run===job.round && d.step<4;
    const back=handover();
    $("loopTell").hidden=!live && !back;
    $("loopTo").textContent=d && Object.keys(d.authors).length-Object.keys(d.left_out).length===2?"Tell both":"Tell all three";
    $("loopReturn").hidden=!back;
    $("loopDone").hidden=!back || d.status==="done";
    if(back && d.status==="done")$("loopSent").textContent="It is done. A message starts a new turn.";
    $("loopKeep").hidden=!canKeep();
    $("loopDone").disabled=$("loopKeep").disabled=busy || sending;
    words.placeholder=back?"What should change?":"What should they keep in mind?";
    words.disabled=sending;
    $("tellPlan").textContent=back?"Send and start":"Send";
    $("tellPlan").disabled=busy || sending || !words.value.trim();
    $("loopRuns").disabled=$("loopCuts").disabled=!!state.active || busy || sending;
    if(current!=="brief" || view!=="film")panel.querySelectorAll("video,audio").forEach(x=>x.pause());
    const step=d?.step || (job?2:1);
    [...$("loopSteps").children].forEach((li,i)=>{
      if(i+1===step)li.setAttribute("aria-current","step");
      else li.removeAttribute("aria-current");
    });
    const ready=d?.status==="ready to make", bar=job?.bar;
    $("loopBar").hidden=!bar && !ready;
    $("loopBar").value=ready?1:bar?.done||0;
    $("loopUntil").textContent=job?(bar&&!job.waiting?(d?.step>=4?"This piece until about ":"until about ")+clock(bar.end):"No estimate yet"):"";
    $("loopSays").textContent=job?(job.waiting?(job.why?.why||"Waiting for Research."):job.step+"."):ready?"Ready to make.":d?.reason||"";
    if(d){
      const team=Object.keys(d.authors).filter(a=>!d.left_out[a]);
      const excluded=Object.entries(d.left_out).map(([a,why])=>author(a)+" is out. "+why);
      $("loopTeam").textContent=[team.length===2?"Two AIs · "+listed(team.map(author))+".":"",...excluded,
        d.limits.week+"% each · "+d.limits.minutes+" min at most",
        $("loopFilm").hidden && disk?"· "+space()+" on disk":""].filter(Boolean).join(" ");
    }else $("loopTeam").textContent="";
  }
  function buttons(n){
    if(n===undefined)n=Object.keys(names).filter(k=>$("use-"+k)?.checked).length;
    const again=resume(), running=!!mine();
    fields.inert=running;
    const back=handover(), limits=$("loopLimits");
    const parent=back?$("loopMore"):$("loopStart");
    if(limits.parentElement!==parent)parent.prepend(limits);
    $("loopStart").hidden=running || back || !again && !wish.open;
    $("loopTell").hidden=!back && !(running && !mine().batch && record?.step<4 && record.status==="working" && record.run===mine().round);
    startButton.disabled=busy || !!state.active || loading || n<2;
    startButton.textContent=again?"Continue":n===2?"Let both make it":"Let the three make it";
    $("loopCount").textContent=n<2?"Choose at least two":again?"Keep the finished work":(5*n+2)+" planning requests, then making and review";
    const same=project($("inproject").value)?.same;
    $("loopSame").hidden=!same || !Object.values(same).some(Boolean);
    $("loopSame").querySelector("p").textContent=same?Object.values(same).filter(Boolean).join("\n"):"";
  }
  async function load(){
    const id=saved?.id, rev=++generation;
    if(!id){activity();buttons();return;}
    const reply=await request(null,{id,loop:mine()?.round||selectedRun}), d=reply.loop;
    if(rev!==generation || saved?.id!==id)return;
    runs=reply.runs||[];uploads=reply.uploads||{};disk=reply.bytes||0;gaps=reply.gaps||{};
    const changed=d?.run!==record?.run;
    if(changed){
      selectedFilm="";$("loopRoute").value="";$("loopReturn").open=false;
      wish.open=!d || d.film_version!==saved.version;
      $("loopWeek").value=d?.limits.week??3;
      $("loopMinutes").value=d?.limits.minutes??30;
      words.value=pending(d?.run).get()?.text||"";
      $("loopSent").textContent="";
    }
    record=d;loading=false;
    const sent=d && pending(d.run).get()?.message;
    if(sent && d.messages.some(m=>m.id===sent)){
      pending(d.run).clear();words.value="";$("loopSent").textContent="Saved for their next turns.";
    }
    const mark=JSON.stringify([d?.run,d?.requests.length,d?.requests.at(-1)?.state,d?.messages.length,d?.status,d?.step,d?.orders?.map(o=>o.state),d?.watches.length,!!mine(),uploads,runs]);
    if(mark!==previous){result();previous=mark;}
    activity();buttons();
  }
  function open(){
    ++generation;
    selectedRun="latest";selectedFilm="";record=null;previous="";wish.open=true;loading=!!saved;
    $("loopWeek").value=3;$("loopMinutes").value=30;
    words.value="";$("loopSent").textContent="";
    result();activity();buttons();
    if(saved)load().catch(fail);
  }
  wish.ontoggle=()=>buttons();
  $("inproject").addEventListener("change",()=>buttons());
  startButton.onclick=async()=>{
    if(busy || state.active || !$("loopWeek").reportValidity() || !$("loopMinutes").reportValidity())return;
    const limits={week:+$("loopWeek").value,minutes:+$("loopMinutes").value};
    const continuing=resume()?record.run:null;
    if(!await save())return;
    const p=saved;
    let info;
    busy=true;controls();
    try{info=await request(null,{id:p.id,loop:continuing||"estimate"});}
    catch(e){return fail(e);}finally{busy=false;controls();}
    if(saved!==p || dirty || state.active || continuing && record?.run!==continuing)return;
    const [low,high]=info.estimate.map(durationText);
    const estimate="Work left · about "+low+" to "+high+" before waits or extra tries. "+
      (info.loop?.cut?"":"The estimate may change when the shot list is ready. ");
    if(!await confirmAction(continuing?"Continue this plan?":"Plan with "+listed(p.team.map(a=>names[a]))+"?",
      estimate+terms(limits,info.loop?.status==="limit"),
      continuing?"Continue":"Start",true))return;
    if(busy || dirty || saved!==p)return;
    busy=true;controls();
    try{
      selectedRun="latest";
      await request({make:true,do:continuing?"loop-resume":"loop-start",round:continuing,id:p.id,version:p.version,included_only:true,...limits});
      loading=true;wish.open=false;message();await refresh();panel.scrollIntoView({block:"start"});
    }catch(e){fail(e);}finally{busy=false;controls();}
  };
  $("pausePlan").onclick=async()=>{
    const job=mine();if(!job)return;
    try{await request({do:"loop-pause",id:job.id,round:job.round});await refresh();}catch(e){fail(e);}
  };
  $("stopPlan").onclick=()=>$("stop").click();
  words.oninput=()=>{
    if(record)pending(record.run).set(words.value && {message:ident(),text:words.value});
    $("loopSent").textContent="";activity();
  };
  $("tellPlan").onclick=async()=>{
    const job=mine(), m=pending(record?.run).get();
    if(sending || !m?.text.trim())return;
    if(handover())return nudge(m);
    if(!job || job.round!==record?.run)return;
    sending=true;activity();
    try{
      await request({do:"loop-tell",id:job.id,round:job.round,...m});
      const draft=pending(job.round,job.id);
      if(draft.get()?.message===m.message){
        draft.clear();
        if(record?.run===job.round){words.value="";$("loopSent").textContent="Saved for their next turns.";}
      }
      await refresh();
    }catch(e){fail(e);}finally{sending=false;activity();}
  };
  function terms(limits,fresh=false){
    return "They can make pictures, sounds and scenes using your plans and this PC. They share the first scene to keep the same look. Scenes run only in the sealed area. Reviews share stills with supported AIs, plus text, speech times and sound levels. No paid orders. Up to "+limits.week+"% each and "+limits.minutes+" minutes"+
      (fresh?" from now. Earlier use stays on the record.":", including work since the last limits began.")+
      " Requests in progress can go over the weekly share. Cutting on this PC can take up to 90 seconds more.";
  }
  async function nudge(m){
    const d=record, p=saved, film=selected().film;
    if(!$("loopWeek").reportValidity() || !$("loopMinutes").reportValidity())return;
    const limits={week:+$("loopWeek").value,minutes:+$("loopMinutes").value};
    if(!await confirmAction("Send to the team?","Time depends on the step you or the team choose and what needs changing. "+terms(limits),"Send",true))return;
    if(!handover() || saved!==p || record.run!==d.run || sending || busy)return;
    const step=Number($("loopRoute").value)||null;
    sending=true;activity();
    try{
      const r=await request({do:"loop-nudge",id:p.id,version:p.version,round:d.run,film,step,...m,...limits,included_only:true});
      pending(d.run,p.id).clear();words.value="";selectedRun=r.round;loading=true;
      message();await refresh();panel.scrollIntoView({block:"start"});
    }catch(e){fail(e);}finally{sending=false;activity();}
  }
  $("loopKeep").onclick=$("loopDone").onclick=async()=>{
    if((!handover() && !canKeep()) || sending || busy)return;
    sending=true;activity();
    try{
      await request({do:"loop-done",id:saved.id,version:saved.version,round:record.run,film:selected().film});
      await load();
    }catch(e){fail(e);}finally{sending=false;activity();}
  };
  $("loopRuns").onchange=()=>{
    selectedRun=$("loopRuns").value;load().catch(fail);
  };
  $("loopCuts").onchange=()=>{
    selectedFilm=$("loopCuts").value;result();
  };
  return {open,activity,owns,controls:buttons,get wasRunning(){return wasRunning;},async refresh(){
    const ended=wasRunning && !mine();
    wasRunning=!!mine();activity();
    if(view==="film" && saved && (wasRunning || ended || loading || record?.status==="working"))await load();
  }};
})();
