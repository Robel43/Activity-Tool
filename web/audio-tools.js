/** Describe the declared Activity voice profile. */
function voiceName(p) {
  return p?p.engine==='unknown'?'Unknown legacy voice':p.engine+' · '+p.voice+(p.engine==='kokoro'?' · '+p.speed+'×':''):'No recordings yet';
  
 }

/** Render engine and installed local-voice preferences. */
function audioSettingsPanel(v) {
  const local=S.state.localVoice||{voices:[],message:'Local voice not installed'},voices=local.voices;
  return `<section class="card" style="margin-bottom:22px"><h2>Narration engine</h2><div class="grid3"><label class="field">Engine<select data-setting="engine"><option value="gemini" ${v.engine==='gemini'?'selected':''}>Gemini — Google audio keys</option><option value="kokoro" ${v.engine==='kokoro'?'selected':''}>Kokoro — local voice</option></select></label><label class="field">Local voice<select data-setting="kokoroVoice">${voices.length?voices.map(x=>`<option value="${esc(x.id)}" ${x.id===v.kokoroVoice?'selected':''}>${esc(x.id.slice(3,4).toUpperCase()+x.id.slice(4))} (American Female) · ${esc(x.grade)}</option>`).join(''):`<option value="${esc(v.kokoroVoice)}">${esc(v.kokoroVoice)} — not installed</option>`}</select></label><label class="field">Local speed<input type="number" min="0.7" max="1.3" step="0.05" data-setting="kokoroSpeed" value="${v.kokoroSpeed}"></label></div><p class="help">${esc(local.message)}. Local voices use speed, not the Gemini speaking-style prompt. Save preferences before generating.</p></section>`;
  
 }

/** Show the active voice and explicit replacement choices. */
function audioProfilePanel() {
  const s=S.snap.audioProfile;
  if(!s)return '';
  return `<section class="card" style="margin-bottom:22px"><div class="row between"><div><h3>Activity voice</h3><p class="help">${esc(voiceName(s.active))}</p></div>${s.differs||s.unknown?pill('Voice change needs confirmation','warn'):pill('One consistent voice','good')}</div>${s.differs||s.unknown?`<div class="callout warn"><p>${s.unknown?'The original voice was not saved with these older recordings. Confirm it below if they were made with '+esc(voiceName(s.desired))+'. Changed clips can then be updated individually.':'The saved Activity voice differs from your preferences. A change of voice requires a complete replacement.'}</p>${s.unknown&&s.desired.engine==='gemini'?button('Confirm original Gemini voice','confirmLegacyVoice','check','primary'):''}${s.unknown?button('Keep existing audio read-only','keepLegacyAudio','audio'):''}${button('Regenerate all audio with this voice','confirmVoiceSwitch','audio','primary')}</div>`:''}${s.pending?`<p class="help topspace">Replacement in progress: ${esc(voiceName(s.pending))}. Use Generate / queue all to resume. The previous set is still active.</p>`:''}</section>`;
  
 }

/** Explain full-set replacement before requesting confirmation. */
async function confirmVoiceSwitch() {
  modal('Replace this Activity’s voice?',`<p>Studio will generate every clip using ${esc(voiceName(S.snap.audioProfile.desired))}. The current set stays active until the replacement is complete. Old recordings are retained in audio/.history after activation.</p><p>Do not change the Activity or voice preferences while it runs. Paused replacements can resume.</p>`,button('Keep current audio','closeModal')+button('Generate complete replacement','startVoiceSwitch','audio','primary'));
  
 }

/** Start a confirmed complete voice replacement. */
async function startVoiceSwitch() {
  await saveProject(true);
  const result=await api('/api/projects/'+S.snap.id+'/audio/start',{replaceProfile:true});
  $('#modal').close();
  S.job=result.job;
  S.snap=await api('/api/projects/'+S.snap.id);
  render();
  
 }


