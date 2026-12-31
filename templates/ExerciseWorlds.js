/* Practical environments, recorded scenario audio and once-only rewards. */
let worldEpoch=0,worldAudio=null,worldAudioDone=null,world={node:0,busy:false,selected:-1,placed:{},saved:new Set(),page:0,left:false,bookmarks:false,goals:new Set()},rewardKeys=new Set(),rewardCount=0,rewardEpoch=0;
const isWorld=s=>['branch','browser','allocate'].includes(s.Type);
function resetWorld(){worldEpoch++;stopWorldAudio();world={node:0,busy:false,selected:-1,placed:{},saved:new Set(),page:0,left:false,bookmarks:false,goals:new Set()};}
function stopWorldAudio(){const done=worldAudioDone;worldAudioDone=null;if(worldAudio){worldAudio.pause();worldAudio.removeAttribute('src');worldAudio.load();worldAudio=null;}document.querySelectorAll('.world-playing').forEach(el=>el.classList.remove('world-playing'));done?.(false);}
function playWorldAudio(names,button){
 stopAudio();const epoch=worldEpoch;
 return new Promise(resolve=>{let index=0,timer;
  const finish=ok=>{clearTimeout(timer);button?.classList.remove('world-playing');if(worldAudioDone===finish)worldAudioDone=null;resolve(ok);};worldAudioDone=finish;
  function next(){clearTimeout(timer);if(epoch!==worldEpoch)return finish(false);if(index===names.length)return finish(true);const audio=new Audio(wav(names[index++]));worldAudio=audio;button?.classList.add('world-playing');audio.onended=next;audio.onerror=()=>{feedbackMessage('This recording needs updating. Generate the current audio in Studio.');finish(false);};timer=setTimeout(()=>{audio.pause();finish(false);},45000);audio.play().catch(audio.onerror);}
  next();
 });
}
function updateRewardCounters(){document.getElementById('points').textContent=rewardCount*10+' points';document.getElementById('tokens').textContent=rewardCount+' skill token'+(rewardCount===1?'':'s');}
function awardSkill(key){if(rewardKeys.has(key))return false;rewardKeys.add(key);reportLmsProgress();const epoch=rewardEpoch;requestAnimationFrame(()=>flyReward(epoch));return true;}
async function flyReward(epoch){
 const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
 if(reduced){rewardCount=rewardKeys.size;updateRewardCounters();return;}
 const layer=document.createElement('div');layer.className='skill-reward-flight';layer.setAttribute('aria-hidden','true');
 (feedbackDialog.open?feedbackDialog:document.body).append(layer);
 const continueButton=feedbackDialog.open?(document.getElementById('worldFeedbackNext')||document.getElementById('feedbackContinue')):null;
 if(continueButton)continueButton.disabled=true;
 const targets=[document.getElementById('points'),document.getElementById('tokens')];
 const chips=targets.map((_,i)=>{const el=document.createElement('div');el.className='skill-flying-reward';el.style.left=(innerWidth/2+(i===0?-120:8))+'px';el.style.top=(innerHeight/2-56)+'px';el.innerHTML='<span>'+(i===0?'✦':'★')+'</span><strong>'+(i===0?'+10':'+1')+'</strong><small>'+(i===0?'points':'skill token')+'</small>';layer.append(el);return el;});
 try{await Promise.all(chips.map((el,i)=>el.animate([{opacity:0,transform:'scale(.5)'},{opacity:1,transform:'scale(1.07)',offset:.7},{opacity:1,transform:'scale(1)'}],{duration:420,delay:i*80,fill:'forwards'}).finished));await new Promise(resolve=>setTimeout(resolve,500));if(epoch!==rewardEpoch)return;await Promise.all(chips.map((el,i)=>{const a=el.getBoundingClientRect(),b=targets[i].getBoundingClientRect();return el.animate([{opacity:1,transform:'translate(0,0) scale(1)'},{opacity:1,transform:'translate('+(b.left+b.width/2-a.left-a.width/2)+'px,'+(b.top+b.height/2-a.top-a.height/2)+'px) scale(.15)'}],{duration:800,delay:i*90,fill:'forwards',easing:'cubic-bezier(.45,0,.2,1)'}).finished;}));}catch{}finally{layer.remove();if(continueButton?.isConnected)continueButton.disabled=false;}
 if(epoch!==rewardEpoch)return;rewardCount=rewardKeys.size;updateRewardCounters();targets.forEach(el=>el.animate?.([{transform:'scale(1)'},{transform:'scale(1.15)'},{transform:'scale(1)'}],{duration:350}));
}
function completionConfetti(){if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;const el=document.createElement('div');el.className='world-confetti';el.setAttribute('aria-hidden','true');for(let i=0;i<36;i++){const bit=document.createElement('i');bit.style.left=((i*37)%100)+'%';bit.style.animationDelay=(i%6*.08)+'s';el.append(bit);}document.body.append(el);setTimeout(()=>el.remove(),2500);}
function nodePrefix(s){return prefix()+'_'+(s.NodeAudioVariant||'')+'node_'+id(world.node);}
function actorPortrait(s,expression='talking'){const name=s.ActorName||(s.Actor==='male'?'Daniel':'Nora'),x={talking:0,happy:50,disappointed:100}[expression],y=s.Actor==='male'?0:100;return `<div class="world-portrait-side"><div class="world-portrait" role="img" aria-label="${esc(name)}, ${expression} expression" style="background-image:url('${P.CharacterSheet}');background-position:${x}% ${y}%"></div><span class="world-name">${esc(name)}</span></div>`;}
function renderWorld(s){
 game.dataset.type=s.Type;game.dataset.layout=s.Layout;game.dataset.theme=s.Theme||'neutral';
 const top=`<div class="world-heading"><span class="pill">${esc(labels[s.Type])}</span><h2 id="stageTitle" tabindex="-1">${spoken(s.Title)}</h2><p>${spoken(s.Instruction)}</p><button id="worldInstruction" ${world.busy?'disabled':''}>🔊 Listen to instructions</button></div>`;
 let content='';
 if(s.Type==='branch'){
  const node=s.Items[world.node],name=s.ActorName||(s.Actor==='male'?'Daniel':'Nora');
  content=`<div class="world-scenario-path" aria-label="Scenario progress">${s.Items.map((_,i)=>`<span class="world-step ${i<world.node?'done':i===world.node?'current':''}" aria-label="Decision ${i+1}: ${i<world.node?'complete':i===world.node?'current':'locked'}">${i<world.node?'✓':i===world.node?i+1:'🔒'}</span>`).join('')}<span>Decision ${world.node+1} of ${s.Items.length}</span></div><div class="world-character-scene">${actorPortrait(s)}<div class="world-dialogue"><span class="world-speaker">${esc(name)} says</span><p>${spoken(node.Situation)}</p><div class="world-question"><h3>${spoken(node.Text)}</h3><button class="sound" data-world-question aria-label="Listen to the question and all choices">🔊</button></div><div class="world-actions">${node.Choices.map((c,i)=>`<button class="world-choice ${world.selected===i?'chosen':''}" data-world-choice="${i}" ${world.busy?'disabled':''}>${spoken(c.Text)}</button>`).join('')}</div>${world.busy?'<p class="world-listening" role="status">Listening to your choice…</p>':''}</div></div>`;
 }else if(s.Type==='browser')content=browserWorld(s);else content=allocationWorld(s);
 game.innerHTML=`<section class="board world-board">${top}<div class="world-reminder">${storyReminder(s)}</div>${content}<div class="world-controls"><button id="worldReset">Reset this stage</button>${s.Type==='allocate'?'<button class="primary" id="worldCheck">Check my plan</button>':''}${earned.has(stage)?'<button class="primary" id="worldNext">'+(stage===5?'Finish exercise':'Next stage')+'</button>':''}</div></section>`;
 document.getElementById('worldInstruction').onclick=e=>playWorldAudio([prefix()+'_title',prefix()+'_instruction'],e.currentTarget);
 document.getElementById('worldReset').onclick=()=>{resetWorld();render();};document.getElementById('worldNext')?.addEventListener('click',advance);
 document.querySelectorAll('[data-reminder]').forEach(b=>b.onclick=()=>toggleAudio(s.StoryReminder[+b.dataset.reminder].Audio,b.closest('[data-audio-block]'),b));
 if(s.Type==='branch'){
  document.querySelector('[data-world-question]').onclick=e=>playWorldAudio([nodePrefix(s)+'_question'],e.currentTarget);
  document.querySelectorAll('[data-world-choice]').forEach(button=>button.onclick=async()=>{
   if(world.busy)return;const epoch=worldEpoch,index=+button.dataset.worldChoice,node=s.Items[world.node],choice=node.Choices[index],base=nodePrefix(s);world.busy=true;world.selected=index;renderWorld(s);
   await playWorldAudio([base+'_choice_'+id(index)],document.querySelector('[data-world-choice="'+index+'"]'));
   if(epoch!==worldEpoch)return;world.busy=false;if(choice.Correct){awardSkill('stage:'+stage+':node:'+world.node);if(world.node===s.Items.length-1)pass(false);}
   showBranchFeedback(s,choice,index,base);
  });
 }else if(s.Type==='browser')bindBrowserWorld(s);else bindAllocationWorld(s);
}
function showBranchFeedback(s,choice,index,base){
 const correct=choice.Correct;good=correct;feedback=choice.Feedback;
 feedbackDialog.classList.toggle('is-good',correct);feedbackDialog.classList.add('world-feedback');
 feedbackDialog.innerHTML=`<div class="world-character-scene">${actorPortrait(s,correct?'happy':'disappointed')}<div class="world-dialogue"><span class="world-feedback-tag">${correct?'★ Skill token earned':'Still on decision '+(world.node+1)}</span><h2 id="feedbackTitle">${correct?'Correct':'Try again'}</h2><p id="feedbackText">${spoken(choice.Feedback)}</p><p id="feedbackAudioStatus" role="status" hidden></p><div class="feedback-actions"><button id="worldFeedbackListen">🔊 Listen again</button><button class="primary" id="worldFeedbackNext">${correct?(world.node===s.Items.length-1?'Continue':'Next decision'):'Try again'}</button></div></div></div>`;
 const close=()=>{stopAudio();feedbackDialog.close();feedbackDialog.classList.remove('world-feedback');};
 const retry=()=>{close();world.selected=-1;renderWorld(s);document.querySelector('[data-world-choice]')?.focus();};
 document.getElementById('worldFeedbackNext').onclick=()=>{if(!correct)return retry();close();if(world.node===s.Items.length-1){advance();return;}world.node++;world.selected=-1;renderWorld(s);document.querySelector('[data-world-choice]')?.focus();};
 const replay=()=>playFeedbackAudio(correct,()=>playWorldAudio([base+'_feedback_'+id(index)],document.getElementById('worldFeedbackListen')));
 document.getElementById('worldFeedbackListen').onclick=replay;
 feedbackDialog.oncancel=e=>{e.preventDefault();retry();};feedbackDialog.onclose=stopAudio;
 feedbackDialog.onkeydown=e=>trapWorldDialog(e);
 if(!feedbackDialog.open)feedbackDialog.showModal();document.getElementById('worldFeedbackNext').focus();replay();
}
function trapWorldDialog(event){if(event.key!=='Tab')return;const buttons=[...feedbackDialog.querySelectorAll('button:not(:disabled)')];if(event.shiftKey&&document.activeElement===buttons[0]){event.preventDefault();buttons.at(-1).focus();}else if(!event.shiftKey&&document.activeElement===buttons.at(-1)){event.preventDefault();buttons[0].focus();}}
function browserGoal(s){return s.Targets.find(title=>!world.goals.has(title));}
function browserWorld(s){
 const goal=browserGoal(s),page=Number.isInteger(world.page)?s.Items[world.page]:null;
 return `<div class="bookmark-world"><div class="world-task" role="status">${goal?'Save “'+esc(goal)+'”. Leave it, then find it again.':'You found every saved page.'}</div><div class="browser-frame"><div class="browser-tabs">${s.Items.map((item,i)=>`<button data-page-tab="${i}" ${world.page===i&&!world.bookmarks?'aria-current="page"':''}>${esc(item.Text)}</button>`).join('')}</div><div class="browser-toolbar"><span>${world.bookmarks?'My bookmarks':page?esc(page.Text):'New page'}</span><button data-bookmark-save aria-label="Save this page as a bookmark" aria-pressed="${page?world.saved.has(world.page):false}" ${!page||world.bookmarks?'disabled':''}>${page&&world.saved.has(world.page)?'★':'☆'}</button><button data-bookmarks-open>Bookmarks</button></div><div class="browser-page">${world.bookmarks?`<h3>My bookmarks</h3><div class="saved-pages">${[...world.saved].map(i=>`<button data-page-open="${i}">★ ${esc(s.Items[i].Text)} ↗</button>`).join('')||'<p>No saved pages yet.</p>'}</div>`:page?`<div class="page-illustration" aria-hidden="true">▤</div><h3>${spoken(page.Text)}</h3><p>${spoken(page.Target)}</p><button data-page-audio>🔊 Listen to this page</button>${world.saved.has(world.page)?'<button data-page-leave>Leave this page</button>':''}`:'<h3>You left the page.</h3><p>Open Bookmarks to find your saved page.</p>'}</div></div></div>`;
}
function worldHint(s){good=false;feedback=s.RetryFeedback;showFeedback();}
function bindBrowserWorld(s){
 document.querySelectorAll('[data-page-tab]').forEach(b=>b.onclick=()=>{world.page=+b.dataset.pageTab;world.bookmarks=false;renderWorld(s);});
 document.querySelector('[data-bookmark-save]').onclick=()=>{if(!Number.isInteger(world.page))return;world.saved.add(world.page);const awarded=s.Items[world.page].Text===browserGoal(s)&&awardSkill('stage:'+stage+':page:'+world.page+':save');renderWorld(s);if(awarded)playFeedbackAudio(true);};
 document.querySelector('[data-bookmarks-open]').onclick=()=>{world.bookmarks=true;renderWorld(s);};
 document.querySelector('[data-page-leave]')?.addEventListener('click',()=>{world.page=null;world.left=true;renderWorld(s);});
 document.querySelector('[data-page-audio]')?.addEventListener('click',e=>playWorldAudio([prefix()+'_item_'+id(world.page),prefix()+'_page_'+id(world.page)],e.currentTarget));
 document.querySelectorAll('[data-page-open]').forEach(b=>b.onclick=()=>{const i=+b.dataset.pageOpen;if(!world.left||s.Items[i].Text!==browserGoal(s)){worldHint(s);return;}world.page=i;world.bookmarks=false;world.goals.add(s.Items[i].Text);awardSkill('stage:'+stage+':page:'+i+':find');if(!browserGoal(s)){pass(false);good=true;feedback=s.CorrectFeedback;renderWorld(s);showFeedback();}else{world.left=false;renderWorld(s);playFeedbackAudio(true);}});
}
function allocationWorld(s){
 const amount=i=>Math.round(Number(s.Items[i].Target)*100),total=j=>Object.entries(world.placed).filter(([,pot])=>pot===j).reduce((sum,[i])=>sum+amount(+i),0)/100;
 return `<div class="allocation-world"><div class="money-notes" aria-label="Money available">${s.Items.map((item,i)=>world.placed[i]!=null?'':`<button class="money-note ${world.selected===i?'chosen':''}" data-money-note="${i}" aria-pressed="${world.selected===i}">${esc(item.Text)}</button>`).join('')}</div><div class="money-pots">${s.Allocations.map((pot,j)=>`<section class="money-pot"><h3>${spoken(pot.Label)}</h3><p class="pot-total">${total(j).toFixed(2)} <span>/ ${esc(pot.Amount)}</span></p>${s.SavingsGoal&&j===s.Allocations.length-1?`<p>Saving towards ${esc(s.SavingsGoal)}</p><div class="pot-progress"><div style="width:${Math.min(100,total(j)/Number(s.SavingsGoal)*100)}%"></div></div>`:''}<div class="placed-notes">${Object.entries(world.placed).filter(([,p])=>p===j).map(([i])=>`<button data-money-return="${i}" aria-label="Return ${esc(s.Items[i].Text)}">${esc(s.Items[i].Text)} ↩</button>`).join('')}</div><button data-pot="${j}" ${world.selected<0?'disabled':''}>Put money here</button><button class="sound" data-pot-listen="${j}" aria-label="Listen to ${esc(pot.Label)}">🔊</button></section>`).join('')}</div></div>`;
}
function bindAllocationWorld(s){document.querySelectorAll('[data-money-note]').forEach(b=>b.onclick=()=>{world.selected=world.selected===+b.dataset.moneyNote?-1:+b.dataset.moneyNote;renderWorld(s);});document.querySelectorAll('[data-money-return]').forEach(b=>b.onclick=()=>{delete world.placed[b.dataset.moneyReturn];renderWorld(s);});document.querySelectorAll('[data-pot]').forEach(b=>b.onclick=()=>{if(world.selected<0)return;world.placed[world.selected]=+b.dataset.pot;world.selected=-1;renderWorld(s);});document.querySelectorAll('[data-pot-listen]').forEach(b=>b.onclick=()=>playWorldAudio([prefix()+'_pot_'+id(+b.dataset.potListen)],b));document.getElementById('worldCheck').onclick=()=>{const totals=s.Allocations.map((_,j)=>Object.entries(world.placed).filter(([,p])=>p===j).reduce((sum,[i])=>sum+Math.round(Number(s.Items[i].Target)*100),0));good=Object.keys(world.placed).length===s.Items.length&&totals.every((n,j)=>n===Math.round(Number(s.Allocations[j].Amount)*100));feedback=good?s.CorrectFeedback:s.RetryFeedback;if(good)pass();renderWorld(s);showFeedback();};}
function practicalIntro(){
 journey();const variant=P.ExerciseIntro||'mission',goal=`<p id="heroGoal">${spoken(P.Goal)}</p>`,actions='<button class="primary" id="start">Start practising →</button><button id="listenGoal">🔊 Listen</button>',guideText={mission:'Try the skill in everyday situations. Take your time and collect skill tokens.',passport:'Practise the skill on a short journey. Collect tokens as you go.',studio:'Try, explore and practise. Use what you learn in your day.'}[variant];
 if(variant==='passport')game.innerHTML=`<section class="passport-intro"><div class="passport-heading"><img src="${photo(0)}" alt="${esc(P.Scenes[0].Alt)}"><div><span class="pill">Your skill journey</span><h2>Practise in everyday life</h2>${goal}</div></div><div class="passport-stamps" aria-hidden="true">${P.Stages.map((_,i)=>`<span>${i+1}</span>`).join('')}</div><p>${esc(guideText)}</p>${actions}</section>`;
 else if(variant==='studio')game.innerHTML=`<section class="studio-intro"><div><span class="pill">Try it for yourself</span><h2>Put the skill into action</h2>${goal}<p>${esc(guideText)}</p>${actions}</div><div class="intro-workbench">${P.Stages.slice(0,3).map((s,i)=>`<div><span>${i+1}</span><strong>${esc(s.Title)}</strong></div>`).join('')}</div></section>`;
 else game.innerHTML=`<section class="hero mission-intro"><img src="${photo(0)}" alt="${esc(P.Scenes[0].Alt)}"><div class="hero-copy"><span class="pill">Your mission</span><h2>Make this skill your own</h2>${goal}<p>${esc(guideText)}</p>${actions}</div></section>`;
 document.getElementById('start').onclick=()=>{started=true;reset();render();};document.getElementById('listenGoal').onclick=e=>toggleAudio(['activity_title','activity_goal',...(P.ExerciseIntro?['exercise_intro']:[])],[document.querySelector('.activity-heading'),document.getElementById('heroGoal'),game],e.currentTarget);
}
