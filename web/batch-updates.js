/** Tab-local batch navigation; source content is never injected into the page. */
const B={record:null,list:[],selected:new Set(),busy:false,message:'',draft:false,voice:'',speed:.95};
async function loadBatches(id=''){
  B.list=await api('/api/batch-updates');
  B.record=id?await api('/api/batch-updates/'+id):null;
  B.selected=new Set(B.record?.items.map(i=>i.id)||[]);
  B.voice=B.voice||S.state.settings.kokoroVoice;B.speed=S.state.settings.kokoroSpeed;
}
async function openBatch(id=''){
  if(B.busy)throw Error('Wait for the current batch action to finish before switching.');
  await saveReviewIfNeeded();await saveProject(true);
  if(S.dirty)throw Error('Save your changes before opening batch updates.');
  await loadBatches(id);S.view='batches';render();
}
function batchStatus(item){
  if(item.conversionError||['Failed','Usage limit','Images missing'].includes(item.runner?.state))return pill('Conversion needs attention','warn');
  if(item.errors.length)return pill('Needs attention','warn');
  if(item.export)return pill('Exported','good');
  if(item.checks?.ready)return pill('Ready to export','good');
  if(item.audioQueued)return pill('Audio queued','blue');
  if(item.pid)return pill('Converted · review next','blue');
  if(item.runner?.state==='Running')return pill('Running','blue');
  if(item.runner?.state==='Queued')return pill('Queued','blue');
  if(item.requestId)return pill('With Codex','blue');
  return pill(item.sources.story&&item.sources.exercise?'Ready to convert':'Pair folders','warn');
}
function batchPage(){
  const r=B.record,disabled=B.busy||r?.running||r?.riseRecovering?'disabled':'';
  if(!r)return `<div class="page-head"><div><div class="eyebrow">Bring older work up to date</div><h1>Batch updates</h1><p>Convert older story and exercise packages using the pilot workflow.</p></div>${button('New batch','newBatch','plus','primary')}</div><div class="callout"><strong>Your originals are kept.</strong><p>Each Activity gets a separate converted project, the current six-stage players, Kokoro narration and new-Activity checks before export. Review teaching changes before sharing with learners.</p></div><div class="topspace">${B.list.map(b=>`<a class="card" style="display:block;margin-bottom:14px" href="#/batches/${b.id}" data-action="openBatch" data-id="${b.id}"><strong>${esc(b.title)}</strong><p>${b.count} Activities · ${timeAgo(b.updated)}</p></a>`).join('')||'<div class="empty"><h3>Start with your older files</h3><p>Add the story folders and the matching exercise folders. ZIP packages are also accepted.</p></div>'}</div>`;
  const choices=S.state.localVoice?.voices||[];
  return `<div class="page-head"><div><div class="eyebrow">Batch updates</div><h1>${esc(r.title)}</h1><p>Upload → convert → check → audio → review and export</p></div><a class="button" href="#/batches" data-action="batchList">All batches</a></div>
  <section class="card"><h2>1. Add the older files</h2><p>Start with Rise exports or a main ZIP of Rise exports. You can also add original story and exercise folders. Your sources are preserved, and converted Activities use the current players.</p><div class="callout"><strong>Have Rise 360 exports?</strong><p>Add individual web/SCORM ZIPs, or one main ZIP containing separate Rise exports. Studio finds each Activity and recovers packaged stories, exercises, pictures and audio. Maximum main ZIP: 1 GB; up to 50 Activities.</p>${button('Add Rise / SCORM ZIPs','batchFiles','folder','primary',disabled+' data-role="rise" data-kind="zip"')}</div><div class="row topspace">${button('Add story folders','batchFiles','folder','',disabled+' data-role="story" data-kind="folder"')}${button('Add exercise folders','batchFiles','folder','',disabled+' data-role="exercise" data-kind="folder"')}${button('Add story ZIPs','batchFiles','file','',disabled+' data-role="story" data-kind="zip"')}${button('Add exercise ZIPs','batchFiles','file','',disabled+' data-role="exercise" data-kind="zip"')}</div><p class="help" role="status">${esc(B.message||'Use up to 50 Activities in a batch. Start a new batch to add files after conversion begins.')}</p>${(r.riseReports||[]).map(report=>`<div class="callout topspace"><strong>${esc(report.name)}</strong><p>${report.added} ${report.added===1?'Activity':'Activities'} recovered${report.duplicates?' · '+report.duplicates+' duplicate export'+(report.duplicates===1?'':'s')+' skipped':''}.</p>${report.failures.length?`<details><summary>${report.failures.length} package${report.failures.length===1?' needs':'s need'} attention</summary>${report.failures.map(f=>`<p>${esc(f.source)}: ${esc(f.error)}</p>`).join('')}</details>`:''}</div>`).join('')}</section>
  <section class="card topspace"><div class="row between"><h2>2. Update the selected Activities</h2><label><input type="checkbox" id="batchAll" ${r.items.length&&r.items.every(i=>B.selected.has(i.id))?'checked':''}> Select all</label></div><div class="row">${button('Prepare Codex conversions','batchPrepare','spark','primary',disabled)}${button('Send to Codex runner','batchRunner','play','',disabled)}${button('Copy batch prompt','batchPrompt','copy','',disabled)}${button('Run checks','batchCheck','check','',disabled)}${button('Pair unmatched folders','batchPairDialog','layers','',disabled)}</div><p class="help">The runner processes requests one after another. Start your Codex runner if requests remain queued. You can also copy the batch prompt into Codex. Converted projects appear automatically; conversion errors stay with their own Activity.</p>
  ${r.operation?`<p class="callout" role="status">${esc(r.operation==='check'?'Checking each Activity…':'Checking and exporting each Activity…')}</p>`:''}${r.interrupted?'<p class="callout warn">The last operation was interrupted. Checked projects and sources were kept. Select the unfinished Activities and retry.</p>':''}
  <div class="batch-items">${r.items.map(i=>`<article class="batch-item"><div class="row between"><label class="row"><input type="checkbox" data-batch-item="${i.id}" ${B.selected.has(i.id)?'checked':''}><strong>${esc(i.title)}</strong></label>${batchStatus(i)}</div><p class="help">Story: ${i.sources.story?'added':'missing'} · Exercise: ${i.sources.exercise?'added':'missing'}</p>${i.riseSource?`<p class="help">Rise ${esc(i.riseType)} · ${esc(i.riseSource)}</p><p class="help">Story images: ${i.recoveryStats.story.images} · Story audio: ${i.recoveryStats.story.audio} · Exercise audio: ${i.recoveryStats.exercise.audio}</p>`:''}${i.recoveryWarnings?.length?`<details><summary>Recovery notes</summary>${i.recoveryWarnings.map(w=>`<p class="help">${esc(w)}</p>`).join('')}</details>`:''}${i.errors.length?`<div class="callout warn">${i.errors.map(e=>`<p>${esc(e)}</p>`).join('')}</div>`:''}${i.conversionError||i.runner?.reason?`<p class="callout warn">${esc(i.conversionError||i.runner.reason)}</p>`:''}${i.notes?`<details><summary>Conversion notes for review</summary><p style="white-space:pre-wrap">${esc(i.notes)}</p></details>`:''}${i.checks?`<details><summary>${i.checks.newSpecsPassed?'New-Activity content checks passed':'Content needs changes'} · ${timeAgo(i.checks.checkedAt)}</summary><p>Export rechecks the latest saved version.</p>${i.checks.issues.map(e=>`<p class="help">${esc(e)}</p>`).join('')}</details>`:''}<div class="row">${i.pid?`<a class="button small" href="#/activity/${i.pid}/finish">Open and review</a>`:''}${i.requestId?`<button class="small" data-action="batchItemPrompt" data-id="${i.requestId}">Copy conversion prompt</button>`:''}${i.export?`<a class="button small" href="${esc(i.export.url)}" download>Download Activity ZIP</a>`:''}</div></article>`).join('')||'<div class="empty"><p>Add story and exercise files to find your older Activities.</p></div>'}</div></section>
  <section class="card topspace"><h2>3. Narration and export</h2><p>Use Kokoro for the converted story and updated exercise instructions. Existing source audio remains in the preserved original package.</p><div class="grid3"><label class="field">Batch voice<select id="batchVoice">${choices.map(v=>`<option value="${esc(v.id)}" ${B.voice===v.id?'selected':''}>${esc(v.id)}</option>`).join('')}</select></label><label class="field">Speed<input id="batchSpeed" type="number" min=".7" max="1.3" step=".05" value="${B.speed}"></label></div><div class="row">${button('Queue Kokoro audio','batchAudio','audio','',disabled+(!choices.length?' disabled':''))}<a class="button" href="#/queue">Open audio queue</a></div><p class="help">Queue entries keep this voice even if you change global preferences. Resume the audio queue when you are ready.</p><label class="checkline"><input type="checkbox" id="batchDraft" ${B.draft?'checked':''}> Draft export for educator review</label><p class="help">Every export requires current new-Activity content checks, scene images and WAVs, including drafts. Final exports also require educator approval. Invalid Activities are listed and skipped; valid ones can still export.</p>${button('Export selected Activities','batchExport','download','primary',disabled)}${r.download?`<div class="callout topspace"><strong>${r.exportedCount} Activities exported.</strong> Check any row marked Needs attention.<p><a class="button" href="${esc(r.download)}" download>Download updated batch</a></p></div>`:''}</section>`;
}
async function newBatch(){
  const next=await api('/api/batch-updates',{title:'Older activities · '+new Date().toLocaleDateString()});
  await openBatch(next.id);
}
function chooseBatchFiles(el){
  if(B.record.items.some(i=>i.requestId))throw Error('Create a new batch to add more files after conversion starts.');
  const input=document.createElement('input');input.type='file';input.multiple=true;
  if(el.dataset.kind==='folder')input.webkitdirectory=true;else input.accept='.zip';
  input.addEventListener('change',()=>uploadBatchFiles([...input.files],el.dataset.role).catch(fail),{once:true});input.click();
}
async function uploadBatchFiles(files,role){
  if(!files.length)return;
  B.busy=true;let errors=[];const id=B.record.id;
  try{
    for(let n=0;n<files.length;n++){
      B.message=`Adding ${n+1} of ${files.length}: ${files[n].name}`;renderKeepingFocus();
      if(!/\.(html?|js|css|json|txt|png|jpe?g|webp|wav|mp3|pdf|docx|zip)$/i.test(files[n].name))continue;
      try{if(role==='rise'){B.message='Recovering each Activity in '+files[n].name+'…';renderKeepingFocus();}await api('/api/batch-updates/'+id+(role==='rise'?'/rise':'/upload'),files[n],true,{'X-Source-Role':role,'X-File-Name':encodeURIComponent(files[n].webkitRelativePath||files[n].name)});}catch(e){errors.push(files[n].name+': '+e.message);}
    }
    B.record=await api('/api/batch-updates/'+id+'/discover',{});B.selected=new Set(B.record.items.map(i=>i.id));
    B.message=errors.length?errors.join(' · '):(role==='rise'?'Rise recovery finished. Review each Activity and any recovery notes below.':'Files added. Review the matched Activities below.');
  }finally{B.busy=false;renderKeepingFocus();}
}
async function batchAction(action,extra={}){
  if(!B.selected.size)throw Error('Select at least one Activity.');
  B.busy=true;renderKeepingFocus();
  try{B.record=await api('/api/batch-updates/'+B.record.id+'/'+action,{items:[...B.selected],...extra});}
  finally{B.busy=false;renderKeepingFocus();}
}
async function copyBatchPrompt(){const result=await api('/api/batch-updates/'+B.record.id+'/prompt');await navigator.clipboard.writeText(result.prompt);toast('Batch conversion prompt copied.');}
async function copyBatchItem(el){const info=await api('/api/requests/'+el.dataset.id);await navigator.clipboard.writeText(info.prompt);toast('Conversion prompt copied.');}
function selectedBatchAudio(){return batchAction('queue-audio',{voice:B.voice,speed:Number(B.speed)});}
let batchPolling=false;
setInterval(async()=>{
  if(S.view!=='batches'||!B.record||B.busy||batchPolling||document.hidden)return;
  batchPolling=true;
  try{const r=await api('/api/batch-updates/'+B.record.id);if(S.view==='batches'&&B.record?.id===r.id&&JSON.stringify(r)!==JSON.stringify(B.record)){B.record=r;renderKeepingFocus();}}catch(e){B.message=e.message;}finally{batchPolling=false;}
},5000);
document.addEventListener('change',e=>{
  if(e.target.dataset.batchItem){if(e.target.checked)B.selected.add(e.target.dataset.batchItem);else B.selected.delete(e.target.dataset.batchItem);}
  if(e.target.id==='batchAll'){B.selected=new Set(e.target.checked?B.record.items.map(i=>i.id):[]);renderKeepingFocus();}
  if(e.target.id==='batchVoice')B.voice=e.target.value;
  if(e.target.id==='batchSpeed')B.speed=Number(e.target.value);
  if(e.target.id==='batchDraft')B.draft=e.target.checked;
});

function batchPairDialog(){
 const items=B.record.items;
 modal('Pair story and exercise folders',`<p>Use this when the older story and exercise have different folder names.</p><label class="field">Story<select id="pairStory">${items.filter(i=>i.sources.story&&!i.sources.exercise).map(i=>`<option value="${i.id}">${esc(i.title)}</option>`).join('')}</select></label><label class="field">Matching exercise<select id="pairExercise">${items.filter(i=>i.sources.exercise&&!i.sources.story).map(i=>`<option value="${i.id}">${esc(i.title)}</option>`).join('')}</select></label>`,button('Cancel','closeModal')+button('Pair these folders','batchPairSave','check','primary'));
}
async function batchPairSave(){B.record=await api('/api/batch-updates/'+B.record.id+'/pair',{story:$('#pairStory').value,exercise:$('#pairExercise').value});B.selected=new Set(B.record.items.map(i=>i.id));$('#modal').close();render();}
