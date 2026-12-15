/* Editors for structured practical interactions; no learner JSON editing required. */
const originalInteractionEditor=interactionEditor;
interactionEditor=function(section,index,rise=false){
 const base=section+'.'+index,s=get(S.snap.project,base);
 if(rise||!['branch','browser','allocate'].includes(s.Type))return originalInteractionEditor(section,index,rise);
 let body='';
 if(s.Type==='branch'){
  body=selectField('Character portrait',base+'.Actor',['male','female'])+field('Character name',base+'.ActorName');
  function decisions(nodes,path){return (nodes||[]).map((node,n)=>`<fieldset class="card topspace"><legend>Decision ${n+1}</legend>${field('What the character says',path+'.'+n+'.Situation',{area:true,rows:2})}${field('Question',path+'.'+n+'.Text',{area:true,rows:2})}${(node.Choices||[]).map((choice,c)=>`<div class="callout"><label><input type="radio" name="node-${path}-${n}" data-world-correct="${path}.${n}.Choices" data-node="${n}" data-choice="${c}" ${choice.Correct?'checked':''}>Successful action</label>${field('Action',path+'.'+n+'.Choices.'+c+'.Text',{area:true,rows:2})}${field(choice.Correct?'Success explanation':'Retry hint',path+'.'+n+'.Choices.'+c+'.Feedback',{area:true,rows:2})}</div>`).join('')}</fieldset>`).join('');}
  body+='<h3>Lower Level path · at most three decisions</h3>'+decisions(s.Items,base+'.Items');
  if(s.UpperItems?.length)body+='<details class="topspace"><summary>Upper Level path</summary>'+decisions(s.UpperItems,base+'.UpperItems')+'</details>';
 }else if(s.Type==='browser'){
  body=`<label class="field">Pages to save and find<textarea data-list="${base}.Targets">${esc(s.Targets.join('\n'))}</textarea><small>Use the exact page titles below, one per line.</small></label>`+(s.Items||[]).map((item,n)=>field('Page '+(n+1)+' title',base+'.Items.'+n+'.Text')+field('Page content',base+'.Items.'+n+'.Target',{area:true,rows:2})).join('');
 }else{
  body=(s.Allocations||[]).map((pot,n)=>`<div class="grid2">${field('Pot '+(n+1)+' name',base+'.Allocations.'+n+'.Label')}${field('Required amount',base+'.Allocations.'+n+'.Amount')}</div>`).join('')+field('Eventual savings goal (optional)',base+'.SavingsGoal')+(s.Items||[]).map((item,n)=>`<div class="grid2">${field('Money note '+(n+1),base+'.Items.'+n+'.Text')}${field('Value',base+'.Items.'+n+'.Target')}</div>`).join('');
 }
 return `<div class="grid2">${field('Stage title',base+'.Title')}${selectField('Interaction',base+'.Type',['branch','browser','allocate','chat','scan','focus','device','pack','schedule','sort','sequence','match','build','route','adjust','budget'])}</div>${selectField('Practice focus',base+'.Basis',['concept','story','mixed'])}<label class="field">Story scenes for a memory reminder<input data-video-refs="${base}.StoryScenes" value="${esc((s.StoryScenes||[]).join(', '))}"></label>${field('Instruction',base+'.Instruction',{area:true,rows:2})}${field('Why this design fits',base+'.DesignNote',{area:true,rows:2})}${body}<div class="grid2 topspace">${field('Stage success feedback',base+'.CorrectFeedback',{area:true,rows:2})}${field('Stage retry hint',base+'.RetryFeedback',{area:true,rows:2})}</div>`;
};
document.addEventListener('change',event=>{
 const el=event.target;
 if(el.dataset.worldCorrect){const choices=get(S.snap.project,el.dataset.worldCorrect),node=+el.dataset.node;choices.forEach((choice,i)=>{choice.Correct=i===+el.dataset.choice;choice.Next=choice.Correct?node+2:node+1;});markDirty();renderKeepingFocus();}
 const match=/^Stages\.(\d+)\.Allocations\.(\d+)\.Label$/.exec(el.dataset.bind||'');
 if(match&&S.snap){S.snap.project.Stages[+match[1]].Targets[+match[2]]=el.value;markDirty();}
});