/** Show an opted-in request and its host runner state. */
function runnerPanel(r) {
  const status=r.runner||{state:'Not queued'};
  return `<div class="callout topspace"><div class="row between"><strong>Codex runner · ${esc(status.state)}</strong>${!r.ready&&!['Running','Queued'].includes(status.state)?button('Send to runner','sendRunner','spark','small',`data-id="${r.id}"`):''}</div><p class="help">${esc(status.reason||(status.state==='Queued'?'Waiting for the Codex runner.':status.state==='Running'?'Processing this request.':'Send this request to the runner or use its copied prompt.'))}${status.heartbeatAge!=null?' · Heartbeat '+status.heartbeatAge+'s ago':''}</p></div>`;
  
 }

/** Explicitly queue one prepared request for the host runner. */
async function sendRunner(e) {
  await api('/api/requests/'+e.dataset.id+'/runner',{});
  await refresh();
  render();
  toast('Request queued.');
  
 }

/** Render advisory transcription controls and flag counts. */
function audioQAPanel() {
  const rows=Object.values(S.snap.audioQA||{}),flags=rows.filter(x=>x.status==='Listen to this clip').length;
  return `<section class="card topspace" style="margin-bottom:20px"><div class="row between"><div><h3>Audio listening checks</h3><p class="help">Transcription is advisory. A difference means listen and confirm;
   it never blocks export.</p></div>${pill(flags+' to listen to',flags?'warn':'')}</div><div id="qaJob" class="help">${esc(S.qaJob?.state||'Not running')}</div><div class="row topspace">${button('Check audio','startAudioQA','check')}${button('Pause check','pauseAudioQA','pause')}${button('Queue flagged clips for re-recording','queueFlaggedAudio','audio','',!flags?'disabled':'')}</div></section>`;
  
 }

/** Show a current advisory result and expected/heard comparison. */
function audioQACell(name) {
  const row=S.snap.audioQA?.[name]||{status:'Not checked'};
  return `${pill(row.status,row.status==='Matches'?'good':row.status==='Listen to this clip'?'warn':'')}${row.heard!=null?`<details class="help"><summary>Compare text</summary><p><strong>Expected:</strong> ${esc(row.expected)}</p><p><strong>Heard:</strong> ${esc(row.heard)}</p><p>${esc((row.reasons||[]).join(' '))}</p></details>`:''}`;
  
 }

/** Start or resume an advisory check after saving edits. */
async function startAudioQA() {
  await saveProject(true);
  S.qaJob=await api('/api/projects/'+S.snap.id+'/qa/start',{});
  render();
  
 }

/** Pause checking without discarding completed results. */
async function pauseAudioQA() {
  S.qaJob=await api('/api/projects/'+S.snap.id+'/qa/pause',{});
  render();
  
 }

/** Force re-recording only current flagged leaf clips. */
async function queueFlaggedAudio() {
  S.queue=await api('/api/projects/'+S.snap.id+'/qa/queue',{});
  render();
  toast('Flagged leaf clips queued for re-recording.');
  
 }

/** Refresh current check progress without changing Activity navigation. */
async function pollAudioQA(pid) {
  const next=await api('/api/projects/'+pid+'/qa');
  if(S.view!=='project'||S.snap?.id!==pid||S.tab!=='audio')return;
  const changed=JSON.stringify(next.results)!==JSON.stringify(S.snap.audioQA);
  S.qaJob=next.job;
  S.snap.audioQA=next.results;
  const box=document.getElementById('qaJob');
  if(box)box.textContent=(next.job.state||'Not running')+' · '+(next.job.completed||0)+' / '+(next.job.total||0)+(next.job.message?' · '+next.job.message:'');
  if(changed)renderKeepingFocus();
  
 }

