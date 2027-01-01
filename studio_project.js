// The project conversation shares Studio's authenticated requests, editor and media player.
const projectPage=(()=>{
  const words=$("projectWords"), send=$("projectSend"), log=$("projectHistory");
  const question=$("askQuestion"), plan=$("suggestPlan");
  const waiting="Waiting for Studio and Research to finish.";
  const phases={answer:"Answer",proposal:"Proposal",criticism:"Criticism",plan:"Common plan"};
  const states={changed:"Plan replaced",later:"Set aside",stopped:"Stopped",interrupted:"Stopped",
    running:"Under way",stopping:"Stopping",finished:"Plan ended"};
  let data=null, generation=0, draftId="", parent="", sending=false, previous="", nowMark="", watchMark="";
  let kind="work", automatic=true;
  const draft=id=>trioDraft("project",id);
  function remember(){
    draft(here).set(words.value && {text:words.value,kind,automatic,parent,draftId,
      minutes:$("planMinutes").value,week:$("planWeek").value});
  }
  function say(value="",error=false){
    const note=$("projectNotice");
    note.hidden=!value;note.textContent=value;note.classList.toggle("error",error);
  }
  function cost(){
    const team=data?.team||[], work=kind==="work";
    if(work && team.length===1)return "A plan needs at least two AIs. You can still ask a question.";
    const rates=team.filter(a=>data.estimates[a]).map(a=>{
      const share=data.estimates[a];
      return names[a]+(share<.5?" under half a percent":" about "+Math.round(share*2)/2+"%");
    });
    return !team.length?"No AI is switched on.":(work?
      listed(team.map(a=>names[a]))+" · Up to "+(team.length+2)+" text requests for a plan. ":
      team.length===1?"One request to "+names[team[0]]+". ":
      "One request to one AI. If it can’t answer, the others can try once each. ")+
      (rates.length?"Past share of the week per request — "+rates.join(", ")+". ":"")+
      "Stops at the share you keep. No film starts.";
  }
  function controls(){
    const work=kind==="work";
    question.setAttribute("aria-pressed",!work);plan.setAttribute("aria-pressed",work);
    $("changing").hidden=!parent;
    $("suggestions").hidden=!!parent;
    $("planLimits").hidden=!work;
    $("sendCost").textContent=!data?"Checking who is on…":data.talking?"Wait for the current discussion to end.":cost();
    send.disabled=sending || !data || data.team.length<(work?2:1) || !words.value.trim() || !!data.talking;
    words.disabled=sending;question.disabled=plan.disabled=sending || !!parent;
    for(const id of ["planWeek","planMinutes","cancelChange"])$(id).disabled=sending;
    for(const b of $("suggestions").children)b.disabled=sending;
  }
  function edit(m,focus=true){
    parent=m?.id||"";draftId=ident();words.value="";say();automatic=true;kind="work";
    if(m){
      $("changing").firstElementChild.textContent="Change “"+m.plan.headline+"”";
      $("planWeek").value=m.plan.limits.week;$("planMinutes").value=m.plan.limits.minutes;
    }
    words.placeholder=m?"What should change?":"Tell the project what you want…";
    remember();controls();if(focus)words.focus();
  }
  $("cancelChange").onclick=()=>edit(null);
  $("projectMenu").addEventListener("click",e=>{if(e.target.closest("button"))$("projectMenu").open=false;});
  words.oninput=()=>{
    if(!parent && automatic){
      const request=/^\s*(?:can|could|will|would) you (?:please )?(make|create|redo|change|update|improve|shorten|plan)\b/i.test(words.value);
      const question=/[?？]\s*$|^\s*(what|when|who|why|where|how|which|is|are|has|have|did|does)\b/i.test(words.value);
      kind=question && !request?"question":"work";
    }
    draftId=ident();remember();controls();
  };
  function choose(value){
    if(kind!==value)draftId=ident();
    kind=value;automatic=false;remember();controls();
  }
  question.onclick=()=>choose("question");plan.onclick=()=>choose("work");
  $("planWeek").oninput=$("planMinutes").oninput=()=>{draftId=ident();remember();};
  for(const b of $("suggestions").children)b.onclick=()=>{
    words.value=b.textContent.replace(/…$/," ");words.oninput();words.focus();
  };
  send.onclick=async()=>{
    if(send.disabled || !data)return;
    const id=here, work=kind==="work";
    if(work && (!$("planWeek").checkValidity() || !$("planMinutes").checkValidity())){
      $("planLimits").open=true;$("planWeek").reportValidity();$("planMinutes").reportValidity();return;
    }
    const q={do:parent?"project-change":"project-send",id,parent,message:draftId,kind,
      text:words.value,team:data.team,minutes:+$("planMinutes").value,week:+$("planWeek").value};
    sending=true;controls();say();
    try{
      if(!data.confirmed){
        const detail=cost()+" "+listed(q.team.map(a=>names[a]))+" can read the briefs, openings, shared details and recent conversation. No private notes or footage."+
          " For messages here, Studio will ask again in 30 days or if the team changes."+(state.active?" "+waiting:"");
        if(!await confirmAction(work?"Ask for a plan?":"Send your question?",detail,"Send",true))return;
        q.included_only=true;
      }
      if(view!=="project" || id!==here)return;
      await request(q);
      draft(id).clear();
      if(view!=="project" || id!==here)return;
      edit(null,false);await load();
    }catch(e){if(here===id){say(e.message,true);await load();}}
    finally{sending=false;controls();}
  };
  function keepRule(m){
    const field=$("same-about");
    const next=[field.value,m.text].filter(Boolean).join("\n");
    if(next.length>field.maxLength){say("Make the shared rules shorter first.",true);return;}
    $("samebox").open=true;field.value=next;field.oninput();
    $("sameSaid").textContent="Check the rule and save to keep it.";
    field.focus();
  }
  async function act(action,m,button,feedback,check){
    if(button.disabled || check && !check.checked)return;
    const id=here;button.disabled=true;
    try{
      if(action==="project-start" && data.off){feedback.textContent=data.off;feedback.className="error";return;}
      if(action==="project-stop" && !await confirmAction(m.plan?"Stop the whole plan?":"Stop the discussion?",
        m.plan?"The current film stops. No more films in this plan will start. All versions stay.":
        "Your message stays. A request already sent may have used your plan.","Stop",false,true))return;
      if(view!=="project" || id!==here)return;
      await request({do:action,id,message:m.id,digest:m.digest,included_only:action==="project-start"});
      if(parent===m.id)edit(null);
      await refresh();
    }catch(e){feedback.textContent=e.message;feedback.className="small error";}
    finally{button.disabled=!!check && !check.checked;}
  }
  function action(label,what,m,feedback,cls="mini",check=null){
    const b=button(label,()=>act(what,m,b,feedback,check),cls);
    return b;
  }
  function discussion(m){
    const box=make("details","","small");
    box.id="discussion-"+m.id;
    box.append(make("summary","How they decided"));
    for(const c of m.calls){
      const r=c.reply;
      if(m.plan && c.phase==="plan" && r)continue;
      let line=c.error || (m.state==="talking"?"Waiting for a reply…":"Reply unknown. No repeat request.");
      if(typeof r==="string")line=r;
      else if(r)line=[r.headline,r.why,...r.films.map(f=>f.title+" · "+f.change)].join("\n");
      box.append(make("strong",names[c.ai]+" · "+phases[c.phase]),make("p",line));
    }
    return box;
  }
  function offer(m,opened){
    const p=m.plan,n=p.films.length, limits=p.limits, box=make("div","","offer stack");
    box.id="plan-"+m.id;
    box.append(make("h3",p.headline),make("p",p.why));
    const films=make("ol"), exact=make("details"), directions=make("ol");
    exact.id="directions-"+m.id;exact.open=opened.has(exact.id);
    exact.append(make("summary","Exact directions"),directions);
    for(const f of p.films){
      const li=make("li"), full=make("li");
      li.append(make("strong",(f.id?"":"New film · ")+f.title),
        make("span"," · Film: "+f.seconds+" s · Up to "+limits.minutes+" min of work","small"));
      if(f.short)li.append(make("p",(f.first?"Make this film for the first time from its shot list. ":"")+f.short));
      films.append(li);
      const lines=f.change.replace(/\s+(?=[[(]?\d+(?:\.\d+)?s?\s*[-–—]\s*\d+(?:\.\d+)?\s*s\b)/gi,"\n");
      full.append(make("strong",f.title),make("p",lines));directions.append(full);
    }
    box.append(films,exact);
    const jobs=make("div","","jobs small");
    for(const [a,job] of Object.entries(p.jobs)){
      const row=make("span");
      row.append(make("strong",names[a]),make("span"," · "+job));jobs.append(row);
    }
    box.append(jobs,make("p","Up to "+limits.week+"% of each AI’s week per film."+
      (n>1?" Across "+n+" films, up to "+(n*limits.minutes)+" min and "+(n*limits.week)+"% each.":"")+
      " Waiting counts. A step in progress may go slightly over the weekly share. Cutting on this PC can take up to 90 seconds more per film."+
      " One film at a time. Waits while Research works. No paid tools."+
      (p.films.some(f=>f.id && !f.first)?" Old versions stay.":""),"small"));
    if(m.state==="plan"){
      const row=make("div","","row"),feedback=make("small");
      feedback.setAttribute("role","status");
      const check=data.off?null:make("input");
      const start=action("Start","project-start",m,feedback,"primary",check);
      if(data.off){start.disabled=true;feedback.textContent=data.off;}
      else{
        box.append(make("p","All named AIs can plan and review. They can make pictures, sounds and scenes on your plans and this PC. Reviews share stills, words, speech times and sound levels.","small"));
        const guard=make("label","","check");
        check.type="checkbox";start.disabled=true;
        guard.append(check,make("span","I checked that these subscriptions have paid extras and automatic purchases off."));
        check.onchange=()=>{start.disabled=!check.checked;};
        box.append(guard);
        if(data.team.length<2 || data.team.join()!==Object.keys(p.jobs).join()){
          check.disabled=true;feedback.textContent="Check who is on and ask for a new plan.";
        }else if(data.talking || state.active){
          check.disabled=true;feedback.textContent="Start when the current work ends.";
        }
      }
      row.append(start,feedback,button("Ask for changes",()=>edit(m)),action("Set aside","project-later",m,feedback,"quiet mini"));
      box.append(row);
    }else{
      const skipped=m.results?.filter(r=>r.status==="stopped").length;
      box.append(make("strong",states[m.state]+(skipped?" · "+many(skipped,"film")+" stopped":"")));
      if(m.state==="later"){
        const row=make("div","","row"),feedback=make("small");
        feedback.setAttribute("role","status");
        row.append(action("Bring back","project-restore",m,feedback),feedback);box.append(row);
      }
    }
    return box;
  }
  function conversation(){
    const mark=JSON.stringify([data.messages,data.off,data.team,!!data.talking,!!state.active]);
    if(previous===mark)return;
    const opened=new Set([...log.querySelectorAll("details[open]")].map(x=>x.id));
    const scroll=log.scrollTop, last=log.lastElementChild;
    const follow=(!previous || log.scrollHeight-scroll-log.clientHeight<2) && !words.value &&
      !document.activeElement?.matches("textarea,input,select") && !log.contains(document.activeElement);
    previous=mark;log.replaceChildren();
    for(const m of data.messages){
      const article=make("article","","stack"), person=make("div","","person");
      article.id="msg-"+m.id;
      person.append(make("small","You · "+day(m.time)),make("p",m.text));
      if(m.kind==="work"){
        const rule=button("Use for all films",()=>keepRule(m));
        rule.title="Copy to the rules for you to check and save.";
        person.append(rule);
      }
      article.append(person);
      if(m.answer)article.append(make("p",m.answer,"common"));
      const failed=[...new Set(m.calls.filter(c=>c.error || !c.reply && m.state!=="talking").map(c=>names[c.ai]))];
      if(failed.length)article.append(make("small","Some replies are missing from "+listed(failed)+"."));
      const card=m.plan && offer(m,opened);
      if(card)article.append(card);
      if(m.note)article.append(make("p",m.note,"muted"));
      if(m.state==="talking")article.append(make("p",state.active?waiting:m.kind==="question"?"Looking into your question…":"Working out a plan…","muted"));
      if(m.calls.length && (m.kind==="work" || m.calls.length>1)){
        const box=discussion(m);box.open=opened.has(box.id);(card||article).append(box);
      }
      log.append(article);
    }
    if(!data.messages.length)log.append(make("p",inProject(here).length?
      "Ask about the films or tell us what you’d like to change.":"Tell us what you’d like your first film to show.","muted"));
    const latest=log.lastElementChild, reply=latest.querySelector(".common,.offer");
    const fresh=latest.id!==last?.id || !last?.querySelector(".common,.offer");
    if(follow && reply && fresh){
      log.scrollTop=reply.offsetTop-4;
    }else if(follow && !reply && (latest.id!==last?.id || data.messages.at(-1)?.state==="talking")){
      log.scrollTop=log.scrollHeight;
    }else log.scrollTop=scroll;
  }
  function owns(a){
    return !!(view==="project" && here && a && (a.batch?.project===here || inProject(here).some(f=>f.id===a.id)));
  }
  function rightNow(){
    const a=state.active, talk=data.messages.find(m=>m.state==="talking");
    const mine=owns(a);
    const m=data.messages.find(m=>m.id===a?.batch?.message);
    const pending=talk?.calls.filter(c=>!c.reply && !c.error);
    const plans=data.messages.filter(x=>x.state==="plan").map(x=>[x.id,x.plan.headline]);
    const mark=JSON.stringify([a?.round,a?.step,a?.waiting,a?.why,a?.bar,m?.state,mine,pending,talk?.id,plans]);
    if(mark===nowMark)return;
    nowMark=mark;
    const box=$("projectNow"), feedback=make("small");
    feedback.setAttribute("role","status");box.replaceChildren();
    if(mine){
      box.append(make("strong",a.title),make("p",a.why?.why || (a.waiting?"Waiting for Research.":a.step)));
      if(a.paid)box.append(make("strong","Paid Google order"));
      const bar=make("progress");bar.max=1;bar.setAttribute("aria-label","Work on this film");
      if(a.bar && !a.waiting)bar.value=a.bar.done;
      const until=a.why?.end || (!a.waiting && a.bar?.end);
      box.append(bar,make("small",until?"This step until about "+clock(until):"No end time yet."));
      if(m){
        const next=m.plan.films[m.at+1];
        box.append(make("small","Film "+(m.at+1)+" of "+m.plan.films.length+(next?" · Next up, "+next.title:" · Last in this plan")));
      }
      const buttons=make("div","","row");
      buttons.append(button(m?"Stop this film":$("stop").textContent,()=>{
        if(a.round===state.active?.round)$("stop").click();
      },"mini stop"));
      if(m && m.state==="running")buttons.append(action("Stop whole plan","project-stop",m,feedback,"mini stop"));
      box.append(buttons);
    }
    if(talk){
      const label=pending.length?listed(pending.map(c=>names[c.ai]))+" · "+phases[pending[0].phase]:"Preparing a reply…";
      const row=make("div","","row");
      row.append(make("span",a?waiting:label),action("Stop discussion","project-stop",talk,feedback,"mini stop"));box.append(row);
    }
    if(plans.length){
      box.append(make("p",many(plans.length,"plan")+" waiting for you","muted"));
      for(const [id,title] of plans){
        const link=make("a",title);
        link.href="#plan-"+id;
        link.onclick=e=>{e.preventDefault();$("plan-"+id).scrollIntoView({block:"start"});};
        box.append(link);
      }
    }else if(!mine && !talk)box.append(make("p","Nothing running in this project.","muted"));
    box.append(feedback);
  }
  function releaseWatch(){
    for(const video of $("watchList").querySelectorAll("video")){
      video.pause();video.removeAttribute("src");
      const key=video.dataset.media+false;
      urls.get(key)?.then(url=>URL.revokeObjectURL(url),()=>{});urls.delete(key);
    }
    $("watchList").replaceChildren();
  }
  function watch(){
    const mark=JSON.stringify(data.ready);
    if(watchMark===mark)return;
    watchMark=mark;releaseWatch();
    const box=$("watchList"),more=make("details"),rest=make("div","","stack");
    if(!data.ready.length)box.append(make("p","Finished films appear here.","muted"));
    for(const [i,f] of data.ready.entries()){
      const row=make("div","","stack"),top=make("div","","spread");
      const play=button("▶ Play",async()=>{
        const video=make("video");video.controls=true;video.dataset.media=f.media;
        video.setAttribute("aria-label","Play "+f.title);play.remove();row.append(video);
        try{
          const url=await asset({id:f.media},false,f.id);
          if(video.isConnected){video.src=url;video.play().catch(()=>{});}
        }catch{video.replaceWith(make("small","This film could not be opened."));}
      },"next mini");
      top.append(make("strong",f.title),play);
      row.append(top,make("small",day(f.time)+" · "+f.change),button("Open film",()=>openFilm(f.id).catch(fail),"quiet way mini"));
      (i<3?box:rest).append(row);
    }
    if(rest.children.length){more.append(make("summary","Show "+rest.children.length+" more"),rest);box.append(more);}
  }
  async function load(){
    const id=here, n=++generation;
    if(!id || view!=="project")return;
    try{
      const reply=await request(null,{project:id});
      if(n!==generation || id!==here || view!=="project")return;
      data=reply;
      $("projectIntro").textContent=data.team.length===3?"You talk to the project. The three AIs decide together which films need work and who does what.":
        data.team.length===2?"You talk to the project. "+listed(data.team.map(a=>names[a]))+" decide together which films need work and who does what.":
        data.team.length?"Only "+names[data.team[0]]+" is switched on.":"No AI is switched on.";
      controls();conversation();rightNow();watch();
    }catch(e){if(n===generation)say(e.message,true);}
  }
  function leave(){
    ++generation;
    releaseWatch();data=null;previous=watchMark=nowMark="";log.replaceChildren();$("projectNow").replaceChildren();
  }
  function open(){
    if(!here)return;
    const saved=draft(here).get();
    words.value=saved?.text||"";kind=saved?.kind||"work";automatic=saved?.automatic??true;
    draftId=saved?.draftId||ident();parent=saved?.parent||"";
    $("planWeek").value=saved?.week??3;$("planMinutes").value=saved?.minutes??30;$("planLimits").open=false;
    $("changing").firstElementChild.textContent="Ask for changes";
    words.placeholder=parent?"What should change?":"Tell the project what you want…";
    say();controls();load();
  }
  return {open,leave,load,owns};
})();
