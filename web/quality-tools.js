/* Author-only checks of same-origin learner previews. Never ships to learners. */
function learningChecksPanel() {
  const pid = S.snap.id;
  setTimeout(() => refreshLearningChecks(pid).catch(fail), 0);
  return `<section class="card topspace"><h3>Learning & accessibility checks</h3><div id="learningChecks" role="status">Checking saved text…</div>${button('Run browser accessibility checks','auditLearning','','small')}<div id="accessibilityResults" aria-live="polite"></div><p class="help">Advisory checks only. Review vocabulary, meaningful alt text, logical focus order and all interactions using a keyboard.</p></section>`;
}
async function refreshLearningChecks(pid) {
  const report = await api('/api/projects/' + pid + '/learning-checks');
  if (S.snap?.id !== pid || S.tab !== 'finish') return;
  const target = document.getElementById('learningChecks');
  if (!target) return;
  target.innerHTML = `<p>${report.averageWords} words per sentence · estimated English grade ${report.estimatedGrade ?? 'not available'}</p><ul>${report.findings.map(f=>`<li><strong>${esc(f.area)}:</strong> ${esc(f.message)}</li>`).join('') || '<li>No sentence-length or missing-alt warnings in the checked text.</li>'}</ul><p class="help">${esc(report.note)}</p>`;
}
async function auditLearning() {
  await saveProject(true);
  if (S.dirty) throw Error('Save your latest changes before checking.');
  const pid = S.snap.id, result = document.getElementById('accessibilityResults');
  if (!result) return;
  result.textContent = 'Checking the rendered story and exercise…';
  const reports = [];
  for (const mode of ['story','exercise']) {
    const frame = document.createElement('iframe');
    frame.title = 'Temporary accessibility audit: ' + mode;
    frame.setAttribute('aria-hidden','true');frame.tabIndex=-1;
    frame.style.cssText = 'position:fixed;left:-20000px;top:0;width:1024px;height:768px;border:0;';
    try {
      const loaded = new Promise((resolve,reject)=>{frame.onload=resolve;frame.onerror=()=>reject(Error('Could not load the learner preview.'));setTimeout(()=>reject(Error('Learner preview timed out.')),15000);});
      frame.src = '/project/' + pid + '/preview/' + mode + '/index.html';
      document.body.append(frame);await loaded;
      const doc=frame.contentDocument;
      if(!doc?.getElementById(mode==='exercise'?'game':'app') && doc?.body?.textContent?.includes('"error"'))throw Error('The preview could not be rendered.');
      await new Promise((resolve,reject)=>{const script=doc.createElement('script');script.src='/vendor/axe.min.js';script.onload=resolve;script.onerror=()=>reject(Error('Accessibility engine unavailable. Build the updated Docker image, or run npm install and npm run vendor:axe.'));doc.head.append(script);});
      const report=await frame.contentWindow.axe.run(doc,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}});
      const focus= [...doc.querySelectorAll('[tabindex]')].filter(n=>n.tabIndex>0).length;
      reports.push({mode,violations:report.violations,review:report.incomplete.length,focus});
    } catch(error) {
      result.textContent=error.message;
      throw error;
    } finally {frame.remove();}
  }
  if (S.snap?.id !== pid || !result.isConnected) return;
  result.innerHTML=reports.map(r=>`<h4>${esc(r.mode)}</h4><ul>${r.violations.map(v=>`<li>${esc(v.help)} (${v.nodes.length} elements)</li>`).join('')||'<li>No automated violations found on the opening screen.</li>'}${r.focus?'<li>Positive tabindex detected: review focus order.</li>':''}</ul><p class="help">${r.review} rules need manual review. Opening screens were checked; review every stage, feedback modal and keyboard path.</p>`).join('');
}
function historyPanel() {
  return `<section class="card topspace"><h3>Version history</h3><p class="help">Restore saved content and captured images. Audio becomes stale when its text changes. Review approval must be completed again.</p>${button('Show saved versions','showActivityHistory','','small')}<div id="activityHistory"></div></section>`;
}
async function showActivityHistory() {
  const pid=S.snap.id, rows=await api('/api/projects/'+pid+'/history');
  if(S.snap?.id!==pid)return;
  document.getElementById('activityHistory').innerHTML=rows.map(r=>`<div class="row between topspace"><span>${esc(new Date(r.saved*1000).toLocaleString())} · ${esc(r.title)} · ${r.images} images</span>${button('Restore','confirmRestoreVersion','','small',`data-version="${esc(r.id)}"`)}</div>`).join('')||'<p class="help">Saved versions will appear after your next update.</p>';
}
function confirmRestoreVersion(event) {
  S.restoreVersion=event.dataset.version;
  modal('Restore this version?','<p>The current version will be kept. Restored content and images require review again. Current audio files remain and are checked against the restored text.</p>',button('Cancel','closeModal')+button('Restore version','restoreActivityVersion','','primary'));
}
async function restoreActivityVersion() {
  const pid=S.snap.id;
  if(S.dirty)throw Error('Save or reload your edits before restoring a version.');
  const next=await api('/api/projects/'+pid+'/history/'+S.restoreVersion+'/restore',{revision:S.snap.revision,sourceToken:S.snap.syncToken});
  document.getElementById('modal').close();acceptWorkspaceUpdate(next);render();toast('Saved version restored. Review content and audio before export.');
}
function backupPanel() {
  return `<section class="card topspace"><h2>Backup data</h2><p class="help">Download activities, images, audio, requests, history, preferences and saved audio keys. Models, browser sign-ins and logs are excluded. Store this private ZIP securely; keep your .env separately.</p>${button('Backup data','confirmDataBackup','download')}</section>`;
}
function confirmDataBackup() {
  modal('Create a private backup?','<p>This ZIP includes your saved API keys. Stop background work first and store the download securely.</p>',button('Cancel','closeModal')+button('Create backup','createDataBackup','download','primary'));
}
async function createDataBackup() {
  const result=await api('/api/backups',{});document.getElementById('modal').close();
  modal('Backup ready',`<p>Contains private saved keys. Keep the ZIP securely.</p><a class="button" href="${result.url}" download>Download backup ZIP</a>`,button('Close','closeModal'));
}
function scormPanel() {
  const p=S.snap.project;
  return `<section class="card topspace"><h3>SCORM export</h3><p class="help">Upload directly to your LMS. Completion requires all six exercise stages. Confirm tracking in your Moodle test course before sharing.</p><label class="field">SCORM version<select id="scormVersion"><option value="1.2">SCORM 1.2</option><option value="2004">SCORM 2004 (4th Edition)</option></select></label><label class="field">Learning level<select id="scormLevel">${p.Levels!=='Level 1'?'<option value="lower">Lower Level</option>':''}${p.Levels!=='Lower Level'?'<option value="level1">Level 1</option>':''}</select></label>${button('Export SCORM ZIP','exportScorm','download','primary')}</section>`;
}
async function exportScorm() {
  await saveProject(true);if(S.dirty)throw Error('Save your edits before exporting.');
  const result=await api('/api/projects/'+S.snap.id+'/scorm',{version:document.getElementById('scormVersion').value,level:document.getElementById('scormLevel').value,draft:!!document.getElementById('draftExport')?.checked});
  modal('SCORM package ready',`<a class="button" href="${result.url}" download>Download SCORM ${esc(result.version)}</a><p>Test completion and resume in your LMS before learner use.</p>`,button('Close','closeModal'));
}
