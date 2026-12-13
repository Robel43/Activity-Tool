/* Each browser tab owns its URL, navigation and working draft. */
let restoringWorkspace=false,pendingWorkspaceRoute=null;
const cloneWorkspace=value=>structuredClone(value);
function workspaceRoute(){
 if(S.view==='titles')return '#/titles'+(Titles.plan?'/'+Titles.plan.id:'');
 if(S.view==='batches')return '#/batches'+(B.record?'/'+B.record.id:'');
 if(S.view==='review'&&S.snap)return reviewUrl(S.snap.id,S.reviewDraft?.id||'');
 if(S.view==='project'&&S.snap)return '#/activity/'+S.snap.id+'/'+S.tab+'?scene='+S.scene+'&stage='+S.stage+'&questions='+S.questionLevel+'&video='+S.videoLevel;
 return '#/'+({home:'activities'}[S.view]||S.view);
}
function rememberWorkspace(replace=false){if(restoringWorkspace||!S.state)return;const route=workspaceRoute();if(location.hash!==route)history[replace||!location.hash?'replaceState':'pushState'](null,'',route);document.title=S.view==='project'&&S.snap?S.snap.project.Title+' · Activity Studio':'Activity Studio';}
function selectProjectTab(tab){
 if(tab==='finish'&&S.tab!==tab){
  S.snap={...S.snap,checksPending:true};
  setTimeout(pollWorkspace,0);
 }
 S.tab=tab;
}
async function restoreWorkspace(){
 const requestedRoute=location.hash;
 if(restoringWorkspace){pendingWorkspaceRoute=requestedRoute;return;}restoringWorkspace=true;
 try{const [route,query='']=requestedRoute.slice(1).split('?'),parts=route.split('/').filter(Boolean),params=new URLSearchParams(query);
  if(parts[0]==='titles'){await openTitlePlan(parts[1]||'');
  }else if(parts[0]==='batches'){await openBatch(parts[1]||'');
  }else if(parts[0]==='review'&&/^[a-f0-9]{32}$/.test(parts[1]||'')){
   if(S.view!=='review'||S.snap?.id!==parts[1]||(S.reviewDraft?.id||'')!==(parts[2]||''))await openReview(parts[1],parts[2]||'');else render();
  }else if(parts[0]==='activity'&&/^[a-f0-9]{32}$/.test(parts[1]||'')){
   if(S.snap?.id!==parts[1]||S.view!=='project')await openProject(parts[1]);
   const tabs=S.snap.project.Kind==='audio'?['audio','finish']:['brief','story','questions','exercise','images','video','audio','finish'];
   selectProjectTab(tabs.includes(parts[2])?parts[2]:tabs[0]);S.scene=Math.min(Math.max(0,Number(params.get('scene'))||0),Math.max(0,(S.snap.project.Scenes?.length||1)-1));S.stage=Math.min(5,Math.max(0,Number(params.get('stage'))||0));S.questionLevel=params.get('questions')==='rise'?'rise':'lower';S.videoLevel=params.get('video')==='Level1'?'Level1':'LowerLevel';render();
  }else{const view=({activities:'home',queue:'queue',requests:'requests',transfer:'transfer',reviews:'reviews',settings:'settings',audit:'audit'})[parts[0]]||'home';if(S.view!==view)await navigate(view);else render();}
 }catch(error){fail(error);}finally{
  restoringWorkspace=false;
  const pending=pendingWorkspaceRoute;pendingWorkspaceRoute=null;
  if(pending!==null&&pending!==requestedRoute){history.replaceState(null,'',pending);await restoreWorkspace();}
  else rememberWorkspace(true);
 }
}
window.addEventListener('hashchange',()=>{if(typeof S!=='undefined'&&S.state)restoreWorkspace();});

