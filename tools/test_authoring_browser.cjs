/* Isolated authoring smoke test: no production projects, accounts or AI calls. */
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const net=require('node:net');
const {spawn,execFileSync}=require('node:child_process');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..');
const python=process.env.PYTHON || 'python';
function assert(value,message){if(!value)throw Error(message);}
(async()=>{
  const temporary=await fs.mkdtemp(path.join(os.tmpdir(),'studio-browser-'));
  const env={...process.env,ACTIVITY_DATA:temporary,PYTHONUTF8:'1'};
  let server,browser;
  try {
    const id=execFileSync(python,['-c',"import json,core; p=core.parse_activity(json.dumps(core.schema_example())); pid=core.create_project(p); snap=core.snapshot(pid); p['Title']='Browser test activity'; core.save_project(pid,p,snap['revision'],snap['syncToken']); print(pid)"],{cwd:root,env,encoding:'utf8'}).trim();
    const probe=net.createServer();await new Promise(resolve=>probe.listen(0,'127.0.0.1',resolve));
    const port=probe.address().port;await new Promise(resolve=>probe.close(resolve));
    server=spawn(python,['server.py','--host','127.0.0.1','--port',String(port)],{cwd:root,env,stdio:'ignore'});
    const base='http://127.0.0.1:'+port;
    let ready=false;
    for(let i=0;i<100;i++){try{if((await fetch(base+'/healthz')).ok){ready=true;break;}}catch{} await new Promise(r=>setTimeout(r,100));}
    assert(ready,'Isolated authoring server did not start');
    browser=await chromium.launch({headless:true});
    const page=await browser.newPage({viewport:{width:390,height:844}});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    await page.goto(base+'/#/reviews');
    await page.getByLabel('Search activities to review').fill('browser test');
    await page.getByRole('link',{name:/Browser test activity/}).waitFor();
    await page.goto(base+'/#/activity/'+id+'/finish');
    await page.getByRole('heading',{name:'Version history'}).waitFor();
    await page.getByRole('button',{name:'Show saved versions'}).click();
    await page.locator('#activityHistory [data-version]').first().click();
    await page.getByRole('button',{name:'Restore version',exact:true}).click();
    await page.getByText('Saved version restored. Review content and audio before export.',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Run browser accessibility checks'}).click();
    await page.locator('#accessibilityResults').getByText(/rules need manual review/).first().waitFor({timeout:30000});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Finish page overflows on a phone');
    await page.goto(base+'/#/settings');
    await page.getByRole('button',{name:'Backup data',exact:true}).click();
    await page.getByRole('button',{name:'Create backup',exact:true}).click();
    await page.getByRole('link',{name:'Download backup ZIP'}).waitFor();
    assert(errors.length===0,'Browser errors: '+errors.join('; '));
    console.log('Phone search, history restore, rendered axe checks and Settings backup passed.');
  } finally {
    if(browser)await browser.close();
    if(server){server.kill();await new Promise(resolve=>server.once('close',resolve));}
    const allowed=path.resolve(os.tmpdir())+path.sep+'studio-browser-';
    if(!path.resolve(temporary).startsWith(allowed))throw Error('Unexpected test cleanup path');
    await fs.rm(temporary,{recursive:true,force:true});
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
