'use strict';
const SCORM_VERSION = __SCORM_VERSION__;
const frame = document.getElementById('activityFrame');
const statusLine = document.getElementById('lmsStatus');
const is12 = SCORM_VERSION === '1.2';
let api = null, initialized = false, terminated = false, completed = false;
const startedAt = Date.now();
window.ActivityStudioResume = {};
function findAPI(start) {
  let current = start;
  for (let i = 0; current && i < 100; i++) {
    try {
      if (current[is12 ? 'API' : 'API_1484_11']) return current[is12 ? 'API' : 'API_1484_11'];
      if (current.parent === current) break;
      current = current.parent;
    } catch {break;}
  }
  return null;
}
function invoke(name, ...args) {
  if (!api) return '';
  try {return api[(is12 ? 'LMS' : '') + name](...args);}
  catch {statusLine.textContent = 'Your LMS connection needs attention. Progress may not be saved.'; return '';}
}
function set(name, value) {
  const result = invoke('SetValue', name, String(value));
  if (String(result) !== 'true') statusLine.textContent = 'Your LMS could not save progress. Keep this page open and contact your educator.';
  return String(result) === 'true';
}
function commit() {
  if (initialized && String(invoke('Commit', '')) !== 'true') statusLine.textContent = 'Your LMS could not save progress. Check your connection.';
}
function progress(record) {
  if (!initialized || terminated) return;
  const earned = [...new Set((Array.isArray(record.earned) ? record.earned : []).filter(x => Number.isInteger(x) && x >= 0 && x < 6))];
  const skipped = [...new Set((Array.isArray(record.skipped) ? record.skipped : []).filter(x => Number.isInteger(x) && x >= 0 && x < 6))];
  const stage = Math.max(0, Math.min(5, Number(record.stage) || 0));
  const frontier = Math.max(stage, Math.min(5, Number(record.frontier) || 0));
  const bookmark = {earned, skipped, stage, frontier};
  if (Array.isArray(record.rewards)) bookmark.rewards = [...new Set(record.rewards.filter(key => typeof key === "string" && /^stage:[0-5](?::(?:node:[0-5]|page:[0-7]:(?:save|find)))?$/.test(key)))].slice(0,96);
  window.ActivityStudioResume = bookmark;
  const score = Math.round(earned.length / 6 * 100);
  completed ||= earned.length === 6;
  set('cmi.suspend_data', JSON.stringify(bookmark));
  set(is12 ? 'cmi.core.lesson_location' : 'cmi.location', String(stage));
  // Completed attempts are not downgraded when the learner chooses Play again.
  const finalScore = completed ? 100 : score;
  set(is12 ? 'cmi.core.score.min' : 'cmi.score.min', 0);
  set(is12 ? 'cmi.core.score.max' : 'cmi.score.max', 100);
  set(is12 ? 'cmi.core.score.raw' : 'cmi.score.raw', finalScore);
  set(is12 ? 'cmi.core.lesson_status' : 'cmi.completion_status', completed ? 'completed' : 'incomplete');
  if (!is12) {
    set('cmi.score.scaled', finalScore / 100);
    set('cmi.progress_measure', finalScore / 100);
    set('cmi.success_status', completed ? 'passed' : 'unknown');
  }
  commit();
}
function finishSession() {
  if (!initialized || terminated) return;
  const seconds = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
  const duration = is12 ? `${String(Math.floor(seconds / 3600)).padStart(4,'0')}:${String(Math.floor(seconds % 3600 / 60)).padStart(2,'0')}:${String(seconds % 60).padStart(2,'0')}` : `PT${seconds}S`;
  set(is12 ? 'cmi.core.session_time' : 'cmi.session_time', duration);
  set(is12 ? 'cmi.core.exit' : 'cmi.exit', completed ? '' : 'suspend');
  commit();
  invoke(is12 ? 'Finish' : 'Terminate', '');
  terminated = true;
}
api = findAPI(window.parent) || findAPI(window.opener);
if (api) {
  initialized = String(invoke('Initialize', '')) === 'true';
  if (initialized) {
    const previous = invoke('GetValue', is12 ? 'cmi.core.lesson_status' : 'cmi.completion_status');
    completed = ['completed','passed'].includes(previous);
    try {window.ActivityStudioResume = JSON.parse(invoke('GetValue', 'cmi.suspend_data') || '{}');} catch {}
    if (!window.ActivityStudioResume || typeof window.ActivityStudioResume !== 'object') window.ActivityStudioResume = {};
    if (!previous || ['not attempted','not_attempted','unknown'].includes(previous)) set(is12 ? 'cmi.core.lesson_status' : 'cmi.completion_status', 'incomplete');
    statusLine.textContent = completed ? 'This activity is completed. You can practise again.' : 'Progress saves to your LMS. Complete all six exercise stages to finish.';
    commit();
  } else statusLine.textContent = 'Your LMS could not start this attempt. Progress will not be saved.';
} else statusLine.textContent = 'Preview mode: no LMS connection. Progress will not be saved.';
document.querySelectorAll('[data-page]').forEach(button => button.addEventListener('click', () => {frame.src = button.dataset.page;}));
window.addEventListener('message', event => {
  if (event.source !== frame.contentWindow || event.origin !== location.origin || event.data?.type !== 'ActivityStudioProgress') return;
  progress(event.data);
});
window.addEventListener('pagehide', finishSession);
window.addEventListener('beforeunload', finishSession);
document.addEventListener('visibilitychange', () => {if (document.hidden) commit();});
frame.src = 'exercise/index.html';
