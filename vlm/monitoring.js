'use strict';
const monitor = {
  enabled:false, starting:false, stopping:null, epoch:0, timer:null, stream:null, context:null, node:null, source:null,
  ring:null, gate:null, reviewQueue:new MonitorCore.ReviewQueue(), frames:new MonitorCore.TimedBuffer(30,120,24*1024*1024),
  events:new MonitorCore.TimedBuffer(300,80,64*1024), audioQueue:[], pendingQuestion:null,
  job:null, handled:null, submitting:false, cancelledJob:null,lastSafetyCapture:null,lastVisual:0,lastGrey:null,lastObserved:null,
  speaking:false, suppressUntil:0, captureCount:0, skipped:0, droppedAudio:0, visualCalls:0, audioCalls:0,
  resourceSamples:[], latestMemory:null, baselines:[], resourceBusy:false,
};
const monitorMessage=text=>$('monitorStatus').textContent=text;
const monitorNow=()=>Date.now()/1000;
const monitorBusy=phase=>['loading','running','transcribing','maintenance'].includes(phase);

// Manual monitoring and the unattended browser both run this path. Preview,
// a head movement or a loaded model alone is never a signal to speak.
function readyToGreet(wake,s){
  const review=safetyUI.data,latest=monitor.frames.items.at(-1);
  return monitor.wake===wake&&monitor.enabled&&!monitor.starting&&!monitor.stopping&&
    ReachyDevice.monitorId===wake.id&&ReachyDevice.headReady&&ReachyDevice.frameAge<5000&&
    stream?.active&&latest&&monitorNow()-latest.timestamp<5&&!monitor.reviewQueue.fault&&
    s.model&&s.models?.vision&&s.models?.conversation&&s.asr_ready&&['ready','running'].includes(s.phase)&&
    $('safetyEnabled').checked&&review?.enabled&&review.health==='active'&&
    review.last_assessment?.observed_through>=wake.started&&monitorNow()-review.last_review<15&&
    (!review.incident||review.incident.state==='resolved')&&!safetyUI.audioError&&
    conversationEnabled&&!audioPausedByVoice&&micNode&&micContext?.state==='running'&&
    micStream?.getAudioTracks().some(t=>t.readyState==='live'&&!t.muted)&&
    $('chatSpeak').checked&&$('robotSpeaker')?.value==='reachy'&&!s.speaking&&!playbackActive&&
    !chatJob&&!chatSpeech&&!monitor.pendingQuestion&&
    !careUI.session&&!careUI.reminders.some(r=>!r.spoken);
}
async function greetWhenReady(s){
  const wake=monitor.wake,now=performance.now();
  if(!wake||wake.busy||now<wake.next)return;
  if(wake.speech){
    const row=s.speech_records?.find(r=>r.id===wake.speech);
    if(row?.robot_playback_at||['completed','interrupted'].includes(row?.state)){
      monitor.wake=null;return;
    }
  }
  if(!readyToGreet(wake,s))return;
  if(wake.attempts>=3){
    monitor.wake=null;
    $('voiceStatus').textContent='The startup greeting could not play. Check the Reachy speaker.';
    return;
  }
  wake.busy=true;wake.next=now+300;
  try{
    const stats=await ReachyDevice.stats();
    if(!readyToGreet(wake,s))return;
    // A live track can be stalled. Require new packets even in a quiet room.
    const count=stats.audio?.packetsReceived,previous=wake.packets;
    wake.packets=stats.connected&&count>0?count:null;
    if(!previous||!(wake.packets>previous))return;
    const result=await api('reachy/ready',{monitor_id:wake.id});
    if(monitor.wake!==wake)return;
    if(result.done){monitor.wake=null;return;}
    if(result.speech_id){wake.speech=result.speech_id;wake.attempts++;}
  }catch(e){
    // Missing speaker or a transient connection failure must not stop safety polling.
    wake.attempts++;wake.next=performance.now()+5000;
    if(monitor.wake===wake)$('voiceStatus').textContent='Startup greeting unavailable. '+e.message;
  }finally{wake.busy=false;}
}
function eventRecord(kind,text,timestamp=monitorNow()){
  const trimmed=text.trim().slice(0,240);if(!trimmed)return;
  monitor.events.push({kind,text:trimmed,timestamp,bytes:trimmed.length*2+64});renderTimeline();
}
function renderTimeline(){
  monitor.events.prune(monitorNow());
  const entries=monitor.events.items.slice(-12).reverse();
  $('timeline').replaceChildren(...entries.map(event=>{const p=document.createElement('p');p.className='note';
    const b=document.createElement('b');b.textContent=new Date(event.timestamp*1000).toLocaleTimeString()+' · '+event.kind+' · ';
    p.append(b,document.createTextNode(event.text));return p;}));
}
function captureMonitorFrame(){
  const fixed=typeof Companion!=='undefined'?Companion.fixedVideo:null;
  const v=fixed?Companion.safetyView():(typeof ReachyDevice!=='undefined'?ReachyDevice.cameraImage($('video')):$('video'));
  const width=v?.videoWidth||v?.displayWidth,height=v?.videoHeight||v?.displayHeight;
  if((!stream&&!fixed)||!width||!height)return;
  const t=monitorNow(),edge=960,scale=Math.min(1,edge/Math.max(width,height));
  const c=document.createElement('canvas');c.width=Math.round(width*scale);c.height=Math.round(height*scale);
  c.getContext('2d').drawImage(v,0,0,c.width,c.height);
  const frame=c.toDataURL('image/jpeg',.72),grey=motionFrame(v);
  if(typeof diagnosticCapture==='function')diagnosticCapture(frame,t);
  let motion=Infinity;if(monitor.lastGrey){motion=0;for(let i=0;i<grey.length;i++)motion+=Math.abs(grey[i]-monitor.lastGrey[i]);motion/=grey.length;}
  monitor.lastGrey=grey;
  monitor.frames.seconds=bounded('retention',15,60,30);
  const captured={frame,camera_view:fixed?'fixed':(typeof ReachyDevice!=='undefined'?ReachyDevice.view:'front'),timestamp:t,bytes:frame.length*2,grey,motion};
  monitor.frames.push(captured);
  // Keep denser preview samples; the safety observer consumes a 2 Hz selection.
  if($('safetyEnabled').checked&&(monitor.lastSafetyCapture===null||t-monitor.lastSafetyCapture>=.5)){
    monitor.reviewQueue.push(captured);monitor.lastSafetyCapture=t;
  }
  monitor.captureCount++;
}
function captureHiddenCameraFrame(isFixed){
  if(!document.hidden||!monitor.enabled)return;
  const usingFixed=typeof Companion!=='undefined'&&!!Companion.fixedVideo;
  if(usingFixed!==isFixed)return;
  const last=monitor.frames.items.at(-1)?.timestamp;
  if(last!==undefined&&monitorNow()-last<.25)return;
  try{captureMonitorFrame();}catch(e){monitorMessage(e.message);}
}
function renderMonitorCounts(){
  $('monitorCounts').textContent=`Frames retained ${monitor.frames.items.length} · observations ${monitor.events.items.length} · visual calls ${monitor.visualCalls} · speech calls ${monitor.audioCalls} · audio queue ${monitor.audioQueue.length}/2 · dropped speech segments ${monitor.droppedAudio}`;
}
async function startMonitorAudio(epoch){
  const selected=$('microphone').value;
  const streamAudio=await getAppMedia({video:false,audio:{...(selected?{deviceId:{exact:selected}}:{}),echoCancellation:true,noiseSuppression:true,autoGainControl:true,channelCount:1}});
  if(epoch!==monitor.epoch){streamAudio.getTracks().forEach(t=>t.stop());return;}
  monitor.stream=streamAudio;
  const track=streamAudio.getAudioTracks()[0],settings=track.getSettings();
  const devices=await appMediaDevices('audioinput');
  $('microphone').replaceChildren(...devices.map(d=>new Option(d.label||'Microphone',d.deviceId)));$('microphone').value=settings.deviceId||'reachy';
  monitor.context=new AudioContext({sampleRate:16000});await monitor.context.resume();
  await monitor.context.audioWorklet.addModule('/mic-worklet.js');
  if(epoch!==monitor.epoch)return;
  const rate=monitor.context.sampleRate;
  monitor.ring=new MonitorCore.FloatRing(Math.ceil(rate*bounded('retention',15,60,30)));
  monitor.gate=new MonitorCore.SpeechGate(rate,bounded('vadThreshold',.003,.1,.018));
  monitor.source=monitor.context.createMediaStreamSource(streamAudio);
  monitor.node=new AudioWorkletNode(monitor.context,'mic-capture');
  monitor.node.port.onmessage=e=>{
    if(!monitor.enabled||epoch!==monitor.epoch)return;
    const chunk=e.data;monitor.ring.push(chunk);
    monitor.gate.threshold=bounded('vadThreshold',.003,.1,.018);
    const {level,clip}=monitor.gate.feed(chunk,monitor.speaking||performance.now()<monitor.suppressUntil);
    $('micLevel').value=Math.min(1,level*5);
    if(clip){if(monitor.audioQueue.length===2){monitor.audioQueue.shift();monitor.droppedAudio++;}
      monitor.audioQueue.push({samples:clip,rate,timestamp:monitorNow()});}
  };
  monitor.source.connect(monitor.node);monitor.node.connect(monitor.context.destination);
  track.onended=()=>{if(monitor.enabled)stopMonitoring().catch(e=>monitorMessage(e.message));};
}
async function startMonitoring(){
  if(monitor.enabled||monitor.starting||monitor.stopping)return;
  if(typeof Companion!=='undefined'&&Companion.busy){monitorMessage('Finish the room task before starting video monitoring.');return;}
  if(isBusy()||isMicActive()){monitorMessage('Finish or stop the current operation first.');return;}
  monitor.starting=true;$('videoToggle').disabled=true;const epoch=++monitor.epoch;
  try{
    const s=await api('status');if(!s.model){monitorMessage('Load a VLM before starting monitoring.');return;}
    if(epoch!==monitor.epoch)return;
    stopLoop();
    const reachy=await ReachyDevice.settings;
    if(epoch!==monitor.epoch)return;
    if(reachy.enabled){
      await Companion.stopFollowing();
      monitorMessage('Waking Reachy and centering its head…');
      await ReachyDevice.raiseForMonitoring(reason=>{
        stopMonitoring().then(()=>monitorMessage(reason)).catch(e=>monitorMessage(e.message));
      },true);
    }
    if(epoch!==monitor.epoch)return;
    if(!stream)await startCamera($('camera').value||undefined);
    if(!stream)throw Error(reachy.enabled?'Reachy woke up, but its camera could not connect. Check the wired connection to the Mac Studio.':'Camera access is required.');
    if(epoch!==monitor.epoch)return;
    if(reachy.enabled)await Companion.safetyCamera();
    if(epoch!==monitor.epoch)return;
    await stopConversationPlayback();
    if(!stream?.active)throw Error('Camera disconnected during monitoring startup.');
    monitor.wake=reachy.enabled&&ReachyDevice.monitorId?
      {id:ReachyDevice.monitorId,started:monitorNow(),next:0,attempts:0}:null;
    monitor.frames.clear();monitor.reviewQueue.reset();monitor.lastSafetyCapture=null;monitor.events.clear();monitor.audioQueue=[];monitor.job=null;monitor.lastGrey=null;monitor.lastObserved=null;monitor.lastVisual=0;
    $('latestObservation').textContent='Waiting for the first description…';$('observationStatus').textContent='Analyzing sampled video frames.';monitor.visualCalls=0;monitor.audioCalls=0;monitor.droppedAudio=0;monitor.enabled=true;
    if($('monitorMode').value!=='video')await startMonitorAudio(epoch);
    if(epoch!==monitor.epoch)return;
    $('includeCamera').checked=true;
    monitor.timer=setInterval(()=>{if(!monitor.enabled)return;try{
      if(typeof Companion!=='undefined')Companion.ensureFollowing?.();
      // The interval already schedules capture. A second 250 ms threshold
      // skips early/jittered ticks and can leave a short fall undersampled.
      const incoming=typeof Companion!=='undefined'&&Companion.fixedVideo?Companion.fixedFrameSource:
        (typeof ReachyDevice!=='undefined'?ReachyDevice.cameraFrameSource:null);
      if(!document.hidden||!incoming?.frame||performance.now()-incoming.arrived>1000)captureMonitorFrame();
      monitor.frames.prune(monitorNow());monitor.events.prune(monitorNow());renderMonitorCounts();
    }catch(e){monitorMessage(e.message);}},250);
    captureMonitorFrame();
    $('monitorStart').disabled=true;$('monitorStop').disabled=false;$('monitorMode').disabled=true;$('retention').disabled=true;
    $('videoToggle').textContent='Stop video monitoring';
    monitorMessage('Video monitoring is on. Start audio conversation whenever you want to ask a question.');
    eventRecord('visual','Monitoring started; observations are sampled and may miss events.');
    if(reachy.enabled)await Companion.beginListening();
  }catch(e){if(epoch===monitor.epoch){await stopMonitoring();monitorMessage(e.message);}}
  finally{monitor.starting=false;if(!monitor.stopping)$('videoToggle').disabled=false;}
}
function stopMonitoring(){
  if(monitor.stopping)return monitor.stopping;
  const finish=async()=>{
    $('videoToggle').disabled=true;$('monitorStart').disabled=true;$('monitorStop').disabled=true;
    try{await stopMonitoringCapture();}
    finally{
      try{await ReachyDevice.restAfterMonitoring();}
      finally{$('videoToggle').disabled=false;$('monitorStart').disabled=false;monitor.stopping=null;}
    }
  };
  monitor.stopping=finish();
  return monitor.stopping;
}
async function stopMonitoringCapture(){
  monitor.wake=null;
  if(typeof Companion!=='undefined'){Companion.cancel();Companion.releaseFixed();}
  const closeVoice=typeof Companion!=='undefined'?Companion.endListening():Promise.resolve();
  monitor.enabled=false;monitor.starting=false;monitor.epoch++;clearInterval(monitor.timer);monitor.timer=null;
  monitor.pendingQuestion=null;monitor.audioQueue=[];
  if(monitor.node){monitor.node.port.onmessage=null;monitor.node.disconnect();}monitor.source?.disconnect();
  monitor.stream?.getTracks().forEach(t=>t.stop());monitor.stream=null;monitor.node=null;monitor.source=null;
  const context=monitor.context;monitor.context=null;if(context&&context.state!=='closed')await context.close();
  monitor.ring=null;monitor.gate=null;monitor.frames.clear();monitor.reviewQueue.reset();monitor.lastGrey=null;monitor.lastObserved=null;$('micLevel').value=0;
  stopCamera();$('includeCamera').checked=false;if(monitor.job?.kind==='visual'&&!voicePending&&!chatJob)await cancelConversationWork(monitor.job.id);monitor.job=null;
  $('videoToggle').textContent='Start video monitoring';
  $('monitorStop').disabled=true;$('monitorMode').disabled=false;$('retention').disabled=false;
  await closeVoice;
  monitorMessage('Video monitoring stopped. AI models remain loaded.');$('observationStatus').textContent='Monitoring stopped. Last description retained.';renderMonitorCounts();
}
function queueMonitorQuestion(prompt,spoken=false,acknowledge=true){
  if(!monitor.enabled)return;
  monitor.pendingQuestion={prompt:prompt.slice(0,1000),spoken,acknowledge,epoch:monitor.epoch,voiceEpoch,locale:responseLocale(prompt)};
  const prior=chatJob||monitor.job?.id;
  resetChatSpeech();discardVoiceReply=true;
  if(chatJob)ignoredJobs.add(chatJob);chatJob=null;chatPending=null;
  monitor.audioQueue=[];monitor.gate?.reset();
  chatStatus('Question prioritized. Waiting for the current model operation to stop…');
  monitor.suppressUntil=performance.now()+350;
  monitor.cancelPromise=(typeof safetyUI!=='undefined'&&safetyUI.reviewJob?stopConversationPlayback():cancelConversationWork(prior)).catch(e=>chatStatus(e.message));
}
async function resampleClip(clip){
  if(clip.rate===16000)return clip.samples;
  const n=Math.floor(clip.samples.length*16000/clip.rate),offline=new OfflineAudioContext(1,n,16000);
  const source=offline.createBufferSource();source.buffer=offline.createBuffer(1,clip.samples.length,clip.rate);
  source.buffer.copyToChannel(clip.samples,0);source.connect(offline.destination);source.start();
  return (await offline.startRendering()).getChannelData(0);
}
async function observeMonitoring(s,consumeOnly=false){
  if(monitor.speaking&&!s.speaking)monitor.suppressUntil=performance.now()+450;
  monitor.speaking=!!s.speaking;
  if(!monitor.enabled)return;
  if(!stream){await stopMonitoring();monitorMessage('Camera disconnected; monitoring stopped.');return;}
  if(monitor.job&&s.job===monitor.job.id&&monitor.handled!==s.job){
    if(monitor.job.kind==='visual'&&s.result?.text&&!s.result.metrics?.cancelled){$('latestObservation').textContent=s.result.text;$('observationStatus').textContent=s.phase==='ready'?'Updated '+new Date().toLocaleTimeString():'Describing the scene…';}
    if(s.phase==='error'){monitor.handled=s.job;monitorMessage(s.error);monitor.job=null;return;}
    if(s.phase==='ready'){
      const task=monitor.job;monitor.job=null;monitor.handled=s.job;
      if(task.epoch!==monitor.epoch)return;
      if(task.kind==='visual'&&s.result?.text&&!s.result.metrics?.cancelled){
        if(s.result.history_saved===false)$('historyStatus').textContent='History could not be saved. Check local disk access.';
        monitor.lastObserved=task.frame;eventRecord('visual',s.result.text,task.timestamp);$('latestObservation').textContent=s.result.text;
        if($('autoSpeak').checked&&!voicePending&&!isMicActive())await speak(s.result.text);
      }else if(task.kind==='audio'&&s.result?.transcript&&!s.result.cancelled){
        if(useReachyVoice()){acceptReachySpeech(s.result).catch(e=>chatStatus(e.message));return;}
        eventRecord('speech',s.result.transcript,task.timestamp);
        if($('monitorMode').value==='converse')queueMonitorQuestion(s.result.transcript);
      }
    }
  }
  if(consumeOnly){
    if(monitor.wake)void greetWhenReady(s);
    return;
  }
  // New noise or echo can open the detector before the accepted question
  // gets here. Only a completed, already-transcribed turn bypasses this gate.
  if(voicePending||(isMicActive()&&!monitor.pendingQuestion?.spoken)||chatSpeech||chatJob)return;
  if(monitor.submitting||localBusy||monitorBusy(s.phase)||!s.model||s.speaking)return;
  monitor.submitting=true;const epoch=monitor.epoch;
  try{
    if(monitor.pendingQuestion){
      const pending=monitor.pendingQuestion;monitor.pendingQuestion=null;if(monitor.cancelPromise){await monitor.cancelPromise;monitor.cancelPromise=null;}
      if(pending.epoch===epoch&&pending.voiceEpoch===voiceEpoch){await submitChat(pending.prompt,{locale:pending.locale,spoken:pending.spoken,acknowledge:pending.acknowledge});monitorMessage('Answering your question; media capture continues.');}
      return;
    }
    // A bounded audio queue wins over periodic visual inference. Old clips expire.
    while(monitor.audioQueue.length&&monitorNow()-monitor.audioQueue[0].timestamp>20){monitor.audioQueue.shift();monitor.droppedAudio++;}
    if(monitor.audioQueue.length){
      const clip=monitor.audioQueue.shift(),samples=await resampleClip(clip);
      if(epoch!==monitor.epoch||monitor.pendingQuestion)return;
      localBusy=true;
      const d=await api('transcribe',{audio:encodeWav(samples),language:$('inputLanguage').value,background:true});
      monitor.job={id:d.job,kind:'audio',timestamp:clip.timestamp,epoch};monitor.audioCalls++;phase='transcribing';return;
    }
    // Safety's shared observer now supplies visual memory; avoid duplicate Cosmos passes.
    if($('safetyEnabled').checked)return;
    const t=performance.now();
    if(t-monitor.lastVisual<bounded('monitorInterval',2,30,4)*1000)return;
    const latest=monitor.frames.items.at(-1);if(!latest||monitorNow()-latest.timestamp>3)return;
    if($('mode').value==='motion'&&latest.motion<bounded('threshold',1,50,6)&&t-monitor.lastVisual<15000){monitor.skipped++;return;}
    localBusy=true;
    // Dense short sequence, independent of whole-image motion thresholds.
    const recent=monitor.frames.items.filter(f=>latest.timestamp-f.timestamp<=4);
    const count=Math.min(8,recent.length);
    const chosen=count>1?Array.from({length:count},(_,n)=>recent[Math.round(n*(recent.length-1)/(count-1))]):[latest];
    const media=chosen.length>1?{frames:chosen.map(f=>({frame:f.frame,captured_at:f.timestamp}))}:{frame:latest.frame};
    const d=await api('analyze',{...media,prompt:'Record visible actions and changes across this sequence FIRST, then latest portable-object locations. Distinguish holding, release, airborne movement, catching and placement only when visible. Do not inventory furniture.',
      locale:'en_US',captured_at:latest.timestamp,max_tokens:160,mode:$('mode').value,background:true,frame_age_ms:(monitorNow()-latest.timestamp)*1000});
    monitor.job={id:d.job,kind:'visual',timestamp:latest.timestamp,frame:latest,epoch};monitor.lastVisual=t;monitor.lastGrey=latest.grey;monitor.visualCalls++;phase='running';$('observationStatus').textContent='Analyzing the next video sample…';
  }catch(e){monitorMessage(e.message);}
  finally{localBusy=false;monitor.submitting=false;renderMonitorCounts();}
}
function browserMemory(){
  const pttBytes=(sessionCapture?.bytes||0)+(sessionClip?.byteLength||0);
  const audioQueue=monitor.audioQueue.reduce((sum,c)=>sum+c.samples.byteLength,0)+pttBytes;
  const history=conversationHistory.reduce((sum,t)=>sum+t.content.length*2,0);
  const detached=monitor.lastObserved&&!monitor.frames.items.includes(monitor.lastObserved)?monitor.lastObserved.bytes+monitor.lastObserved.grey.byteLength:0;
  const jpeg=monitor.frames.bytes+detached+monitor.reviewQueue.bytes,grey=monitor.frames.items.reduce((sum,f)=>sum+f.grey.byteLength,0);
  return {video_payload_bytes:jpeg+grey,audio_ring_bytes:monitor.ring?.bytes||0,
    speech_queue_bytes:audioQueue+(monitor.gate?.bytes||0),context_text_bytes:monitor.events.bytes+history,
    js_heap_bytes:performance.memory?.usedJSHeapSize??null,
    buffer_payload_bytes:jpeg+grey+(monitor.ring?.bytes||0)+audioQueue+(monitor.gate?.bytes||0)+monitor.events.bytes+history};
}
const gib=n=>n==null?'—':(n/1024**3).toFixed(2)+' GiB';
const mib=n=>n==null?'—':(n/1024**2).toFixed(2)+' MiB';
function memoryPlot(){
  const data=monitor.resourceSamples.slice(-150),svg=$('memoryChart');svg.replaceChildren();if(data.length<2)return;
  const values=data.flatMap(d=>[d.python_rss_bytes,d.mlx_active_bytes]).filter(n=>n!=null),max=Math.max(1,...values)*1.1;
  for(const [key,color] of [['python_rss_bytes','#226646'],['mlx_active_bytes','#8061ad']]){
    const points=data.map((d,i)=>d[key]==null?null:`${10+i*580/(data.length-1)},${110-d[key]*100/max}`).filter(Boolean).join(' ');
    const line=document.createElementNS('http://www.w3.org/2000/svg','polyline');line.setAttribute('fill','none');line.setAttribute('stroke',color);line.setAttribute('stroke-width','2');line.setAttribute('points',points);svg.append(line);
  }
  $('chartScale').textContent=`Top: ${gib(max)} · last ${data.length*2} seconds · green Python RSS / purple MLX active`;
}
async function refreshHistoryStatus(){
  try{const h=await api('history');$('historyStatus').textContent=`24-hour local text history · ${h.count} descriptions · ${(h.disk_bytes/1024/1024).toFixed(2)} MiB on disk. Images remain in RAM for ${$('retention').value} seconds.`;}catch(e){$('historyStatus').textContent='History: '+e.message;}
}
action('clearHistory',async()=>{await api('history/clear',{});monitor.events.clear();renderTimeline();await refreshHistoryStatus();});
async function sampleMemory(){
  if(monitor.resourceBusy)return;monitor.resourceBusy=true;
  try{
    const sample=await api('resources'),buffers=browserMemory();
    const row={time:sample.time,stage:$('experimentStage').value,python_rss_bytes:sample.python_rss_bytes,
      mlx_active_bytes:sample.mlx.active_bytes,mlx_cache_bytes:sample.mlx.cache_bytes,mlx_operation_peak_bytes:sample.mlx.operation_peak_bytes,
      mac_available_bytes:sample.mac_available_bytes,mac_swap_used_bytes:sample.mac_swap_used_bytes,
      asr_loaded:sample.mlx.asr_loaded,monitoring:monitor.enabled,...buffers};
    monitor.latestMemory=row;monitor.resourceSamples.push(row);if(monitor.resourceSamples.length>900)monitor.resourceSamples.shift();
    $('pythonMemory').textContent=gib(row.python_rss_bytes);$('mlxMemory').textContent=gib(row.mlx_active_bytes);
    $('mlxCache').textContent=gib(row.mlx_cache_bytes);$('mlxPeak').textContent=gib(row.mlx_operation_peak_bytes);
    $('macAvailable').textContent=gib(row.mac_available_bytes);$('macSwap').textContent=gib(row.mac_swap_used_bytes);
    $('browserBuffers').textContent=mib(row.buffer_payload_bytes);
    $('bufferDetail').textContent=`Video payload ${mib(row.video_payload_bytes)} · audio ring ${mib(row.audio_ring_bytes)} · speech queue/segment ${mib(row.speech_queue_bytes)} · text ${mib(row.context_text_bytes)}. Chrome-reported JS heap: ${mib(row.js_heap_bytes)}.`;
    const age=sample.mlx.sampled_at?Math.max(0,sample.time-sample.mlx.sampled_at).toFixed(1):null;
    $('resourceStatus').textContent=`ASR resident: ${row.asr_loaded?'yes':'not yet loaded / released'} · MLX snapshot ${age===null?'unavailable until first GPU operation':age+' s ago'} · ${monitor.resourceSamples.length}/900 numeric samples in tab memory.`;
    memoryPlot();renderBaselines();
  }catch(e){$('resourceStatus').textContent='Memory dashboard: '+e.message;}
  finally{monitor.resourceBusy=false;}
}
function renderBaselines(){
  const rows=monitor.baselines.map(b=>{const tr=document.createElement('tr');
    for(const text of [b.stage,gib(b.python_rss_bytes),gib(b.mlx_active_bytes),mib(b.buffer_payload_bytes)]){const td=document.createElement('td');td.textContent=text;tr.append(td);}return tr;});
  $('baselineRows').replaceChildren(...rows);
  const base=monitor.baselines[0],now=monitor.latestMemory;
  $('memoryDelta').textContent=base&&now?`Change from first snapshot: Python RSS ${(now.python_rss_bytes==null||base.python_rss_bytes==null?'—':gib(now.python_rss_bytes-base.python_rss_bytes))} · MLX active ${now.mlx_active_bytes==null||base.mlx_active_bytes==null?'—':gib(now.mlx_active_bytes-base.mlx_active_bytes)} · browser buffers ${mib(now.buffer_payload_bytes-base.buffer_payload_bytes)}.`:'Capture a baseline before starting monitoring.';
}
action('videoToggle',()=>monitor.enabled?stopMonitoring():startMonitoring());
action('monitorStart',startMonitoring);action('monitorStop',stopMonitoring);
action('captureBaseline',async()=>{await sampleMemory();if(monitor.latestMemory){monitor.baselines.push({...monitor.latestMemory});if(monitor.baselines.length>6)monitor.baselines.shift();renderBaselines();}});
action('releaseAsr',async()=>{if(monitor.enabled||isBusy()||micStream){$('resourceStatus').textContent='Stop monitoring, microphone capture and inference before releasing ASR.';return;}await api('unload-asr',{});phase='maintenance';});
action('exportMemory',()=>{if(!monitor.resourceSamples.length)return;const rows=monitor.resourceSamples,keys=Object.keys(rows[0]);
  const csv=[keys.join(','),...rows.map(row=>keys.map(k=>JSON.stringify(row[k]??'')).join(','))].join('\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv'})),a=document.createElement('a');a.href=url;a.download='vlm-memory-experiment.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
window.addEventListener('pagehide',()=>{monitor.enabled=false;monitor.epoch++;clearInterval(monitor.timer);monitor.stream?.getTracks().forEach(t=>t.stop());monitor.context?.close();monitor.frames.clear();monitor.reviewQueue.reset();monitor.lastSafetyCapture=null;monitor.events.clear();monitor.audioQueue=[];monitor.ring=null;});
refreshHistoryStatus();setInterval(refreshHistoryStatus,60000);
sampleMemory();setInterval(sampleMemory,2000);
