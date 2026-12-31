/* Real recorded WAV playback with synthetic silence; no provider requests. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),os=require('node:os'),http=require('node:http'),cp=require('node:child_process');
const {chromium}=require('playwright');
(async()=>{
 const folder=fs.mkdtempSync(path.join(os.tmpdir(),'studio-worlds-'));
 const built=cp.spawnSync(process.env.PYTHON||'python',['tools/create_learning_fixture.py','--output',folder],{cwd:path.resolve(__dirname,'..'),encoding:'utf8'});
 assert.equal(built.status,0,built.stderr);
 const server=http.createServer((request,response)=>{try{const file=path.resolve(folder,'.'+decodeURIComponent(new URL(request.url,'http://localhost').pathname));if(!file.startsWith(folder+path.sep)||!fs.statSync(file).isFile()){response.writeHead(404).end();return;}response.setHeader('Content-Type',file.endsWith('.wav')?'audio/wav':file.endsWith('.html')?'text/html; charset=utf-8':'application/json');response.end(fs.readFileSync(file));}catch{response.writeHead(404).end();}});
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const base='http://127.0.0.1:'+server.address().port;
 const browser=await chromium.launch(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{});
 try{
  const page=await browser.newPage({viewport:{width:390,height:1000},reducedMotion:'reduce'}),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.addInitScript(()=>{window.played=[];window.audioEvents=[];const Original=window.Audio;window.Audio=class extends Original{constructor(src){super(src);window.played.push(src);const name=src.startsWith('data:')?(src.length>40000?'success-effect':'wrong-effect'):src.split('/').at(-1);for(const event of ['playing','ended','pause','error'])this.addEventListener(event,()=>window.audioEvents.push({name,event}));}};});
  async function feedbackSequence(effect,narration){
   await page.waitForFunction(name=>window.audioEvents.some(e=>e.name===name&&e.event==='playing'),narration);
   const events=await page.evaluate(()=>window.audioEvents);
   const end=events.findIndex(e=>e.name===effect&&e.event==='ended'),start=events.findIndex(e=>e.name===narration&&e.event==='playing');
   assert.ok(end>=0&&start>end,'Narration must start after '+effect+' ends: '+JSON.stringify(events));
   assert.ok(!events.some(e=>e.name===effect&&e.event==='error'),'Uploaded MP3 did not decode');
  }
  await page.goto(base+'/index.html');await page.locator('#start').click();
  await page.locator('#worldInstruction').click();
  await page.waitForFunction(()=>window.played.some(name=>name.endsWith('stage_01_instruction.wav')));
  await page.locator('[data-world-question]').click();
  assert.ok((await page.evaluate(()=>played)).some(name=>name.endsWith('node_01_question.wav')));
  await page.evaluate(()=>window.audioEvents=[]);
  await page.locator('[data-world-choice="1"]').click();await page.locator('#worldFeedbackNext').waitFor();
  assert.equal(await page.locator('#feedbackTitle').innerText(),'Try again');
  assert.ok((await page.locator('#feedbackDialog .world-portrait').getAttribute('aria-label')).includes('disappointed'));
  await feedbackSequence('wrong-effect','stage_01_node_01_feedback_02.wav');
  await page.locator('#worldFeedbackNext').click();assert.ok((await page.locator('.world-scenario-path').innerText()).includes('Decision 1 of 3'));
  for(const [node,index] of [0,1,0].entries()){await page.evaluate(()=>window.audioEvents=[]);await page.locator('[data-world-choice="'+index+'"]').click();await page.locator('#worldFeedbackNext').waitFor();assert.equal(await page.locator('#feedbackTitle').innerText(),'Correct');await feedbackSequence('success-effect','stage_01_node_0'+(node+1)+'_feedback_0'+(index+1)+'.wav');await page.locator('#worldFeedbackNext').click();}
  assert.equal(await page.locator('#points').innerText(),'30 points');
  const audio=await page.evaluate(()=>played);
  assert.ok(audio.indexOf('assets/audio/stage_01_node_01_choice_01.wav')<audio.indexOf('assets/audio/stage_01_node_01_feedback_01.wav'));
  await page.locator('[data-bookmark-save]').click();await page.locator('[data-page-leave]').click();await page.locator('[data-bookmarks-open]').click();await page.locator('[data-page-open="0"]').click();await page.locator('#feedbackContinue').click();
  assert.equal(await page.locator('#points').innerText(),'50 points');
  await page.evaluate(()=>window.audioEvents=[]);await page.locator('#worldCheck').click();await feedbackSequence('wrong-effect','stage_03_retry.wav');assert.equal(await page.locator('#feedbackTitle').innerText(),'Let us try again');await page.locator('#feedbackContinue').click();
  for(const [note,pot] of [[0,0],[1,1],[2,1]]){await page.locator('[data-money-note="'+note+'"]').click();await page.locator('[data-pot="'+pot+'"]').click();}
  await page.evaluate(()=>window.audioEvents=[]);await page.locator('#worldCheck').click();await feedbackSequence('success-effect','stage_03_correct.wav');await page.waitForFunction(()=>document.getElementById('points').textContent==='60 points');
  assert.equal(await page.locator('#tokens').innerText(),'6 skill tokens');
  await page.locator('#feedbackContinue').click();
  await page.locator('[data-go="2"]').click();
  for(const [note,pot] of [[0,0],[1,1],[2,1]]){await page.locator('[data-money-note="'+note+'"]').click();await page.locator('[data-pot="'+pot+'"]').click();}
  await page.locator('#worldCheck').click();assert.equal(await page.locator('#points').innerText(),'60 points','Repeated correct checks must not farm rewards');await page.locator('#feedbackContinue').click();
  await page.setViewportSize({width:320,height:1000});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.goto(base+'/story.html');assert.ok((await page.locator('.concept-summary').innerText()).includes('Why it matters'));
  await page.goto(base+'/upper.html');assert.ok((await page.locator('.concept-summary').innerText()).includes('avoid misunderstandings'));
  await page.emulateMedia({reducedMotion:'no-preference'});await page.goto(base+'/index.html');await page.locator('#start').click();await page.locator('[data-world-choice="0"]').click();await page.locator('.skill-flying-reward').first().waitFor();assert.equal(await page.locator('#points').innerText(),'0 points');await page.waitForFunction(()=>document.getElementById('points').textContent==='10 points');
  await page.locator('#worldFeedbackNext').click();
  await page.evaluate(()=>window.audioEvents=[]);
  await page.locator('[data-world-choice="0"]').click();await page.locator('#worldFeedbackNext').waitFor();
  await page.waitForFunction(()=>window.audioEvents.some(e=>e.name==='wrong-effect'&&e.event==='playing'));
  await page.locator('#worldFeedbackNext').click();
  await page.waitForTimeout(3000);
  assert.ok(!(await page.evaluate(()=>window.audioEvents)).some(e=>e.name.includes('_feedback_')&&e.event==='playing'),'Cancelled effect started stale narration');
  assert.deepEqual(errors,[]);console.log('Practical worlds, recorded choice order, retry gates, once-only rewards, both story levels, mobile layout and uploaded effect-before-feedback playback passed.');
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));fs.rmSync(folder,{recursive:true,force:true});}
})().catch(error=>{console.error(error);process.exitCode=1;});