/** Render local ASR model and long-clip comparison preferences. */
function audioQAPreferences(v) {
  return `<section class="card" style="margin-bottom:22px"><h2>Advisory audio checks</h2><div class="grid2"><label class="field">Downloaded Whisper model<input data-setting="whisperModel" value="${esc(v.whisperModel)}"></label><label class="field">Long-clip WER threshold<input type="number" min="0" max="1" step="0.05" data-setting="qaThreshold" value="${v.qaThreshold}"></label></div><p class="help">CPU/int8, using downloaded local weights. Short clips use wording comparison rather than a percentage. Names, numbers and negation are checked at every length. Flags ask you to listen;
   they do not declare a recording wrong.</p></section>`;
  
 }


/** Retain unknown-provenance files explicitly for listening review. */
async function keepLegacyAudio() {
  S.snap=await api('/api/projects/'+S.snap.id+'/audio/keep-existing',{});
  render();
  toast('Existing files retained read-only. Listen to confirm their wording.');
  
 }


/** Label the active narration engine without implying a voice switch. */
function audioEngineBadges() {
  const p=S.snap.audioProfile?.active||S.snap.audioProfile?.desired;
  return p?.engine==='kokoro'?pill('Kokoro')+pill(p.voice)+pill(p.speed+'×')+'<span class="help">Local narration</span>':p?.engine==='unknown'?pill('Unknown legacy voice','warn'):pill(p?.voice||S.state.settings.voice)+pill(p?.modelVersion||S.state.settings.model)+'<span class="help">'+S.state.settings.delay+'s between requests</span>';
  
 }

/** Render opt-in automation switches without granting approvals. */
function pipelineSettingsPanel(v) {
  return `<section class="card" style="margin-bottom:22px"><h2>Optional automatic steps</h2><p class="help">Each step remembers its relevant content version. Approval remains your decision. Requests are never automatically sent to the Codex runner.</p>${[['autoPrepareImages','Prepare image requests after content import'],['autoQueueAudio','Queue audio when all current images are approved'],['autoDraftExport','Create a Draft export when checks pass']].map(([key,label])=>`<label class="checkline"><input type="checkbox" data-setting="${key}" ${v[key]?'checked':''}>${label}</label>`).join('')}</section>`;
  
 }

/** Show automatic-step state and required educator actions. */
function pipelinePanel() {
  const data=S.snap.pipeline;
  if(!data)return '';
  return `<section class="card" style="margin-bottom:22px"><div class="row between"><h2>Automatic steps</h2><a href="#/settings">Manage settings</a></div><div class="grid3">${data.steps.map(s=>`<div class="callout"><h3>${({images:'Image requests',audio:'Audio queue',export:'Draft export'})[s.step]}</h3>${pill(s.state,s.state==='Needs attention'?'warn':'')}<p class="help topspace">${esc(s.detail||(s.enabled?'Waiting for the next eligible content version.':'Off by default. Enable this step in Settings.'))}</p>${s.result?.url?`<a href="${esc(s.result.url)}">Download automatic Draft</a>`:s.step==='images'&&s.result?'<a href="#/requests">Open prepared requests</a>':''}</div>`).join('')}</div><p class="help topspace">Automation does not approve images, mark content reviewed or create Ready exports.</p></section>`;
  
 }


/** Declare an older recording set's original voice without regenerating it. */
async function confirmLegacyVoice() {
  modal('Confirm the original Gemini voice',`<p>Were these existing recordings made with ${esc(voiceName(S.snap.audioProfile.desired))} using the model and speaking style currently saved in Settings?</p><p>This preserves the recordings and lets you update individual clips. It does not convert Kokoro recordings or change the voice of any WAV.</p>`,button('Cancel','closeModal')+button('Yes, this is the original voice','saveLegacyVoice','check','primary'));
}

/** Save only the confirmed voice metadata; keep clip fingerprints intact. */
async function saveLegacyVoice() {
  S.snap=await api('/api/projects/'+S.snap.id+'/audio/confirm-legacy-voice',{profileId:S.snap.audioProfile.desiredId});
  $('#modal').close();
  render();
  toast('Original voice confirmed. Select the clips you want to update.');
}
