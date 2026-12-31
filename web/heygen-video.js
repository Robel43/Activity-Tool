/* The host runner owns HeyGen OAuth; the browser only queues and reviews jobs. */
const originalVideoPage=videoPage;
let heygenLoading=false,heygenLoadedAt=0,heygenProject='',heygenTemplates=[],heygenJobs=[],heygenError='',heygenSelection='';
videoPage=function(){
 const pid=S.snap.id;
 if(heygenProject!==pid){heygenJobs=[];heygenProject=pid;heygenLoadedAt=0;heygenError='';}
 if(!heygenLoadedAt&&!heygenLoading)queueMicrotask(()=>pollHeygenVideo(true));
 const available=heygenTemplates.some(t=>t.templateId===heygenSelection);
 if(!available)heygenSelection=heygenTemplates[0]?.templateId||'';
 const script=S.snap.project.VideoScripts?.[S.videoLevel],current=S.snap.videos?.[S.videoLevel]?.current;
 const panel=`<section class="card heygen-panel" aria-labelledby="heygenTitle"><div class="row between"><div><h2 id="heygenTitle">Create video with HeyGen</h2><p class="help">Uses your selected level’s saved narration and approved story images. Keeps the template’s presenter, voice and design.</p></div>${pill('HeyGen plan credits','blue')}</div>${heygenError?`<p class="error-banner" role="alert">${esc(heygenError)}</p>`:''}${!heygenLoadedAt?'<p role="status">Loading video templates…</p>':!heygenTemplates.length?'<p class="callout warn">No HeyGen templates are configured. Install your private template presets, then refresh this page.</p>':`<div class="row"><label class="field">Video design<select id="heygenTemplate">${heygenTemplates.map(t=>`<option value="${esc(t.templateId)}" ${t.templateId===heygenSelection?'selected':''}>${esc(t.name)} presenter</option>`).join('')}</select></label>${button('Generate video','confirmHeygenVideo','play','primary',!script||!current?'disabled':'')}</div>${!script||!current?'<p class="help">Prepare and confirm the video script below before generating.</p>':''}<p class="help">1080p · ${S.videoLevel==='Level1'?'Level 1':'Lower Level'} · generation uses your HeyGen credits</p>`}<div class="heygen-jobs">${heygenJobs.filter(j=>j.level===S.videoLevel).map(j=>`<article class="heygen-job"><div class="row between"><strong>${esc(j.templateName)} · ${timeAgo(j.created)}</strong>${pill(j.status==='Ready'&&!j.current?'Outdated':j.status,j.status==='Ready'&&j.current?'good':j.status==='Needs attention'?'warn':'blue')}</div><p class="help">${esc(j.message||({Queued:'Waiting for the Codex runner.',Running:'The runner is preparing or checking your HeyGen video.'}[j.status]||''))}${!j.current?' The story, script or images changed; this video is kept for reference and excluded from new exports.':''}</p>${j.status==='Ready'?`<video class="heygen-preview" controls preload="none" src="${esc(j.url)}" aria-label="${esc(j.templateName)} video preview"></video><p><a class="button" href="${esc(j.url)}" download="Presenter video.mp4">Download MP4</a></p>`:j.status==='Needs attention'&&j.canResume?button('Resume checks · reuse saved render','resumeHeygenVideo','refresh','',`data-id="${j.id}"`):''}</article>`).join('')}</div></section>`;
 return panel+originalVideoPage();
};
async function pollHeygenVideo(force=false){
 if([...document.querySelectorAll('.heygen-preview')].some(video=>!video.paused&&!video.ended)||$('#modal').open)return;
 if(heygenLoading||S.view!=='project'||S.tab!=='video'||(!force&&Date.now()-heygenLoadedAt<5000))return;
 const pid=S.snap.id;heygenLoading=true;
 try{const [templates,result]=await Promise.all([api('/api/heygen/templates'),api('/api/projects/'+pid+'/heygen')]);if(S.snap?.id!==pid)return;const stable=rows=>rows.map(({runner,...row})=>row);const changed=JSON.stringify([heygenTemplates,stable(heygenJobs),heygenError])!==JSON.stringify([templates.templates,stable(result.jobs),'']);heygenTemplates=templates.templates;heygenJobs=result.jobs;heygenError='';heygenLoadedAt=Date.now();if(changed||force)renderKeepingFocus();}
 catch(error){heygenError=error.message;heygenLoadedAt=Date.now();if(S.snap?.id===pid&&S.tab==='video')renderKeepingFocus();}
 finally{heygenLoading=false;}
}
function confirmHeygenVideo(){
 const template=heygenTemplates.find(t=>t.templateId===heygenSelection),script=S.snap.project.VideoScripts?.[S.videoLevel];
 if(!template||!script)throw Error('Choose a template and prepare the video script.');
 modal('Generate this video?',`<p><strong>${esc(S.snap.project.Title)}</strong> · ${S.videoLevel==='Level1'?'Level 1':'Lower Level'}</p><p>${esc(template.name)} presenter · 1080p</p><p>This sends the saved narration and approved scene images to HeyGen and uses your plan’s video credits.</p><p>The script below will be used exactly as saved. The current Activity and existing videos are kept.</p>`,button('Cancel','closeModal')+button('Generate with HeyGen','generateHeygenVideo','play','primary'));
}
async function generateHeygenVideo(){
 const pid=S.snap.id,level=S.videoLevel,templateId=heygenSelection;
 await saveProject(true);await api('/api/projects/'+pid+'/heygen',{level,templateId});$('#modal').close();heygenLoadedAt=0;await pollHeygenVideo(true);toast('Video job queued. Keep the Codex runner connected; the result appears here.');
}
async function resumeHeygenVideo(element){await api('/api/projects/'+S.snap.id+'/heygen/'+element.dataset.id+'/resume',{});heygenLoadedAt=0;await pollHeygenVideo(true);toast('Queued checks for the same saved video job.');}
document.addEventListener('change',event=>{if(event.target.id==='heygenTemplate')heygenSelection=event.target.value;});
