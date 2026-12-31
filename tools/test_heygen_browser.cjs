/* Isolated video UI test. No runner process, credentials, network providers or paid renders. */
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),net=require('node:net');
const {spawn,execFileSync}=require('node:child_process');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),python=process.env.PYTHON||'python';
function assert(ok,message){if(!ok)throw Error(message);}
(async()=>{
 const temporary=await fs.mkdtemp(path.join(os.tmpdir(),'studio-heygen-'));
 const env={...process.env,ACTIVITY_DATA:temporary,PYTHONUTF8:'1'};
 let server,browser;
 try{
  const setup=`import io,json,core\nfrom PIL import Image\np=core.parse_activity(json.dumps(core.schema_example()))\npid=core.create_project(p)\nroot=core.project_dir(pid)\nb=io.BytesIO(); Image.new('RGB',(900,600),'#d3dcee').save(b,'PNG')\nfor i in range(5): core.put_image(pid,i,b.getvalue())\np=core.read_json(root/'activity.json')\nfor s in p['Scenes']: s['ImageApproved']=True\ncore.atomic(root/'activity.json',p)\nvariables=[f'narration_{i:02}' for i in range(1,6)]+['scene_02_image_01','scene_02_image_02','scene_03_image_03','scene_04_image_04','scene_04_image_05']\ncore.atomic(core.DATA/'heygen/templates.json',{'templates':[{'name':name,'templateId':str(i)*32,'sceneIds':[f'scene{j}' for j in range(5)],'variables':variables} for i,name in enumerate(['Purple','Blue','Cream','Burgundy'],1)]})\nprint(pid)`;
  const id=execFileSync(python,['-c',setup],{cwd:root,env,encoding:'utf8'}).trim();
  const probe=net.createServer();await new Promise(r=>probe.listen(0,'127.0.0.1',r));const port=probe.address().port;await new Promise(r=>probe.close(r));
  server=spawn(python,['server.py','--host','127.0.0.1','--port',String(port)],{cwd:root,env,stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{if((await fetch(base+'/healthz')).ok)break;}catch{}await new Promise(r=>setTimeout(r,100));}
  browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
  const page=await browser.newPage({viewport:{width:390,height:844}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(base+'/#/activity/'+id+'/video');
  await page.getByLabel('Video design').waitFor();
  assert(await page.locator('#heygenTemplate option').count()===4,'Four templates must be available');
  await page.getByLabel('Video design').selectOption('2'.repeat(32));
  await page.getByRole('button',{name:'Generate video',exact:true}).click();
  await page.getByRole('heading',{name:'Generate this video?'}).waitFor();
  assert((await page.locator('#modal').innerText()).includes('Blue presenter'),'Selected template was lost');
  await page.getByRole('button',{name:'Generate with HeyGen',exact:true}).click();
  await page.locator('.heygen-job').filter({hasText:'Queued'}).waitFor();
  const files=await fs.readdir(path.join(temporary,'projects',id,'videos'));
  assert(files.filter(f=>f.endsWith('.json')).length===1,'One click should create one job');
  const job=JSON.parse(await fs.readFile(path.join(temporary,'projects',id,'videos',files[0]),'utf8'));
  assert(job.templateId==='2'.repeat(32),'Wrong template queued');
  assert(Object.keys(job.variables).length===10,'All narration/image variables must be supplied');
  await page.getByRole('button',{name:'Generate video',exact:true}).click();
  await page.getByRole('button',{name:'Generate with HeyGen',exact:true}).click();
  assert((await fs.readdir(path.join(temporary,'projects',id,'videos'))).filter(f=>f.endsWith('.json')).length===1,'Repeated submission bought a duplicate job');
  const request=path.join(temporary,'requests',job.id);
  await fs.rm(path.join(request,'.runner-queued'));
  await fs.writeFile(path.join(request,'.runner-result'),JSON.stringify({state:'Failed',reason:'Synthetic paused render'}));
  await fs.writeFile(path.join(request,'results','remote.json'),JSON.stringify({video_id:'existing-video-id',status:'processing'}));
  await page.getByRole('button',{name:'Resume checks · reuse saved render'}).waitFor({timeout:15000});
  await page.getByRole('button',{name:'Resume checks · reuse saved render'}).click();
  assert(await fs.stat(path.join(request,'.runner-queued')),'Resume should requeue the same saved job');
  await fs.writeFile(path.join(temporary,'projects',id,'videos',job.id+'.json'),JSON.stringify({...job,status:'Ready',message:'Video is ready to review.'}));
  await fs.writeFile(path.join(temporary,'projects',id,'videos',job.id+'.mp4'),Buffer.concat([Buffer.from([0,0,0,24]),Buffer.from('ftypisom'),Buffer.alloc(52)]));
  await page.locator('.heygen-preview').waitFor({timeout:15000});
  await page.getByRole('link',{name:'Download MP4',exact:true}).waitFor();
  await page.setViewportSize({width:320,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Video UI overflows at 320px');
  assert(errors.length===0,'Browser errors: '+errors.join('; '));
  console.log('Four templates, generation confirmation, duplicate protection, same-render resume, MP4 preview and phone layout passed without a provider call.');
 }finally{
  if(browser)await browser.close();
  if(server){server.kill();await new Promise(r=>server.once('close',r));}
  if(!path.resolve(temporary).startsWith(path.resolve(os.tmpdir())+path.sep+'studio-heygen-'))throw Error('Unexpected test cleanup path');
  await fs.rm(temporary,{recursive:true,force:true});
 }
})().catch(error=>{console.error(error);process.exitCode=1;});
