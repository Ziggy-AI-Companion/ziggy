'use strict';
(() => {
 const panel=document.createElement('section');panel.className='card';panel.id='roomTestPanel';
 panel.innerHTML='<strong>Record a test clip</strong><p class="note">Monitoring runs continuously. Start test records a local video clip; End test saves it without stopping monitoring. Reply transcripts and timing are saved locally for up to two minutes afterward. No raw microphone audio is saved.</p><div class="controls"><button id="startRoomTest" disabled>Start test</button><button id="endRoomTest" disabled>End test</button><a id="savedRoomTest" hidden target="_blank" rel="noopener">Play saved clip</a></div><p id="roomTestStatus" class="note" role="status">Start video monitoring, then press Start test when you are ready.</p>';
 const video=document.querySelector('#video');video.closest('.screen').before(panel);
 const startButton=panel.querySelector('#startRoomTest'),endButton=panel.querySelector('#endRoomTest'),message=panel.querySelector('#roomTestStatus'),link=panel.querySelector('#savedRoomTest');
 let phase='idle',recorder=null,key=null,chain=Promise.resolve(),index=0,started=null,ended=null,error='',timer=null,events=[],frameCallback=null,eventTimer=null,track=null;
 const post=async(path,body,raw=false)=>{const res=await fetch(path,{method:'POST',headers:{'Content-Type':raw?'application/octet-stream':'application/json'},body:raw?body:JSON.stringify(body)});if(!res.ok)throw Error(await res.text());return res.json();};
 const ready=()=>video.srcObject?.getVideoTracks()[0]?.readyState==='live'&&video.readyState>=2&&document.querySelector('#videoToggle').textContent.startsWith('Stop');
 const addEvent=(kind,data={})=>events.push({kind,at:Date.now()/1000,...data});
 function flushEvents(){
  if(!key||!events.length)return;
  const list=events.splice(0);
  for(let i=0;i<list.length;i+=250){const part=list.slice(i,i+250);chain=chain.then(()=>post('/room-take/'+key+'/events',{events:part})).catch(fail);}
 }
 function frame(now,m){
  if(phase!=='recording')return;
  const row={media_time:m.mediaTime,presented_frames:m.presentedFrames,callback_ms:now};
  for(const [from,to] of [['captureTime','capture_ms'],['presentationTime','presentation_ms'],['expectedDisplayTime','expected_display_ms']])if(Number.isFinite(m[from]))row[to]=m[from];
  addEvent('camera_frame',row);frameCallback=video.requestVideoFrameCallback(frame);
 }
 function fail(ex){error=String(ex);message.textContent='Recording error: '+error;end();}
 function end(){
  if(phase!=='recording')return;
  phase='saving';ended=Date.now()/1000;clearTimeout(timer);clearInterval(eventTimer);
  if(frameCallback!==null&&video.cancelVideoFrameCallback)video.cancelVideoFrameCallback(frameCallback);
  frameCallback=null;addEvent('recorder_stopped');flushEvents();endButton.disabled=true;message.textContent='Saving your clip… Monitoring continues.';
  if(recorder.state!=='inactive')recorder.stop();
 }
 async function begin(){
  if(!['idle','saved','failed'].includes(phase)||!ready())return;
  phase='starting';startButton.disabled=true;endButton.disabled=true;link.hidden=true;key=null;index=0;started=null;ended=null;error='';events=[];chain=Promise.resolve();
  try{
   const mime=['video/webm;codecs=vp8','video/webm','video/mp4'].find(x=>window.MediaRecorder?.isTypeSupported(x));if(!mime)throw Error('Use Chrome with video recording support.');
   track=video.srcObject.getVideoTracks()[0];recorder=new MediaRecorder(new MediaStream([track]),{mimeType:mime,videoBitsPerSecond:2000000});
   const info=await post('/room-take',{mime,device:track.label});key=info.key;
   recorder.ondataavailable=e=>{
    if(!e.data.size)return;const part=index++;addEvent('video_chunk',{index:part,bytes:e.data.size,timecode_ms:e.timecode});
    chain=chain.then(()=>post('/room-take/'+key+'/chunk/'+part,e.data,true)).then(saved=>{if(phase==='recording')message.textContent='● RECORDING TEST · '+(saved.bytes/1048576).toFixed(1)+' MB saved · Press End test after the movement.';}).catch(fail);
   };
   recorder.onerror=e=>fail(e.error||'Camera recorder failed');
   recorder.onstop=async()=>{
    clearTimeout(timer);clearInterval(eventTimer);track.removeEventListener('ended',end);flushEvents();
    try{
     await chain;
     const saved=await post('/room-take/'+key+'/finish',{start:started,end:ended||Date.now()/1000,error});
     phase=saved.status==='saved'?'saved':'failed';
     if(phase==='saved'){link.href=saved.video;link.hidden=false;message.textContent='Clip saved. Monitoring continues. Say “I’m okay” if the app asks. Response timings continue for up to two minutes.';}
     else message.textContent='Recording incomplete: '+(error||'No video was saved');
    }catch(ex){phase='failed';message.textContent='Could not finish saving: '+ex;}
   };
   started=Date.now()/1000;recorder.start(1000);phase='recording';addEvent('recorder_started');
   if(video.requestVideoFrameCallback)frameCallback=video.requestVideoFrameCallback(frame);
   eventTimer=setInterval(flushEvents,1000);timer=setTimeout(end,info.limit*1000);track.addEventListener('ended',end,{once:true});
   endButton.disabled=false;message.textContent='● RECORDING TEST · Perform the controlled movement, then press End test. Maximum three minutes.';
  }catch(ex){
   phase='failed';error=String(ex);message.textContent='Recording did not start: '+error;
   if(key)try{await post('/room-take/'+key+'/finish',{start:started,end:Date.now()/1000,error});}catch{}
  }
 }
 startButton.onclick=begin;endButton.onclick=end;
 setInterval(()=>{
  startButton.disabled=!['idle','saved','failed'].includes(phase)||!ready();
  if(phase==='recording'&&!ready())end();
 },350);
 window.addEventListener('pagehide',()=>{if(phase==='recording')end();});
})();
