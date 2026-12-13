const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
function setup(version,values={}) {
  const calls=[],listeners={},frame={contentWindow:{}},status={};
  const api={};
  for(const name of ['Initialize','GetValue','SetValue','Commit',version==='1.2'?'Finish':'Terminate']) {
    api[(version==='1.2'?'LMS':'')+name]=(...args)=>{calls.push([name,...args]);if(name==='GetValue')return values[args[0]]||'';if(name==='SetValue')values[args[0]]=args[1];return 'true';};
  }
  const window={parent:{[version==='1.2'?'API':'API_1484_11']:api},addEventListener:(key,fn)=>{listeners[key]=fn;}};
  const context=vm.createContext({window,location:{origin:'https://lms.example'},document:{getElementById:id=>id==='activityFrame'?frame:status,querySelectorAll:()=>[],addEventListener:()=>{},hidden:false},Date});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../templates/ScormRuntime.js'),'utf8').replace('__SCORM_VERSION__',JSON.stringify(version)),context);
  return {window,listeners,frame,values,calls};
}
for(const version of ['1.2','2004'])test('SCORM '+version+' completion, score, resume and termination',()=>{
  const s=setup(version,{'cmi.suspend_data':'{"stage":2,"earned":[0,1]}' });
  assert.equal(s.window.ActivityStudioResume.stage,2);
  const emit=earned=>s.listeners.message({source:s.frame.contentWindow,origin:'https://lms.example',data:{type:'ActivityStudioProgress',stage:5,frontier:5,earned}});
  emit([0,1]);assert.equal(s.values[version==='1.2'?'cmi.core.lesson_status':'cmi.completion_status'],'incomplete');
  emit([0,1,2,3,4,5]);assert.equal(s.values[version==='1.2'?'cmi.core.lesson_status':'cmi.completion_status'],'completed');
  emit([]);assert.equal(s.values[version==='1.2'?'cmi.core.score.raw':'cmi.score.raw'],'100');
  s.listeners.pagehide();s.listeners.beforeunload();
  assert.equal(s.calls.filter(c=>c[0]===(version==='1.2'?'Finish':'Terminate')).length,1);
});
test('ignores progress from other frames or origins',()=>{
  const s=setup('1.2');
  s.listeners.message({source:{},origin:'https://evil.example',data:{type:'ActivityStudioProgress',earned:[0,1,2,3,4,5]}});
  assert.notEqual(s.values['cmi.core.lesson_status'],'completed');
});
