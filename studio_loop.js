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
    object:"Checked the tools",settle:"Settled the choices",note:"Read your message"};
  const where={pc:"This PC",plan:"Your plan",hand:"By hand"};
  const types={picture:"Picture",clip:"Clip",voice:"Voice",sound:"Sound",music:"Music",moving:"Moving text"};
  const pending=new Map();
  let record=null, generation=0, previous="", loading=false, sending=false, wasRunning=false;
  const mine=()=>state.active?.loop && state.active.id===saved?.id ? state.active : null;
  const resume=()=>record && !dirty && record.film_version===saved?.version && ["paused","stopped","limit"].includes(record.status);
  const author=a=>names[record.authors[a]]||a;
  const piece=k=>{
    const p=record.pieces[k];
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
      default:
        for(const [k,x] of Object.entries(a)){
          const tool=x.tool==="hand"?"Your own file":record.tool_names[x.tool];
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
  function result(){
    const d=record, choice=$("loopChoice"), needs=$("loopNeeds"), rows=$("loopRows");
    choice.hidden=!d?.cut;
    needs.hidden=!d?.needs.length;
    $("loopTable").hidden=!d || !Object.keys(d.table).length;
    if(!d){$("loopTalk").hidden=true;return;}
    if(d.cut && choice.dataset.run!==d.run){
      choice.dataset.run=d.run;
      const v=d.decision, title=author(v.winner)+"’s shot list", explanation=[
        ...Object.entries(v.totals).map(([a,n])=>a+" · "+author(a)+" · "+n+" points"),v.tied?"Tie. "+d.tie:d.tie,
        ...Object.entries(v.reasons).map(([a,x])=>author(a)+" — "+x),
        ...Object.entries(v.dissent).map(([a,x])=>author(a)+" still disagrees\n"+x)];
      choice.replaceChildren(make("h2",title),make("p",d.cut.hook),fold("See the shots",cutWords(d.cut)),
        fold("Why it won and who disagreed",explanation.join("\n\n")));
    }
    if(!needs.hidden && needs.dataset.run!==d.run){
      needs.dataset.run=d.run;
      needs.replaceChildren(make("h2","Needs you"),make("p","Nothing has been bought. The free choice is in the plan.","small"));
      for(const x of d.needs)needs.append(fold(piece(x.piece)+" · Use "+x.name+" for about "+usd(x.price)+"?",x.why+"\nWithout it — "+d.table[x.piece].name));
    }
    if(!$("loopTable").hidden && rows.dataset.run!==d.run){
      rows.dataset.run=d.run;
      rows.replaceChildren(...Object.entries(d.table).map(([k,x])=>{
        const box=fold("",piece(k)+" · "+x.name+" · "+where[x.runs]+"\n"+x.why+"\n"+d.pieces[k].direction),head=box.firstChild;
        const duration=x.seconds<60?"~"+x.seconds+" s":"~"+Math.round(x.seconds/60)+" min";
        for(const value of [piece(k),x.name,where[x.runs],duration,x.why])head.append(make("span",value));
        return box;
      }));
    }
    conversation();
  }
  function activity(){
    const job=mine(), d=record;
    $("active").hidden=!state.active || !!job && current==="brief" && view==="film";
    $("loopNow").hidden=!d && !job;
    $("loopActions").hidden=!job || !["working","paused"].includes(d?.status);
    $("pausePlan").hidden=d?.status!=="working";
    const accepting=job && d?.status==="working" && d.run===job.round;
    $("loopTell").hidden=!accepting && !words.value;
    $("tellPlan").disabled=!accepting || sending || !words.value.trim();
    const step=d?.step || (job?2:1);
    [...$("loopSteps").children].forEach((li,i)=>{
      if(i+1===step)li.setAttribute("aria-current","step");
      else li.removeAttribute("aria-current");
    });
    const ready=d?.status==="ready to make", bar=job?.bar;
    $("loopBar").hidden=!job && !ready;
    $("loopBar").value=ready?1:bar?.done||0;
    $("loopUntil").textContent=job?(bar&&!job.waiting?"until about "+clock(bar.end):"No estimate yet"):"";
    $("loopSays").textContent=job?(job.waiting?"Waiting for Research.":job.step+"."):d?.reason||"";
    if(d){
      const team=Object.keys(d.authors).filter(a=>!d.left_out[a]);
      const excluded=Object.entries(d.left_out).map(([a,why])=>author(a)+" is out. "+why);
      $("loopTeam").textContent=[team.length===2?"Two AIs · "+listed(team.map(author))+".":"",...excluded,
        d.limits.week+"% each · "+d.limits.minutes+" min at most"].filter(Boolean).join(" ");
    }else $("loopTeam").textContent="";
  }
  function buttons(n){
    if(n===undefined)n=Object.keys(names).filter(k=>$("use-"+k)?.checked).length;
    const again=resume(), running=!!mine();
    fields.inert=running;
    $("loopStart").hidden=running || !again && !wish.open;
    startButton.disabled=busy || !!state.active || loading || n<2;
    startButton.textContent=again?"Continue":"Let the three make it";
    $("loopCount").textContent=n<2?"Choose at least two":again?"Keep the finished answers":"Usually "+(5*n+2)+" text requests";
    const same=project($("inproject").value)?.same;
    $("loopSame").hidden=!same || !Object.values(same).some(Boolean);
    $("loopSame").querySelector("p").textContent=same?Object.values(same).filter(Boolean).join("\n"):"";
  }
  async function load(){
    const id=saved?.id, rev=++generation;
    if(!id){activity();buttons();return;}
    const {loop:d}=await request(null,{id,loop:"latest"});
    if(rev!==generation || saved?.id!==id)return;
    const changed=d?.run!==record?.run;
    if(changed){
      wish.open=!d || d.film_version!==saved.version;
      $("loopWeek").value=d?.limits.week??3;
      $("loopMinutes").value=d?.limits.minutes??30;
      words.value=pending.get(d?.run)?.text||"";
      $("loopSent").textContent="";
    }
    record=d;loading=false;
    if(d && d.messages.some(m=>m.id===pending.get(d.run)?.message)){
      pending.delete(d.run);words.value="";$("loopSent").textContent="Saved for their next turns.";
    }
    const mark=JSON.stringify([d?.run,d?.requests.length,d?.requests.at(-1)?.state,d?.messages.length,d?.status]);
    if(mark!==previous){result();previous=mark;}
    activity();buttons();
  }
  function open(){
    ++generation;
    record=null;previous="";wish.open=true;loading=!!saved;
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
    if(!await confirmAction(continuing?"Continue this plan?":"Plan with "+listed(p.team.map(a=>names[a]))+"?",
      "They’ll debate the brief and choose tools. Only text goes to your plans. No pictures or sounds will be made. The limits are "+limits.week+"% each and "+limits.minutes+" minutes.",
      continuing?"Continue":"Start",true))return;
    if(busy || dirty || saved!==p)return;
    busy=true;controls();
    try{
      await request({do:continuing?"loop-resume":"loop-start",round:continuing,id:p.id,version:p.version,included_only:true,...limits});
      loading=true;wish.open=false;message();await refresh();panel.scrollIntoView({block:"start"});
    }catch(e){fail(e);}finally{busy=false;controls();}
  };
  $("pausePlan").onclick=async()=>{
    const job=mine();if(!job)return;
    try{await request({do:"loop-pause",id:job.id,round:job.round});await refresh();}catch(e){fail(e);}
  };
  $("stopPlan").onclick=()=>$("stop").click();
  words.oninput=()=>{
    if(record)pending.set(record.run,{message:ident(),text:words.value});
    $("loopSent").textContent="";activity();
  };
  $("tellPlan").onclick=async()=>{
    const job=mine(), m=pending.get(record?.run);
    if(!job || job.round!==record?.run || sending || !m?.text.trim())return;
    sending=true;activity();
    try{
      await request({do:"loop-tell",id:job.id,round:job.round,...m});
      if(pending.get(job.round)===m){
        pending.delete(job.round);
        if(record?.run===job.round){words.value="";$("loopSent").textContent="Saved for their next turns.";}
      }
      await refresh();
    }catch(e){fail(e);}finally{sending=false;activity();}
  };
  return {open,activity,controls:buttons,get wasRunning(){return wasRunning;},async refresh(){
    const ended=wasRunning && !mine();
    wasRunning=!!mine();activity();
    if(view==="film" && saved && (wasRunning || ended || loading || record?.status==="working"))await load();
  }};
})();
