// Run with the real UI sources in a JavaScript runtime; media and API are simulated.
globalThis.runUIFlowTests = async function(sources) {
  const harness = `
  let checks=0;const assert=(ok,msg)=>{checks++;if(!ok)throw Error(msg);};
  const elements=new Map();
  function element(id){if(!elements.has(id))elements.set(id,{id,value:'',checked:false,hidden:false,disabled:false,textContent:'',children:[],style:{},dataset:{},selectedOptions:[{dataset:{locale:'en_US'}}],
    classList:{add(){},remove(){},toggle(){}},append(...nodes){this.children.push(...nodes)},replaceChildren(...nodes){this.children=nodes},scrollIntoView(){},getContext(){return {drawImage(){},getImageData(){return {data:new Uint8Array(57600)}}}},getTracks(){return []}});return elements.get(id);}
  const document={getElementById:element,createElement:()=>element('node'+Math.random()),createTextNode:t=>({textContent:t}),createElementNS:()=>({setAttribute(){}})};
  const window={addEventListener(){}};
  const setTimeout=()=>1,clearTimeout=()=>{},setInterval=()=>1,clearInterval=()=>{};
  let clock=10000;const performance={now:()=>clock};
  const fakeTrack={label:'Simulated mic',getSettings:()=>({deviceId:'test'}),stop(){}};
  const navigator={mediaDevices:{getUserMedia:async()=>({getAudioTracks:()=>[fakeTrack],getTracks:()=>[fakeTrack]}),enumerateDevices:async()=>[{kind:'audioinput',label:'Simulated mic',deviceId:'test'}]}};
  const getAppMedia=constraints=>navigator.mediaDevices.getUserMedia(constraints);
  const appMediaDevices=async kind=>(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind===kind);
  const Option=function(label,value){return {label,value,dataset:{}}};
  class AudioContext{constructor(){this.sampleRate=48000;this.state='running';this.audioWorklet={addModule:async()=>{}};this.destination={};}async resume(){}async close(){this.state='closed'}createMediaStreamSource(){return {connect(){},disconnect(){}}}}
  class AudioWorkletNode{constructor(){this.port={onmessage:null}}connect(){}disconnect(){}}
  class OfflineAudioContext{constructor(c,n,r){this.n=n;this.destination={}}createBufferSource(){return {connect(){},start(){}}}createBuffer(){return {copyToChannel(){}}}async startRendering(){return {getChannelData:()=>new Float32Array(this.n)}}}
  const btoa=()=> 'simulated-wav';
  `;
  const ui=sources.ui.replace(/api\('voices'\)[\s\S]*?window.addEventListener/, 'window.addEventListener').replace(/api\('models'\)[\s\S]*$/, '').replace(/poll\(\);\s*$/, '');
  const monitoring=sources.monitoring.replace(/refreshHistoryStatus\(\);setInterval\(refreshHistoryStatus,60000\);/, '').replace(/sampleMemory\(\);setInterval\(sampleMemory,2000\);\s*$/, '');
  const tests=`
  const calls=[];let job=100;
  api=async(path,body)=>{calls.push({path,body});if(path==='status')return {phase:'ready',model:'simulated-model'};return {job:++job}};
  $('inputLanguage').value='auto';$('responseLanguage').value='auto';$('voice').value='auto';$('resolution').value='960';$('monitorMode').value='video';$('contextFrames').value='1';$('monitorInterval').value='4';$('retention').value='30';$('autoSend').checked=true;$('chatSpeak').checked=true;$('endPause').value='.9';$('vadThreshold').value='.018';$('bargeThreshold').value='1.7';
  assert(responseLocale('नमस्ते')==='hi_IN','Hindi script must route response language');
  inputDetected='es';assert(responseLocale('Hola')==='es_ES','Detected Spanish must route response language');
  $('responseLanguage').value='fr_FR';assert(responseLocale('नमस्ते')==='fr_FR','Explicit response language must override detection');$('responseLanguage').value='auto';
  $('voice').value='manual';$('voice').selectedOptions[0].dataset.locale='hi_IN';assert(responseLocale('Hello')==='es_ES','Manual playback voice must not pin response language');$('voice').value='auto';inputDetected='en';
  stream={getTracks:()=>[]};monitor.enabled=true;monitor.epoch=1;
  monitor.job={id:90,kind:'visual',epoch:1,timestamp:Date.now()/1000};phase='running';
  await observeMonitoring({job:90,phase:'running',model:'simulated-model',result:{text:'A simulated chair is visible.',background:true}});
  assert($('latestObservation').textContent==='A simulated chair is visible.','Background description stays visible');
  await startRecording();assert(!!micStream&&conversationEnabled,'Session must keep a real capture handle');
  const node=micNode,quiet=new Float32Array(4800),talk=new Float32Array(4800).fill(.1);
  for(let i=0;i<1000;i++)node.port.onmessage({data:quiet});
  assert(conversationEnabled&&micStream&&sessionCapture.bytes<micRate*4,'Long idle wait must stay on with bounded pre-roll');
  assert(!calls.some(c=>c.path==='transcribe'),'Silence must not submit recognition');
  node.port.onmessage({data:talk});node.port.onmessage({data:talk});
  assert(calls.some(c=>c.path==='cancel'),'Confirmed user speech must interrupt current work');
  assert(isMicActive()&&voicePending,'User speech must reserve worker priority');
  for(let i=0;i<5;i++)node.port.onmessage({data:talk});
  for(let i=0;i<5;i++)node.port.onmessage({data:quiet});
  assert(!calls.some(c=>c.path==='transcribe'),'Short pause must not submit');
  for(let i=0;i<5;i++)node.port.onmessage({data:quiet});await finishPromise;
  assert(micStream!==null,'Mic must remain open after endpoint for interruptions');
  assert(calls.filter(c=>c.path==='transcribe').length===1,'Pause must submit once');
  phase='ready';const speechJob=asrJob;
  observeConversation({job:speechJob,phase:'ready',result:{transcript:'मुझे कमरे के बारे में बताओ',language:'hi',asr_seconds:.2}});
  assert(inputDetected==='hi','ASR language metadata must reach routing');
  await observeMonitoring({job:speechJob,phase:'ready',model:'simulated-model',result:{transcript:'मुझे कमरे के बारे में बताओ',language:'hi',asr_seconds:.2}});
  assert(calls.some(c=>c.path==='analyze'&&c.body.locale==='hi_IN'),'Question must request a Hindi reply automatically');
  const replyJob=chatJob;
  await updateChatSpeech({job:replyJob,phase:'running',speaking:false,result:{text:'यह कमरे में दिखाई देने वाली एक कुर्सी है। और'}});
  assert(calls.filter(c=>c.path==='speak').length===1,'Completed sentence must stream');
  const spoken=calls.find(c=>c.path==='speak');assert(spoken.body.locale==='hi_IN'&&spoken.body.voice==='auto','TTS must receive automatic Hindi routing');
  await maybeResumeConversation({speaking:true,phase:'running'});
  assert(micStream!==null,'Mic must stay open during playback');
  const before=calls.filter(c=>c.path==='cancel').length;
  node.port.onmessage({data:talk});
  assert(calls.filter(c=>c.path==='cancel').length===before,'Brief click must not interrupt playback');
  node.port.onmessage({data:talk});
  assert(calls.filter(c=>c.path==='cancel').length===before+1,'Sustained user speech must stop playback promptly');
  assert(chatSpeech===null&&chatJob===null,'Interruption must discard queued speech and pending reply');
  await updateChatSpeech({job:replyJob,phase:'ready',speaking:false,result:{text:'Old response must stay stopped.',metrics:{}}});
  assert(calls.filter(c=>c.path==='speak').length===1,'Stale final reply must never restart speech');
  for(let i=0;i<4;i++)node.port.onmessage({data:talk});
  for(let i=0;i<10;i++)node.port.onmessage({data:quiet});await finishPromise;
  assert(calls.filter(c=>c.path==='transcribe').length===2,'Interrupted new utterance must be retained and transcribed');
  phase='ready';const englishAsr=asrJob;
  observeConversation({job:englishAsr,phase:'ready',result:{transcript:'Can you explain that in English?',language:'en',asr_seconds:.1}});
  await observeMonitoring({job:englishAsr,phase:'ready',model:'simulated-model'});
  assert(calls.filter(c=>c.path==='analyze').at(-1).body.locale==='en_US','English after Hindi must submit English locale');
  assert(chatSpeech.locale==='en_US','Queued reply must snapshot current English locale');
  clock+=1000;await updateChatSpeech({job:chatJob,phase:'running',speaking:false,result:{text:'I can explain this clearly in English. More'}});
  assert(calls.filter(c=>c.path==='speak').at(-1).body.locale==='en_US','English reply after Hindi must request an English voice');
  setTurnLanguage({transcript:'A fresh English question without old server metadata'});
  assert(inputDetected===null&&responseLocale('English')==='en_US','Missing metadata must not inherit Hindi from another turn');
  setTurnLanguage({transcript:'फिर से हिंदी में बताइए',language:'hi'});
  assert(responseLocale('फिर से हिंदी में बताइए')==='hi_IN','Switching back to Hindi must work in the same session');
  await $('talk').onclick();assert(!conversationEnabled&&!micStream,'Stop must release continuous capture');
  assert(monitor.enabled,'Stopping conversation must leave video enabled');
  const originalApi=api;let inject=true;
  api=async(path,body)=>{if(path==='stop-speech'&&inject){inject=false;beginUserSpeech();}return originalApi(path,body);};
  phase='ready';const analyses=calls.filter(c=>c.path==='analyze').length;
  await submitChat('An obsolete question');
  assert(calls.filter(c=>c.path==='analyze').length===analyses,'Interruption during speech-stop handoff must prevent obsolete VLM submission');
  assert(chatSpeech===null,'Obsolete request cannot resurrect queued speech');api=originalApi;
  voicePending=false;phase='ready';monitor.enabled=false;
  $('questionContext').value='auto';$('includeCamera').checked=true;
  let captures=0,requestedEdge=null;captureChatFrame=edge=>{captures++;requestedEdge=edge;return 'fresh-jpeg'};
  const beforeSearches=calls.filter(c=>c.path==='history/search').length;
  for(const question of ['Explain gravity','Have you seen a smartphone?','What am I holding?',
    'Do you remember the purple stapler I showed you?','मुझे पहले क्या दिखाया था?']){
    phase='ready';await submitChat(question);
    const body=calls.filter(c=>c.path==='analyze').at(-1).body;
    assert(body.model_routing===true&&body.frame===null&&body.observations.length===0,'Every automatic question starts text-only for VLM routing');
  }
  assert(captures===0&&calls.filter(c=>c.path==='history/search').length===beforeSearches,'Browser never guesses a route, captures or searches before the VLM decision');
  let activeJob=chatJob;
  const contextStatus={job:activeJob,phase:'running',result:{text:'',route:'current',context_request:{job:activeJob,request_id:'capture-1',longest_edge:1280}}};
  observeConversation(contextStatus);await Promise.resolve();await Promise.resolve();
  assert(captures===1&&calls.at(-1).path==='context'&&calls.at(-1).body.frame==='fresh-jpeg','VLM camera request causes a fresh on-demand capture');
  observeConversation(contextStatus);await Promise.resolve();
  assert(requestedEdge===1280,'Text-detail camera request uses the requested higher resolution');
  assert(captures===1,'Repeated status polling cannot capture or deliver the same request twice');
  observeConversation({job:activeJob,phase:'running',result:{text:'',route:'history',observation_count:4}});
  assert(captures===1&&$('routeStatus').textContent.includes('4 retrieved'),'History decision displays actual retrieved context without a new image');
  observeConversation({job:activeJob,phase:'running',result:{text:'',route:'compare',observation_count:2}});
  assert($('routeStatus').textContent.includes('past observations')&&$('routeStatus').textContent.includes('current view'),'Comparison status shows both evidence sources');
  const deliveries=calls.filter(c=>c.path==='context').length;
  beginUserSpeech();observeConversation(contextStatus);await Promise.resolve();
  assert(calls.filter(c=>c.path==='context').length===deliveries,'An interrupted context request cannot deliver into a newer turn');
  voicePending=false;phase='ready';await submitChat('Look at this');activeJob=chatJob;
  captureChatFrame=()=>{beginUserSpeech();return 'obsolete-image'};
  observeConversation({job:activeJob,phase:'running',result:{text:'',context_request:{job:activeJob,request_id:'capture-2'}}});await Promise.resolve();
  assert(calls.filter(c=>c.path==='context').length===deliveries,'Interruption during capture prevents stale frame transfer');
  voicePending=false;phase='ready';captureChatFrame=()=>{captures++;return 'fresh-jpeg'};
  $('questionContext').value='text';await submitChat('What am I holding?');
  assert(calls.filter(c=>c.path==='analyze').at(-1).body.model_routing!==true,'Explicit text override remains available');
  $('questionContext').value='auto';phase='ready';monitor.enabled=true;monitor.epoch=4;chatJob=null;resetChatSpeech();
  monitor.job={id:999,kind:'visual',epoch:4};phase='running';
  queueMonitorQuestion('Explain gravity');
  assert(monitor.pendingQuestion&&calls.at(-1).path==='cancel','Typed conversation cancels background inference');
  phase='ready';await observeMonitoring({phase:'ready',model:'simulated-model'});
  assert(calls.filter(c=>c.path==='analyze').at(-1).body.model_routing===true,'Prioritized conversation delegates routing to the VLM');
  const beforeBackground=calls.filter(c=>c.path==='analyze').length;
  await observeMonitoring({phase:'ready',model:'simulated-model'});
  assert(calls.filter(c=>c.path==='analyze').length===beforeBackground,'Monitoring cannot start while the model-directed turn is active');
  observeConversation({job:chatJob,phase:'error',result:null,error:'test failure'});
  assert($('routeStatus').textContent.includes('failed'),'Failed routing cannot leave the UI claiming it is still choosing');
  const failureSpeech=[];speak=async(text,locale)=>{failureSpeech.push({text,locale});};
  discardVoiceReply=false;$('chatSpeak').checked=true;
  chatSpeech={job:999,offset:0,queue:[],done:false,started:-Infinity,locale:'en_US'};
  const failed={job:999,phase:'error',speaking:false,result:{spoken_error:{text:'Please try again.',locale:'en_US'}},error:'PRIVATE REJECTED DRAFT'};
  await updateChatSpeech(failed);
  assert(failureSpeech.length===1&&failureSpeech[0].text==='Please try again.','Failure must speak safe fallback, never exception or draft');
  clock+=500;await updateChatSpeech(failed);await updateChatSpeech(failed);
  assert(failureSpeech.length===1&&!chatSpeech,'Repeated status polling must not repeat failure audio');
  chatSpeech={job:999,offset:0,queue:[],done:false,started:-Infinity,locale:'en_US'};
  discardVoiceReply=true;await updateChatSpeech(failed);
  assert(failureSpeech.length===1,'Interrupted error reply must stay silent');
  discardVoiceReply=false;$('chatSpeak').checked=false;
  chatSpeech={job:999,offset:0,queue:[],done:false,started:-Infinity,locale:'en_US'};
  await updateChatSpeech(failed);
  assert(failureSpeech.length===1,'Muted speech must also mute error audio');
  if(typeof safetyUI!=='undefined'){
    const testIncident={id:'s1',state:'checking',awaiting_response:true,announcement:null,reason:'Possible fall',evidence:'Simulated',end:Date.now()/1000};
    renderSafety({enabled:true,health:'active',incident:testIncident});
    assert($('safetyStatus').textContent.includes('AMBER'),'Possible incident must be visible amber');
    assert($('datasetRag').disabled&&!$('datasetRag').checked,'The current safety observer uses live frames with dataset retrieval disabled');

    const safetyCalls=[];
    api=async(path,body)=>{safetyCalls.push({path,body});return {job:1001}};
    phase='ready';await submitSafetyReply('I am okay but I cannot get up');
    assert(safetyCalls.some(c=>c.path==='safety/reply'),'Check-in response must reach dedicated classifier');
    assert(!safetyCalls.some(c=>c.path==='analyze'),'Safety response must not become ordinary chat');
    $('autoSend').checked=false;safetyUI.replyJob=null;
    asrJob='spoken-safety';asrHandled=null;asrVersion=chatVersion;asrEpoch=voiceEpoch;
    observeConversation({job:asrJob,phase:'ready',result:{transcript:'I am okay',asr_seconds:.1,language:'en'}});
    await Promise.resolve();await Promise.resolve();await Promise.resolve();
    assert(safetyCalls.some(c=>c.path==='safety/reply'&&c.body.source==='spoken'),'Spoken safety answer must bypass disabled ordinary auto-send');
    assert(!monitor.pendingQuestion,'Spoken safety answer must bypass general video question queue');
    $('autoSend').checked=true;
    api=async(path,body)=>path==='safety/reply'?{completed:true,safety:{enabled:true,health:'active',incident:{...testIncident,state:'resolved'}}}:{};
    speak=async()=>({speech_id:'thanks'});
    await submitSafetyReply('I am okay','spoken');
    assert(safetyUI.data.incident.state==='resolved'&&!safetyUI.replyJob,'Immediate reassurance must resolve without waiting for GPU status');
    renderSafety({enabled:true,health:'review overdue',incident:{...testIncident,state:'alert'}});
    assert($('safetyStatus').textContent.includes('RED'),'Unresolved alert must remain red even when monitoring degrades');
    renderSafety({enabled:true,health:'view uncertain',incident:null});
    assert($('safetyStatus').textContent.includes('uncertain'),'Unknown view must not appear healthy');
    monitor.enabled=true;$('safetyEnabled').checked=true;
    voicePending=false;sessionCapture=null;micStarting=false;chatJob=null;safetyUI.replyJob=null;localBusy=false;
    safetyUI.lastPoll=0;safetyUI.lastReview=0;safetyUI.delivery=null;clock+=5000;
    monitor.reviewQueue.reset();const sampleNow=monitorNow();
    for(let n=0;n<16;n++)monitor.reviewQueue.push({frame:'frame-'+n,timestamp:sampleNow-7.5+n*.5,bytes:20});
    const reviewed=[];
    api=async(path,body)=>{if(path==='safety')return {enabled:true,health:'active',incident:null};if(path==='safety/review'){reviewed.push(body);return {job:1002}};throw Error('Unexpected '+path)};
    assert(await observeSafety({safety_protocol:9,speech_records:[],phase:'ready',model:'test',speaking:false}),'Due safety review must reserve the idle worker');
    assert(reviewed.length===1&&reviewed[0].frames.length===12,'Backlogged safety review uses the bounded 12-frame batch');
    assert(reviewed[0].frames.every((f,n,a)=>n===0||a[n-1].captured_at<f.captured_at),'Safety frames must be chronological');

    clock+=9000;voicePending=true;monitor.pendingQuestion={prompt:'What time is it?'};
    assert(await observeSafety({safety_protocol:9,speech_records:[],phase:'ready',model:'test'}),'Overdue review wins idle boundary over pending speech/question');
    assert(reviewed.length===2,'Overdue review submitted during pending speech');
    assert(monitor.pendingQuestion.prompt==='What time is it?','Safety reservation preserves pending question');
    const interrupts=[];api=async(path)=>{interrupts.push(path);return {}};
    beginUserSpeech();await interruptPromise;
    assert(interrupts.includes('stop-speech')&&!interrupts.includes('cancel'),'Barge-in stops audio without cancelling safety evidence');
    voicePending=false;safetyUI.reviewJob=null;monitor.pendingQuestion=null;
    assert(!safetyCompatible({phase:'ready'}),'Old server must not silently operate new safety UI');
    assert($('safetyStatus').textContent.includes('restart'),'Server mismatch must give an actionable restart instruction');
    monitor.enabled=false;voicePending=false;chatJob='ordinary-turn';chatSpeech={queue:['ordinary speech']};
    safetyUI.replyJob=null;safetyUI.delivery=null;
    let safetyState={enabled:false,health:'stopped',incident:{...testIncident,announcement:'Are you okay?',announcement_id:'a1'}};
    let spokenSafety=0,deliveredSafety=0;
    speak=async(text,locale,purpose)=>{assert(purpose==='safety','Check-in must carry safety speech priority');spokenSafety++;return {speech_id:'speech-1'}};
    api=async(path,body)=>{
      if(path==='safety')return safetyState;
      if(path==='safety/action'){deliveredSafety++;safetyState={...safetyState,incident:{...safetyState.incident,announcement:null}};return safetyState;}
      throw Error('Unexpected safety test API '+path);
    };
    await observeSafety({safety_protocol:9,speech_records:[],phase:'running',job:'ordinary-turn',speaking:true,speech_records:[]});
    assert(spokenSafety===1&&!chatSpeech,'Safety must speak despite an ordinary turn or ordinary playback');
    await observeSafety({safety_protocol:9,speech_records:[],phase:'ready',speaking:false,speech_records:[{id:'speech-1',state:'completed'}]});
    assert(deliveredSafety===1&&spokenSafety===1,'Completed check-in must be acknowledged without replaying stale text');
    safetyUI.replyJob='safety-response';chatJob=null;
    await observeSafety({safety_protocol:9,speech_records:[],phase:'ready',job:'safety-response',speaking:false,speech_records:[]});
    assert(safetyUI.replyJob===null,'Safety reply completion must be consumed even on immediate successive polls');

    globalThis.ReachyDevice={enabled:true,settings:Promise.resolve({enabled:true}),monitorId:null};
    let gestures=0;
    globalThis.Companion={safetyUpdate(){},acknowledge(){gestures++},listeningHint(){return 'Ask a question.'}};
    try{
      const paths=[],greetings=[];
      let current={enabled:true,health:'active',incident:null};
      api=async(path,body)=>{paths.push({path,body});return path==='safety'?current:{};};
      await observeSafety({safety_protocol:9,speech_records:[],phase:'ready',model:'test'});
      assert(!paths.some(c=>c.path==='safety/enabled'),'A passive Reachy tab can observe without turning off the owner');
      await cancelConversationWork('old-chat');
      assert(paths.at(-1).body.job==='old-chat'&&paths.at(-1).body.preserve_safety,'Chat cancellation includes its own job and preserves check-ins');
      await cancelConversationWork(null);
      assert(paths.at(-1).path==='stop-speech'&&paths.at(-1).body.preserve_safety,'An idle tab cannot cancel someone else’s visual review');
      speak=async(text,locale)=>{greetings.push([text,locale]);return {speech_id:'greeting'}};
      $('chatSpeak').checked=true;
      for(const [language,locale,expected] of [['es','es_ES','Te escucho.'],['hi','hi_IN','जी, मैं सुन रही हूँ।'],['en','en_US','I’m here.']]){
        await acceptReachySpeech({kind:'greeting',transcript:'',language});
        assert(greetings.at(-1)[0]===expected&&greetings.at(-1)[1]===locale,'A named greeting uses the language of this turn');
      }
      const submitted=[];
      const previousSubmit=submitChat;
      submitChat=async (q)=>{submitted.push(q);};
      const oldMonitoring=monitor.enabled;
      try{
        monitor.enabled=false;
        resetTurnContext();
        await acceptReachySpeech({kind:'question',transcript:'What time is it?',language:'en'});
        clock+=121000;
        await acceptReachySpeech({kind:'question',transcript:'Where is my phone?',language:'en'});
        assert(submitted.join('|')==='What time is it?|Where is my phone?','A new question never needs a greeting, including after two minutes');
        assert(!paths.some(r=>r.path==='companion/listen'),'Voice must not open a name-based invitation');
      }finally{submitChat=previousSubmit;monitor.enabled=oldMonitoring;}
      const before=paths.length;
      await acceptReachySpeech({kind:'ignored',transcript:''});
      assert(paths.length===before&&gestures===3,'Filtered background sound stays quiet and still');
      current={...current,incident:{id:'active',state:'alert',awaiting_response:false}};
      await acceptReachySpeech({kind:'greeting',transcript:'',language:'en'});
      assert(greetings.length===3&&gestures===3,'An unresolved alert takes priority even after the response window closes');
      let acknowledgement;
      speak=async(text,locale,purpose)=>{acknowledgement={text,locale,purpose};throw Error('New check-in has priority');};
      await confirmSafetyReply('es_ES',true);
      assert(acknowledgement.text==='Gracias por avisarme.'&&acknowledgement.locale==='es_ES','Reassurance is acknowledged in the language of the reply');
      assert(acknowledgement.purpose!=='safety'&&$('voiceStatus').textContent.includes('recorded'),'A deferred courtesy message cannot interrupt another alarm or invalidate the recorded answer');
      let captured=0;
      const capture=captureMonitorFrame;
      captureMonitorFrame=()=>{captured++;monitor.frames.push({timestamp:monitorNow(),bytes:1});};
      try{
        monitor.frames.clear();monitor.enabled=true;document.hidden=false;
        captureHiddenCameraFrame(false);
        assert(captured===0,'Foreground capture stays on its existing timer');
        document.hidden=true;captureHiddenCameraFrame(false);captureHiddenCameraFrame(false);
        assert(captured===1,'Decoded frames drive hidden capture at a bounded rate');
        monitor.frames.clear();Companion.fixedVideo={};captureHiddenCameraFrame(false);
        assert(captured===1,'A moving robot cannot replace the selected fixed camera in a hidden tab');
        captureHiddenCameraFrame(true);
        assert(captured===2,'The fixed camera can supply its own decoded frames while hidden');
        monitor.frames.clear();monitor.enabled=false;captureHiddenCameraFrame(true);
        assert(captured===2,'Decoded frames cannot restart a stopped monitor');
      }finally{captureMonitorFrame=capture;document.hidden=false;}
      // Reproduce a completed transcript racing with the next queued batch.
      // Yield on stop-speech, as the real HTTP request does, while polling.
      const ordered=[];
      stream={active:true};monitor.enabled=true;monitor.job=null;monitor.reviewQueue.reset();
      for(let j=0;j<6;j++)monitor.reviewQueue.push({timestamp:monitorNow()-3+j*.5,bytes:20,frame:'img'});
      $('autoSend').checked=true;$('safetyEnabled').checked=true;
      safetyUI.lastReview=clock-2000;safetyUI.replyJob=null;safetyUI.reviewJob=null;
      monitor.pendingQuestion=null;monitor.submitting=false;sessionCapture=null;chatJob=null;
      voicePending=true;asrHandled=null;asrJob='accepted-input';asrVersion=chatVersion;asrEpoch=voiceEpoch;
      Companion.updateListeningHint=()=>{};Companion.fixedVideo=null;
      submitChat=async q=>{ordered.push(q);};
      api=async(path,body)=>{
        if(path==='status')return {phase:'ready',job:asrJob,model:'test',safety_protocol:9,speech_records:[],
          result:{kind:'question',language:'en',transcript:'My new question',asr_seconds:.1}};
        if(path==='safety')return {enabled:true,health:'active',incident:null};
        if(path==='stop-speech'){for(let k=0;k<5;k++)await Promise.resolve();}
        if(path==='safety/review')ordered.push('video');
        return {job:'next'};
      };
      await poll();
      assert(ordered[0]==='My new question','Completed speech goes to inference before a new visual batch');
      await poll();
      assert(ordered[1]==='video','Video review resumes immediately after that response');
      submitChat=previousSubmit;
    }finally{delete globalThis.ReachyDevice;delete globalThis.Companion;}
  }
  return {checks,passed:true,media:'simulated',gpu:'not tested'};
  `;
  return await new Function(harness+ui+'\n'+sources.conversation+'\n'+sources.core+'\n'+monitoring+'\n'+(sources.safety||'')+'\nreturn (async()=>{'+tests+'})();')();
};
