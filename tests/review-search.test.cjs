const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
function setup(){
 const nodes={reviewActivitySearch:{value:'',focus(){this.focused=true}},reviewActivityList:{},reviewResultCount:{},clearReviewSearch:{}};
 const listeners={};
 const context=vm.createContext({S:{reviewSearch:'',state:{projects:[
  {id:'a',Title:'Asking for Snacks',Category:'Communication skills'},
  {id:'b',Title:'Café safety',Category:'Daily living'},
  {id:'c',Title:'Snacks narration',Category:'Communication skills',kind:'audio'}
 ]}},esc:s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),icon:()=>'',document:{getElementById:id=>nodes[id],addEventListener:(name,fn)=>{(listeners[name]??=[]).push(fn)}}});
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../web/reviews.js'),'utf8'),context);
 return {context,nodes,listeners,run:code=>vm.runInContext(code,context)};
}
test('finds titles and categories, ignoring case and accents; excludes audio projects',()=>{
 const {run}=setup();
 for(const query of ['SNACKS','asking communication','skills'])assert.equal(run(`reviewProjects(${JSON.stringify(query)}).map(p=>p.id).join()`),'a');
 assert.equal(run("reviewProjects('cafe').map(p=>p.id).join()"),'b');
 assert.equal(run("reviewProjects('missing').length"),0);
 assert.equal(run("reviewProjects('').length"),2);
});
test('input filters in place and clear restores results and input focus',()=>{
 const {run,nodes,listeners}=setup(),input=nodes.reviewActivitySearch;
 input.value='snacks';input.selectionStart=3;
 listeners.input.forEach(fn=>fn({target:{id:'reviewActivitySearch'}}));
 assert.match(nodes.reviewActivityList.innerHTML,/Asking for Snacks/);
 assert.doesNotMatch(nodes.reviewActivityList.innerHTML,/Café safety/);
 assert.equal(nodes.reviewResultCount.textContent,'1 of 2 activities');
 assert.equal(input.selectionStart,3);assert.equal(nodes.reviewActivitySearch,input);
 run('clearReviewSearch()');
 assert.equal(input.value,'');assert.equal(input.focused,true);
 assert.equal(nodes.clearReviewSearch.hidden,true);
 assert.equal(nodes.reviewResultCount.textContent,'2 activities');
});
test('no results and search values render safely',()=>{
 const {run}=setup();
 run('S.reviewSearch=\'<img src=x onerror=alert(1)>\'');
 const html=run('reviewHubPage()');
 assert.match(html,/No matching activities/);
 assert.match(html,/&lt;img/);assert.doesNotMatch(html,/<img src=x/);
});