function mergeWorkspace(base,local,remote){
 const conflicts=[],equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 function merge(b,l,r,path){
  if(equal(l,b))return cloneWorkspace(r);if(equal(r,b)||equal(l,r))return cloneWorkspace(l);
  if(Array.isArray(b)&&Array.isArray(l)&&Array.isArray(r)&&b.length===l.length&&l.length===r.length)return l.map((v,i)=>merge(b[i],v,r[i],path+'.'+i));
  if([b,l,r].every(v=>v&&typeof v==='object'&&!Array.isArray(v))){const result={};for(const key of new Set([...Object.keys(b),...Object.keys(l),...Object.keys(r)])){const value=merge(b[key],l[key],r[key],path?path+'.'+key:key);if(value!==undefined)result[key]=value;}return result;}
  conflicts.push(path);return cloneWorkspace(l);
 }
 return {project:merge(base,local,remote,''),conflicts};
}
function renderKeepingFocus(){
 const active=document.activeElement,bind=active?.dataset.bind,refs=active?.dataset.videoRefs,start=active?.selectionStart,end=active?.selectionEnd,scroll=window.scrollY;
 const details=[...document.querySelectorAll('details')].map(d=>d.open);render();document.querySelectorAll('details').forEach((d,i)=>{if(i<details.length)d.open=details[i];});
 const target=(active?.id?document.getElementById(active.id):null)||[...document.querySelectorAll('[data-bind],[data-video-refs]')].find(el=>bind?el.dataset.bind===bind:refs?el.dataset.videoRefs===refs:false);
 if(target){target.focus({preventScroll:true});if(typeof start==='number')try{target.setSelectionRange(start,end);}catch{}}
 window.scrollTo(0,scroll);
}
function projectSyncMarkup(){
 if(S.remote)return `<div class="callout warn" role="status"><strong>A saved update overlaps with your unsaved edits.</strong><p>Your draft is kept in this tab. Review ${S.remoteConflicts.length} conflicting field${S.remoteConflicts.length===1?'':'s'} before saving.</p>${button('Review changes','reviewRemote','refresh','small')}</div>`;
 return S.syncMessage?`<div class="callout warn" role="status">${esc(S.syncMessage)}</div>`:'';
}
function renderProjectSync(){const node=document.getElementById('projectSync');if(node){const html=projectSyncMarkup();if(node.innerHTML!==html)node.innerHTML=html;}}
function workspaceFieldLabel(path){const p=path.split('.'),labels={LowerText:'Lower Level text',Text:'text',CorrectFeedback:'correct feedback',RetryFeedback:'retry hint',Goal:'learning goal',Notes:'guidance',Speech:'presenter speech',Instruction:'instruction',Title:'title'};if(['Scenes','Stages','Questions'].includes(p[0]))return ({Scenes:'Story scene',Stages:'Exercise stage',Questions:'Question'})[p[0]]+' '+(+p[1]+1)+' · '+(labels[p.at(-1)]||p.slice(2).join(' '));return p.map(x=>labels[x]||x).join(' · ');}
function acceptWorkspaceUpdate(fresh){
 if(S.snap?.id!==fresh.id)return;
 if(!S.dirty){S.snap=fresh;S.base=cloneWorkspace(fresh.project);S.remote=null;S.job=fresh.job;renderKeepingFocus();return;}
 const changedContent=JSON.stringify(S.base)!==JSON.stringify(fresh.project),result=mergeWorkspace(S.base||S.snap.project,S.snap.project,fresh.project);
 if(result.conflicts.length){S.remote=fresh;S.remoteConflicts=result.conflicts;renderProjectSync();return;}
 S.snap={...fresh,project:result.project};S.base=cloneWorkspace(fresh.project);S.remote=null;S.job=fresh.job;renderKeepingFocus();if(changedContent)toast('Saved changes were added. Your unsaved edits are still here.');
}
function reviewWorkspaceUpdate(){
 if(!S.remote)return;const preview=value=>{const text=typeof value==='string'?value:JSON.stringify(value);return esc(text===undefined?'Removed':text.slice(0,800)+(text.length>800?'…':''));};modal('Review the saved update',`<p>Your draft and the saved update changed these fields:</p>${S.remoteConflicts.slice(0,30).map(path=>`<section class="conflict-field"><h3>${esc(workspaceFieldLabel(path))}</h3><strong>Your draft</strong><p>${preview(get(S.snap.project,path))}</p><strong>Saved update</strong><p>${preview(get(S.remote.project,path))}</p></section>`).join('')}<p>Keep your edits for these fields and include other saved changes, or replace this tab’s draft with the saved version.</p>`,button('Keep editing','closeModal')+button('Keep my edits in conflicting fields','keepLocal','edit')+button('Use saved version · replace my edits','useRemote','refresh','primary'));
}
function resolveWorkspaceUpdate(keepLocal){
 if(!S.remote)return;const fresh=S.remote,result=keepLocal?mergeWorkspace(S.base||S.snap.project,S.snap.project,fresh.project).project:fresh.project;
 S.snap={...fresh,project:result};S.base=cloneWorkspace(fresh.project);S.dirty=keepLocal;S.editVersion++;S.remote=null;S.remoteConflicts=[];$('#modal').close();render();
}
let workspacePolling=false;
async function pollWorkspace(){
 if(workspacePolling||document.hidden||typeof S==='undefined'||!S.state)return;workspacePolling=true;
 try{
  const queue=await api('/api/audio-queue');S.queue=queue;renderQueueProgress();
  const blocked=queue.paused&&queue.entries.find(e=>e.state==='Needs attention');if(blocked&&S.queueAlert!==blocked.id+blocked.updated){S.queueAlert=blocked.id+blocked.updated;toast('Audio queue paused: '+blocked.message,true);}
  if(S.view==='project'&&S.snap&&!S.actionBusy&&!S.savePromise&&!restoringWorkspace&&!$('#modal').open){
   const opened=S.snap,pid=opened.id,navigation=S.navigation;
   const stillOpen=()=>S.view==='project'&&S.snap===opened&&S.navigation===navigation&&!S.actionBusy&&!S.savePromise&&!$('#modal').open;
   let needsChecks=opened.checksPending;
   if(!needsChecks){
    const status=await api('/api/projects/'+pid+'/status');
    if(!stillOpen())return;
    S.syncMessage=status.errors?.join(' ')||'';renderProjectSync();
    needsChecks=status.syncToken!==opened.syncToken||JSON.stringify(status.settings)!==JSON.stringify(S.state.settings)||JSON.stringify(status.desiredAudioProfile)!==JSON.stringify(opened.audioProfile?.desired);
    if(status.settings)S.state.settings=status.settings;
   }
   if(needsChecks){
    const fresh=await api('/api/projects/'+pid);
    if(!stillOpen())return;
    acceptWorkspaceUpdate(fresh);
   }
   if(S.view==='project'&&S.snap?.id===pid&&S.navigation===navigation&&!S.actionBusy&&!S.savePromise&&!$('#modal').open){
    if(S.queue.active?.pid===pid)S.job=S.queue.active.job;
    else if(S.job?.running){const r=await api('/api/projects/'+pid+'/job');if(S.snap?.id===pid&&S.navigation===navigation){S.job=r.job;S.state.keys=r.keys;}}
    if(S.snap?.id===pid&&S.tab==='audio'&&!S.snap.checksPending){renderJob();await pollAudioQA(pid);}
   }
  }
  if(S.view==='review')await pollReview();
  if(S.view==='titles')await pollTitles();
  if(['home','requests','reviews'].includes(S.view)&&!S.actionBusy&&!$('#modal').open){const view=S.view,previous=JSON.stringify([S.state.projects,S.state.requests]);await refresh();if(S.view===view&&previous!==JSON.stringify([S.state.projects,S.state.requests]))render();}
 }catch(error){if(S.view==='project'){S.syncMessage='Studio could not refresh the latest saved update. Your draft is kept; it will retry automatically.';renderProjectSync();}}
 finally{workspacePolling=false;}
}
setInterval(pollWorkspace,1800);
window.addEventListener('focus',()=>pollWorkspace());document.addEventListener('visibilitychange',()=>{if(!document.hidden)pollWorkspace();});
