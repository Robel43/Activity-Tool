/* Suggestions and selections belong to this tab; requests are saved on the server. */
const Titles={plan:null,history:[],selected:new Set(),levels:'Both',scenes:0,busy:false,polling:false};

async function openTitlePlan(id=''){
 await saveReviewIfNeeded();await saveProject(true);
 if(S.dirty)throw Error('Save your latest edits before opening title suggestions.');
 const navigation=++S.navigation;
 const history=await api('/api/title-plans');
 const wanted=id||history[0]?.id;
 const plan=wanted?await api('/api/title-plans/'+wanted):null;
 if(S.navigation!==navigation)return;
 if(Titles.plan?.id!==plan?.id)Titles.selected.clear();
 Titles.plan=plan;Titles.history=history;S.view='titles';S.error='';stopPlayer();render();
}

function titleSelectable(item){return !item.requestId;}
function titleOptions(){return Titles.plan?.items.filter(titleSelectable)||[];}
function titleCount(){return titleOptions().filter(i=>Titles.selected.has(i.id)).length;}
function titleGeneratorPage(){
 const p=Titles.plan,options=titleOptions(),pending=['Queued','Running'].includes(p?.generation?.state);
 return `<div class="page-head"><div><h1>Title generator</h1><p>Choose titles, then create their activities.</p></div>${button(p?'New suggestions':'Suggest titles','generateTitles','spark','primary',Titles.busy||pending?'disabled':'')}</div>
 <p class="help">Codex AI suggests three fresh titles per category. It reviews existing activities, pending drafts and earlier suggestions to avoid repeats.</p>
 ${Titles.history.length?`<label class="field title-history">Saved suggestions<select id="titleHistory" ${Titles.busy?'disabled':''}>${Titles.history.map((h,i)=>`<option value="${h.id}" ${p?.id===h.id?'selected':''}>${new Date(h.created*1000).toLocaleString()} · ${h.requested} activities requested</option>`).join('')}</select></label>`:''}
 ${p?.generation&&p.generation.state!=='Ready'?`<section class="card" role="status"><h2>AI title generation ${pill(p.generation.state,'blue')}</h2><p>${esc(p.generation.reason||'The Codex CLI is preparing your suggestions. They will appear here automatically.')}</p><p class="help">No prompts need copying. If the runner is offline, start it once using Start Codex Runner.cmd.</p></section>`:''}
 ${!p?'<div class="empty"><h2>Find your next activities</h2><p>Ask Codex AI for 21 fresh suggestions across the seven skill categories.</p></div>':!p.items.length?'':`
 <fieldset class="title-choices" ${Titles.busy?'disabled':''}><legend class="sr-only">Suggested activity titles</legend>
 <section class="card title-createbar"><label class="title-select-all"><input type="checkbox" id="titleSelectAll" ${options.length?'':'disabled'}> Select all available</label>
 <div class="title-create-options"><label class="field">Versions<select id="titleLevels">${['Both','Lower Level','Level 1'].map(l=>`<option ${Titles.levels===l?'selected':''}>${l}</option>`).join('')}</select></label><label class="field">Story scenes<select id="titleScenes">${[[0,'Choose 5 or 6'],[5,'5 scenes'],[6,'6 scenes']].map(([n,l])=>`<option value="${n}" ${Titles.scenes===n?'selected':''}>${l}</option>`).join('')}</select></label></div>
 <div class="row"><span id="titleSelectedCount" role="status">${titleCount()} selected</span>${button(Titles.busy?'Preparing activities…':'Create selected activities','createTitleActivities','play','primary',Titles.busy||!titleCount()?'disabled':'')}</div>
 <p class="help">Selected titles enter the Codex queue. Keep the runner running; validated activities appear in Activities for review. This step does not generate audio.</p></section>
 <div class="title-category-grid">${p.categories.map((category,n)=>{const items=p.items.filter(i=>i.category===category);return `<section class="card title-category"><div class="title-category-head"><span class="qnum">${n+1}</span><h2>${esc(category)}</h2></div>${items.map(item=>`<div class="title-option ${Titles.selected.has(item.id)?'is-selected':''}">${titleSelectable(item)?`<label class="title-option-label"><input type="checkbox" data-title-option="${item.id}" ${Titles.selected.has(item.id)?'checked':''}><span>${esc(item.title)}</span></label>`:`<div class="title-option-label"><span class="title-request-check" aria-hidden="true">${icon('check')}</span><strong>${esc(item.title)}</strong></div>`}
 ${item.requestId?`<div class="title-result">${pill(item.state,['Created','Finished'].includes(item.state)?'good':['Failed','Needs attention','Usage limit','Images missing'].includes(item.state)?'warn':'blue')}${item.projectId?`<a href="#/activity/${item.projectId}/story">Open activity</a>`:`<a href="#/requests">View requests</a>`}</div>`:''}
 ${item.error?`<p class="title-item-error" role="alert">${esc(item.error)}</p>`:''}
 ${item.requestId&&['Needs attention','Failed','Not queued','Usage limit'].includes(item.state)?button('Retry queuing','retryTitleActivity','refresh','small',`data-id="${item.id}"`):''}
 </div>`).join('')}</section>`;}).join('')}</div></fieldset>`}`;
}

