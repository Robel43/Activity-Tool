/* Review proposals are separate from the main Activity until explicit approval. */
const originalReviewPage=reviewPage;
reviewPage=function(){
 const r=S.reviewDraft,pending=r.status==='Awaiting approval',draft=r.status==='Draft';
 const path='/project/'+r.pid+'/review/'+r.id+'/preview/';
 const approval=pending?`<section class="card review-approval"><h2>Review the proposed changes</h2><p>The main Activity is unchanged. Compare the text and preview the proposal before approving.</p><div class="row"><a class="button" href="${path}story/index.html" target="_blank" rel="noopener">Lower Level story ↗</a><a class="button" href="${path}story/index.html?level=upper" target="_blank" rel="noopener">Level 1 story ↗</a><a class="button" href="${path}exercise/index.html" target="_blank" rel="noopener">Exercise preview ↗</a></div><p class="help">Changed narration is generated after approval. Recordings play only when they match the proposed text.</p><div class="row">${button('Approve and apply','approveReview','check','primary',S.reviewBusy?'disabled':'')}${button('Request another correction','reviseReview','edit','',S.reviewBusy?'disabled':'')}${button('Reject proposal','rejectReview','close','',S.reviewBusy?'disabled':'')}</div></section>`:'';
 const status=`<section class="card review-status"><h2>${draft?'Ready to send':pending?'Awaiting your approval':r.status==='Approved'?'Changes applied':r.status==='Rejected'?'Proposal rejected':r.status==='No changes'?'No changes proposed':r.status==='Needs attention'?'Needs attention':'CLI '+esc(r.runner?.state||r.status)}</h2><p>${draft?'The CLI receives your instructions, screenshots and the current Activity.':pending?'Your main Activity stays separate until you approve.':r.status==='Approved'?'Check affected images and audio, then export again.':r.status==='Rejected'?'The main Activity was kept.':'This page retrieves the result automatically.'}</p>${r.error?`<div class="error-banner">${esc(r.error)}</div>`:''}${r.notes?`<div class="review-notes">${esc(r.notes)}</div>`:''}${r.status==='Needs attention'?`<a class="button" href="${reviewUrl(r.pid)}">Start a fresh review</a>`:''}</section>`;
 return originalReviewPage().replace(/<section class="card review-status">[\s\S]*?<\/section>/,status)
  .replace('Prepare correction in Codex','Send to Codex CLI')
  .replace('Review update','Preview & approve')
  .replace('> Codex</span>','> Codex CLI</span>')
  .replace('<div class="review-workspace">',approval+'<div class="review-workspace">')
  .replace('<h2>What changed</h2>','<h2>'+(pending?'Proposed changes':'Change comparison')+'</h2>');
};
async function decideReview(approve){
 const r=S.reviewDraft;S.reviewBusy=true;renderKeepingFocus();
 try{
  const next=await api('/api/projects/'+r.pid+'/reviews/'+r.id+'/'+(approve?'approve':'reject'),{revision:r.revision,proposalHash:r.proposalHash});
  if(S.view!=='review'||S.reviewDraft?.id!==r.id)return;
  S.reviewDraft=next;S.reviewHistory=await api('/api/projects/'+r.pid+'/reviews');
  if(approve){S.snap=await api('/api/projects/'+r.pid);S.base=cloneWorkspace(S.snap.project);}
  toast(approve?'Approved changes applied.':'Proposal rejected. Main Activity kept.');
 }finally{S.reviewBusy=false;renderKeepingFocus();}
}
const approveReview=()=>decideReview(true),rejectReview=()=>decideReview(false);
async function reviseReview(){
 const previous=S.reviewDraft;
 await openReview(previous.pid);
 S.reviewDraft.issues=previous.issues+'\n\nFurther correction: ';
 S.reviewDraft.areas=[...previous.areas];S.reviewDraft.redesign=previous.redesign;
 markReviewDirty();render();document.getElementById('reviewIssues').focus();
}
