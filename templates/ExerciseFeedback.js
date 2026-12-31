/* Finish the game sound before starting spoken feedback; cancellation invalidates callbacks. */
function playFeedbackAudio(correct,narrate=()=>{}){
 stopAudio();const version=audioVersion,source=P.FeedbackSounds?.[correct?'correct':'wrong'];
 if(!source){narrate();return;}
 const audio=new Audio(source);active=audio;let settled=false;
 const next=()=>{if(settled)return;settled=true;audio.onended=null;audio.onerror=null;if(version!==audioVersion)return;if(active===audio)active=null;narrate();};
 audio.onended=next;
 audio.onerror=()=>{audio.pause();next();};
 audio.play().catch(()=>{audio.pause();next();});
}