function updateTitleSelection(){
 const options=titleOptions(),count=titleCount(),all=$('#titleSelectAll');
 if(all){all.checked=options.length>0&&count===options.length;all.indeterminate=count>0&&count<options.length;}
 const text=$('#titleSelectedCount');if(text)text.textContent=count+' selected';
 const create=$('[data-action="createTitleActivities"]');if(create)create.disabled=Titles.busy||!count;
 document.querySelectorAll('[data-title-option]').forEach(c=>{c.checked=Titles.selected.has(c.dataset.titleOption);c.closest('.title-option').classList.toggle('is-selected',c.checked);});
}

async function generateTitles(){
 if(Titles.busy)return;
 if(Titles.selected.size){modal('Replace these suggestions?','<p>Your current selection will be cleared. Saved requests are kept, and this suggestion set remains in the history.</p>',button('Keep selection','closeModal')+button('New suggestions','confirmGenerateTitles','spark','primary'));return;}
 return confirmGenerateTitles();
}
async function confirmGenerateTitles(){
 if(Titles.busy)return;$('#modal').close();Titles.busy=true;render();
 try{const plan=await api('/api/title-plans',{});Titles.plan=plan;Titles.selected.clear();Titles.history=await api('/api/title-plans');if(S.view==='titles')render();}
 finally{Titles.busy=false;if(S.view==='titles'){render();updateTitleSelection();}}
}
async function createTitleActivities(ids=[...Titles.selected]){
 if(Titles.busy||!Titles.plan)return;
 const planId=Titles.plan.id;Titles.busy=true;render();
 try{
  const result=await api('/api/title-plans/'+planId+'/create',{items:ids,levels:Titles.levels,scenes:Titles.scenes});
  if(Titles.plan?.id===planId){Titles.plan=result;for(const i of result.items)if(i.requestId)Titles.selected.delete(i.id);}
  Titles.history=await api('/api/title-plans');await refresh();
  const errors=result.items.filter(i=>ids.includes(i.id)&&i.error).length;
  toast(errors?'Some titles need attention. Review the messages beside them.':'Selected activities are queued for Codex.',!!errors);
 }finally{Titles.busy=false;if(S.view==='titles'){render();updateTitleSelection();}}
}
async function pollTitles(){
 if(Titles.busy||Titles.polling||!Titles.plan||S.view!=='titles')return;
 const id=Titles.plan.id;Titles.polling=true;
 try{const next=await api('/api/title-plans/'+id);if(S.view==='titles'&&Titles.plan?.id===id&&!Titles.busy&&JSON.stringify(next)!==JSON.stringify(Titles.plan)){Titles.plan=next;renderKeepingFocus();updateTitleSelection();}}
 finally{Titles.polling=false;}
}
document.addEventListener('change',async e=>{
 const el=e.target;
 if(el.dataset.titleOption){el.checked?Titles.selected.add(el.dataset.titleOption):Titles.selected.delete(el.dataset.titleOption);updateTitleSelection();}
 if(el.id==='titleSelectAll'){Titles.selected=el.checked?new Set(titleOptions().map(i=>i.id)):new Set();updateTitleSelection();}
 if(el.id==='titleLevels')Titles.levels=el.value;
 if(el.id==='titleScenes')Titles.scenes=Number(el.value);
 if(el.id==='titleHistory')try{await openTitlePlan(el.value);}catch(error){fail(error);}
});
