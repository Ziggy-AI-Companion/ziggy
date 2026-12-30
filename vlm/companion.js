'use strict';
// Room actions share the existing camera, single inference worker, and exclusively owned head.
const Companion = (() => {
  let prefs=null, active=null, reserveUntil=0, direction=null, fixed=null, fixedVideo=null, fixedFrames=null, fixedLastFrame=0, ownsAudio=false, lastGesture=-Infinity;
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const pageTurns=new WeakSet();
  const incident=()=>safetyUI.data?.incident;
  const inCheckIn=()=>!!incident()&&incident().state!=='resolved';
  const status=text=>{const e=$('roomTaskStatus');if(e)e.textContent=text;};
  const warning=text=>{const e=$('viewWarning');if(e)e.textContent=text;};
  const listeningHint=()=>!conversationEnabled?'Start audio conversation to speak with '+(prefs?.name||'Ziggy')+'.':
    oneShotMic?'Listening for one question.':'Listening. Ask a question or speak naturally. No wake word needed.';
  function updateListeningHint(){
    const element=$('listeningHint'),hint=listeningHint();
    if(element&&element.textContent!==hint)element.textContent=hint;
    if($('askOnce'))$('askOnce').hidden=conversationEnabled;
  }
  window.addEventListener('reachy-view-warning',e=>warning(e.detail));

  let followUntil=0, lastVoice=-Infinity, followTimer=null, followWork=null, followEpoch=0;
  let temporaryFollowHead=false, followMoved=false, firstDirection=null, utteranceAttended=false, followStop=null;
  let paperUntil=0, previewHold=null;
  let gestureTimer=null, pendingGesture=null, gestureWork=null;
  const personTrack=new MonitorCore.PersonTrack();
  let calibration=null, handoff=null, floorTarget=null, floorTargetId=null;
  function trackingActive(){return !!(prefs?.walk_follow&&monitor.enabled)||!!(prefs?.face_speaker&&conversationEnabled&&(recentTurn()||performance.now()<followUntil));}
  function hearStart(){
    utteranceAttended=false;firstDirection=null;
    if(!active&&!inCheckIn()&&paperAtCamera()){
      paperUntil=performance.now()+4200;
      clearTimeout(gestureTimer);gestureTimer=null;pendingGesture=null;
      // Acquire the camera angle before the speech recognizer finishes.
      // Expiry in the motor service covers ignored or abandoned speech.
      if(ReachyDevice.headReady&&!ReachyDevice.headBusy&&ReachyDevice.holdPage)
        previewHold=ReachyDevice.holdPage(true).then(()=>true,()=>false);
      return;
    }
    // With a camera running, wait for intent before a listening tilt.
    // A letter may already be in front of the lens as the request starts.
    if(!stream&&recentTurn()&&!playbackActive&&!inCheckIn()&&performance.now()-lastGesture>4500)gesture('listen_cue');
    if(!prefs?.face_speaker||playbackActive||inCheckIn())return;
    lastVoice=performance.now();utteranceAttended=trackingActive();
    direction=api('reachy/direction').catch(()=>null);
    firstDirection=direction;
    // Reuse the existing wired direction sample. A missing or unstable bearing
    // must never delay a question or prevent a reply to a check-in.
    const sample={bearing:null},yaw=ReachyDevice.headAngles?.yaw||0;
    direction.then(result=>{
      if(Number.isFinite(result?.offset))sample.bearing=yaw+result.offset;
    });
    return sample;
  }
  function hearLevel(level){
    if(!prefs?.face_speaker||playbackActive||!sessionCapture?.detector||level<sessionCapture.threshold)return;
    lastVoice=performance.now();
    if(utteranceAttended)followUntil=Math.max(followUntil,lastVoice+4000);
  }
  function attend(){
    if(!prefs?.face_speaker||!conversationEnabled||inCheckIn())return;
    followUntil=performance.now()+12000;
    const epoch=followEpoch;
    const resume=()=>{
      if(epoch===followEpoch&&conversationEnabled&&!inCheckIn()&&!followWork&&!followTimer)tickFollow();
    };
    if(followStop)followStop.then(resume,()=>{});
    else resume();
  }
  function stopFollowing(resting=false,keepTrack=false,holdPose=false){
    clearTimeout(gestureTimer);gestureTimer=null;pendingGesture=null;
    if(followStop)return followStop;
    followUntil=0;lastVoice=-Infinity;utteranceAttended=false;firstDirection=null;followEpoch++;
    if(!keepTrack&&(resting||!monitor.enabled))personTrack.reset();
    clearTimeout(followTimer);followTimer=null;
    followStop=(async()=>{
      if(followWork)await followWork;
      if(gestureWork)await gestureWork;
      if(temporaryFollowHead&&!holdPose){temporaryFollowHead=false;await ReachyDevice.restAfterMonitoring();}
      else if(!resting&&!holdPose&&followMoved&&ReachyDevice.headReady&&!ReachyDevice.headBusy){
        await ReachyDevice.headAction('follow_center').catch(e=>warning(e.message));
      }
      followMoved=false;
    })().finally(()=>{followStop=null;});
    return followStop;
  }
  function ensureFollowing(){
    if(!trackingActive()||inCheckIn()||active||handoff||monitor.starting||monitor.stopping||
       followStop||followWork||followTimer)return;
    tickFollow();
  }
  async function followSpeaker(epoch){
    const allowed=()=>epoch===followEpoch&&performance.now()>=paperUntil&&trackingActive()&&!active&&!inCheckIn()&&!handoff&&!monitor.starting&&!monitor.stopping;
    if(!allowed())return;
    const first=firstDirection;firstDirection=null;
    const social=prefs.face_speaker&&conversationEnabled&&(recentTurn()||performance.now()<followUntil);
    const voiced=social&&!playbackActive&&(!!first||performance.now()-lastVoice<1500);
    if(!stream&&!voiced)return;
    if(!ReachyDevice.headReady&&!monitor.enabled&&social){
      await ReachyDevice.raiseForMonitoring(()=>stopFollowing().catch(e=>warning(e.message)));
      temporaryFollowHead=true;
    }
    if(!allowed()||!ReachyDevice.headReady||ReachyDevice.headBusy)return;
    const at=Date.now(),pose={...ReachyDevice.headAngles};
    const sound=async()=>{
      if(!voiced)return null;
      const onset=first?await first:null;
      return onset&&at/1000-onset.at<2?onset:api('reachy/direction').catch(()=>null);
    };
    const sight=async()=>{
      if(!stream)return [];
      try{return (await api('companion/person-targets',{frame:jpeg($('video'),384).frame})).people||[];}
      catch{return [];}
    };
    const [bearing,people]=await Promise.all([sound(),sight()]);
    if(!allowed()||ReachyDevice.headBusy||Date.now()-at>1500||ReachyDevice.headAngles.yaw!==pose.yaw)return;
    const target=personTrack.observe(people,pose,at,calibration,social);
    // Losing a face or hearing a bystander once should not pull us away from the resident.
    const audio=!target&&!people.length&&!personTrack.observedSince(at,3000)&&voiced?bearing?.offset:null;
    if(!target&&!Number.isFinite(audio))return;
    const yaw=target?target.yaw:audio, pitch=target?target.pitch:0;
    const step=Math.abs(yaw)<5?0:Math.max(-12,Math.min(12,Math.round(yaw)));
    const tilt=Math.abs(pitch)<3?0:Math.max(-5,Math.min(5,Math.round(pitch)));
    if(!step&&!tilt&&!followMoved)return;
    const result=await ReachyDevice.headAction('follow/'+step+'/'+tilt+'/'+(fixedVideo?'fixed':'room'));
    followMoved=Math.abs(result.yaw)>3||Math.abs(result.pitch||0)>2;
  }
  function tickFollow(){
    followTimer=null;
    if(!trackingActive()||inCheckIn()){
      stopFollowing().catch(e=>warning(e.message));return;
    }
    const epoch=followEpoch;
    followWork=followSpeaker(epoch).catch(e=>{
      if(epoch!==followEpoch)return;
      if(!ReachyDevice.headReady&&!monitor.enabled){followUntil=0;followEpoch++;}
      if(!inCheckIn()&&!e.message.includes('paused'))warning(e.message);
    }).finally(()=>{
      followWork=null;
      if(epoch===followEpoch)followTimer=setTimeout(tickFollow,320);
    });
  }
  function cancel(){
    const old=active;
    if(old){old.cancelled=true;api('companion/cancel',{identity:old.id}).catch(()=>{});}
  }
  function check(task){
    const expired=task.incidentId&&(!inCheckIn()||incident()?.id!==task.incidentId);
    if(task.cancelled||expired||(inCheckIn()&&task.kind!=='floor'))throw Error('Room task stopped. Safety has priority.');
  }
  function jpeg(video,edge=1024,quality=.82,page=false){
    const image=(page&&ReachyDevice.cameraFrameSource?.frame&&ReachyDevice.frameAge<500)?ReachyDevice.cameraFrameSource.frame:ReachyDevice.cameraImage(video);
    const width=image?.videoWidth||image?.displayWidth,height=image?.videoHeight||image?.displayHeight;
    if(!width||!height||image.readyState<2)throw Error('A live camera view is required.');
    const scale=Math.min(1,edge/Math.max(width,height));
    const c=document.createElement('canvas');
    c.width=Math.round(width*scale);c.height=Math.round(height*scale);
    c.getContext('2d').drawImage(image,0,0,c.width,c.height);
    let frame=c.toDataURL('image/jpeg',quality);
    if(quality>.82&&frame.length>2666000)frame=c.toDataURL('image/jpeg',.82);
    return {frame,captured_at:Date.now()/1000,...(page?{preview:pagePreview(c)}:{})};
  }
  async function freshFrame(edge,quality,page=false){
    const video=$('video'),position=()=>ReachyDevice.cameraFrameSource?.frame?ReachyDevice.cameraFrameSource.count:video.currentTime;
    const before=position();
    const deadline=performance.now()+750;
    while(position()===before&&performance.now()<deadline)await delay(25);
    if(position()===before)throw Error('The camera did not deliver a fresh frame.');
    return jpeg(video,edge,quality,page);
  }
  async function inspect(task,view,shot){
    check(task);
    const body={identity:task.id, task:task.kind, subject:task.subject, locale:task.locale, view,...shot};
    if(task.kind==='document'){
      // The local reader does not need the question, history or profile.
      body.handwriting=/\b(?:hand\s*writ\w*|cursive|notebook|note|cuaderno|letra|escrita a mano|i (?:wrote|write|have written))\b/i.test(task.prompt||'');
      const value=await api('companion/inspect',body);
      check(task);return value;
    }
    const end=performance.now()+22000;

    try{
      while(performance.now()<end){
        check(task);
        reserveUntil=performance.now()+350;
        const r=await fetch('/api/companion/inspect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        if(r.status===409){await delay(170);continue;}
        const value=await r.json();
        if(!r.ok)throw Error(typeof value.detail==='string'?value.detail:'The visual request failed.');
        check(task);return value;
      }
      throw Error('The vision model is busy. Please try again.');
    }finally{reserveUntil=0;}
  }
  async function glance(task,action){
    check(task);
    const previous=jpeg($('video'),640);
    const command=action==='floor'?(task.kind==='floor'?'floor/'+(floorTarget??0):'table'):action;
    const shot=await ReachyDevice.headAction(command,()=>freshFrame(task.kind==='liquid'?1920:960));
    check(task);
    if(!shot?.frame)throw Error('Could not capture that view.');
    const now=await freshFrame(640);
    // No frames are saved. A moved person is not enough to establish camera motion.
    const alignment=await api('companion/alignment',{before:previous.frame,after:now.frame});
    if(alignment.status==='shifted')warning('The returning camera view shifted. Check the room view and confirm its position.');
    task.alignment=alignment;
    return shot;
  }
  function previousText(note){
    const stamp=new Date(note.at*1000).toLocaleString([], {month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
    return `Earlier observation (${stamp}): ${note.text}`;
  }
  async function find(task){
    const first=await inspect(task,'front',await freshFrame());
    if(first.status==='visible')return first.text;
    const preference=first.previous?.view==='right'?['right','left']:['left','right'];
    if(prefs.scan){
      for(const view of [...preference,'floor']){
        status(`Looking ${view} for ${task.subject}…`);
        const shot=await glance(task,view);
        const result=await inspect(task,view,shot);
        if(result.status==='visible')return result.text;
      }
    }
    let note=first.previous;
    if(!note){
      const history=await api('history/search',{query:task.subject});
      const literal=task.subject.toLocaleLowerCase();
      const match=history.observations?.find(o=>o.text.toLocaleLowerCase().includes(literal));
      if(match)note={text:match.text,at:match.timestamp};
    }
    return `I couldn’t confirm ${task.subject} in the views I checked.${note?' '+previousText(note):''}`;
  }
  async function liquidLevel(task){
    let evidence=await inspect(task,'front',await freshFrame(1920));
    if(evidence.status==='estimated'||evidence.status==='multiple'||!prefs.scan)return evidence.text;
    for(const view of ['floor','left','right']){
      check(task);
      status(view==='floor'?'Checking the tabletop for the liquid line…':`Checking the ${view} view for the glass…`);
      const shot=await glance(task,view);
      const next=await inspect(task,view,shot);
      if(next.status==='estimated'||next.status==='multiple')return next.text;
      if(next.status==='uncertain')evidence=next;
      // Once the vessel is found, one alternate angle is enough before asking for a closer view.
      if(evidence.status==='uncertain')break;
    }
    return evidence.text;
  }
  // Score a small preview in memory. Keep only the two full-size captures
  // from the sharpest, most stable interval. No previews go to the server.
  function pagePreview(image){
    const tiny=document.createElement('canvas');
    tiny.width=160;tiny.height=90;
    const ctx=tiny.getContext('2d',{willReadFrequently:true});
    if(!ctx.getImageData)return null;
    ctx.drawImage(image,0,0,160,90);
    const data=ctx.getImageData(0,0,160,90).data;
    const lum=new Uint8Array(160*90);
    let light=0,edges=0,contrast=0;
    for(let i=0;i<lum.length;i++){
      const k=i*4;
      lum[i]=(data[k]+2*data[k+1]+data[k+2])>>2;
      if(i%160<35||i%160>=125||i<1600||i>=12800)continue;
      const d=Math.abs(lum[i]-lum[i-1])+Math.abs(lum[i]-lum[i-160]);
      if(lum[i]>145)light++;
      if(d>32)edges++;
      contrast+=Math.min(d*d,6400);
    }
    return {lum,sharp:Math.sqrt(contrast/6300),paper:light>2200&&edges>85};
  }
  function paperAtCamera(){
    if(!stream)return false;
    try{return !!pagePreview(ReachyDevice.cameraImage($('video')))?.paper;}
    catch{return false;}
  }
  function changeBetween(a,b){
    let change=0;
    for(let i=0;i<a.lum.length;i++)change+=Math.abs(a.lum[i]-b.lum[i]);
    return change/a.lum.length;
  }
  async function capturePage(task){
    let previous=null,best=null,score=-Infinity;
    if(ReachyDevice.holdPage){
      await ReachyDevice.holdPage(true);
      task.holding=true;
    }
    check(task);
    // Wait for the last steering command, video delay and exposure to settle.
    await delay(210);
    const until=performance.now()+1250;
    for(let i=0;i<9;i++){
      check(task);
      const shot=await freshFrame(1920,.94,true);
      check(task);
      if(previous){
        const a=previous.preview,b=shot.preview;
        const diff=a&&b?changeBetween(a,b):0;
        const sharp=a&&b?Math.min(a.sharp,b.sharp):0;
        const quality=sharp-3*diff;
        if(quality>score){
          score=quality;
          best={frame:previous.frame,second_frame:shot.frame,captured_at:previous.captured_at};
        }
        if(!a||!b||performance.now()>until||(i>=3&&diff<2.5&&sharp>7))break;
      }
      previous=shot;
      await delay(100);
    }
    return best;
  }
  async function readPage(task){
    let guided=false;
    for(let attempt=0;attempt<3;attempt++){
      check(task);
      status('Holding still to read the page…');
      const pair=await capturePage(task);
      // Give an unsteady printed page another chance before involving the
      // handwriting model. A specific notebook request always goes to it.
      pair.retry_motion=!attempt;
      const result=await inspect(task,'front',pair);
      if(result.status==='readable'||result.issue==='unavailable')return result.text;
      if(guided||attempt===2)return {es:'Todavía no puedo distinguir el texto con seguridad.',
        hi:'मैं अभी भी लिखावट साफ़ नहीं पढ़ पा रही हूँ।'}[task.locale.split('_')[0]]||
        'I still can’t make out the words clearly enough to read them back.';
      if(!attempt&&['unstable','no_text'].includes(result.issue))continue;
      if(!$('chatSpeak').checked)return result.text;
      guided=true;
      status(result.text);
      // Cover the spoken hint too, when the resident is positioning the paper.
      if(task.holding)await ReachyDevice.holdPage(true);
      check(task);
      await speak(result.text,task.locale,'conversation',null,null,true);
      const start=performance.now();
      do{await delay(120);check(task);}
      while(performance.now()-start<2000||(playbackActive&&performance.now()-start<5500));
    }
  }
  async function run(kind,subject='',locale='en_US',requestedView='front',incidentId=null,prompt=''){
    if(active){status('A room task is in progress. Use Stop room task to end it.');return;}
    if(inCheckIn()&&kind!=='floor'){status('A safety check-in is active.');return;}
    const task={id:crypto.randomUUID(),kind,subject:subject.trim(),locale,incidentId,prompt,cancelled:false};
    // A second request can interrupt the positioning delay or an in-flight
    // read. Serialize head ownership before starting the next visual task.
    if(kind==='document')task.finished=new Promise(resolve=>{task.finish=resolve;});
    active=task;
    let temporaryHead=false,openedCamera=false;
    try{
      await stopFollowing(false,false,kind==='document');
      if(kind==='document'&&temporaryFollowHead){
        temporaryFollowHead=false;
        temporaryHead=true;
      }
      if(['find','remember','changes'].includes(kind)&&!task.subject)throw Error('Enter the object or place name.');
      if(kind==='changes'){
        const reference=await api('companion/reference',{text:task.subject});
        if(!reference.view)throw Error('Please save a view of this place first.');
        requestedView=reference.view;
      }
      if(monitor.starting||monitor.stopping)throw Error('Wait for the monitoring head movement to finish.');
      status('Checking the camera view…');$('roomCancel').disabled=false;
      if(!ReachyDevice.headReady){
        await ReachyDevice.raiseForMonitoring(reason=>{cancel();warning(reason);});
        temporaryHead=true;
      }
      check(task);
      if(!stream){await startCamera('reachy');openedCamera=!!stream;}
      if(!stream)throw Error('Reachy camera is unavailable.');
      check(task);
      let text;
      if(kind==='find')text=await find(task);
      else if(kind==='liquid')text=await liquidLevel(task);
      else if(kind==='document')text=await readPage(task);
      else{
        let view='front',shot;
        if(kind==='floor'){view='floor';shot=await glance(task,'floor');}
        else if(['remember','changes'].includes(kind)&&['left','right'].includes(requestedView)){
          view=requestedView;shot=await glance(task,'place_'+view);
        }
        const result=await inspect(task,view,shot||await freshFrame(1024));
        text=result.text;
        if(kind==='remember'&&result.status==='described')text=`Saved the view of ${task.subject}. ${text}`;
        if(kind==='changes'&&result.previous)text+=` Reference saved ${new Date(result.previous.at*1000).toLocaleDateString()}.`;
      }
      check(task);status(text);bubble('assistant',text);
      if(!incidentId&&task.prompt){
        const question={role:'user',content:task.prompt};
        if(task.kind==='document')pageTurns.add(question);
        conversationHistory.push(question,{role:'assistant',content:text});
        while(conversationHistory.length>8)conversationHistory.splice(0,2);
      }
      if($('chatSpeak').checked&&!inCheckIn()&&!incidentId){
        // Use the predictable system reader for verbatim text and numbers.
        await speak(text,locale,'conversation',null,null,kind==='document');
        if(kind!=='document')spokenReplyStarted();
      }
      return text;
    }catch(e){
      status(e.message);
      if(!incidentId&&!task.cancelled&&!inCheckIn()&&$('chatSpeak').checked&&task.prompt){
        const retry={hi:'मुझे साफ़ नहीं दिखा। कृपया एक बार फिर दिखाएँ।',es:'No pude ver bien. ¿Puedes mostrármelo otra vez?'};
        const message=retry[locale.split('_')[0]]||'I couldn’t get a clear view. Please show me again.';
        bubble('assistant',message);
        await speak(message,locale).catch(()=>{});
      }
      return null;
    }
    finally{
      if(task.holding&&ReachyDevice.headReady&&!ReachyDevice.headBusy){
        await ReachyDevice.holdPage(false).catch(e=>warning(e.message));
      }
      if(task.kind==='document')paperUntil=0;
      try{if(temporaryHead)await ReachyDevice.restAfterMonitoring();}
      catch(e){warning(e.message);}
      if(openedCamera&&!monitor.enabled)stopCamera();
      $('roomCancel').disabled=true;active=null;task.finish?.();
      if(recentTurn())attend();
    }
  }
  function gesture(kind){
    if(!prefs?.gestures||inCheckIn()||!conversationEnabled||performance.now()<paperUntil||active?.kind==='document')return;
    if(pendingGesture?.kind===kind)return;
    pendingGesture={kind,until:performance.now()+4000};
    if(gestureTimer)return;
    function tryGesture(){
      gestureTimer=null;
      if(!pendingGesture||!conversationEnabled||inCheckIn()||!prefs.gestures||performance.now()>pendingGesture.until){
        pendingGesture=null;return;
      }
      if(active||!ReachyDevice.headReady||ReachyDevice.headBusy||performance.now()-lastGesture<1400){
        gestureTimer=setTimeout(tryGesture,180);return;
      }
      const command=pendingGesture.kind;pendingGesture=null;lastGesture=performance.now();
      gestureWork=ReachyDevice.headAction(command).catch(()=>{}).finally(()=>{gestureWork=null;});
    }
    tryGesture();
  }
  let lastBeat=-Infinity, beatSide='left';
  function speechMotion(records){
    const voice=records.at(-1),now=performance.now();
    if(!prefs?.gestures||active||now<paperUntil||inCheckIn()||!ReachyDevice.headReady||ReachyDevice.headBusy||
       voice?.state!=='playing'||!voice.articulating||voice.purpose!=='conversation'||
       now-Math.max(lastBeat,lastGesture)<1400)return;
    lastBeat=now;beatSide=beatSide==='left'?'right':'left';
    gestureWork=ReachyDevice.headAction('speech_beat/'+voice.id+'/'+beatSide)
      .catch(e=>{if(!e.message.includes('paused'))warning(e.message);})
      .finally(()=>{gestureWork=null;});
  }
  function acknowledge(){gesture('listen_cue');}
  function spokenReplyStarted(prompt=''){
    const social=/^(?:(?:oh|well)[, ]+)?(?:thank(?:s| you)(?: so much)?|muchas gracias|gracias|merci|धन्यवाद|शुक्रिया)[!. ,।]*$/iu;
    gesture(social.test(prompt.trim())?'happy_cue':'reply_cue');
  }
  async function spokenCue(locale){
    if(!prefs?.spoken_cue||!$('chatSpeak').checked||inCheckIn())return;
    const line={es:'Te escucho.',hi:'मैं सुन रही हूँ।'}[locale.split('_')[0]]||'I’m listening.';
    await speak(line,locale);
  }
  async function route(prompt,locale,spoken){
    if(!ReachyDevice.enabled||careUI.session)return false;
    const epoch=voiceEpoch;
    const page=active?.kind==='document'?active:null;
    if(page&&/^(?:ok(?:ay)?|yes|sure|all right|here|here (?:it is|you go)|listo|sí|aquí está)[.! ,]*$/iu.test(prompt.trim()))return true;
    const previous=conversationHistory.findLast(turn=>turn.role==='user');
    // Keep repeated retries on the page path. A new subject or a cleared
    // history ends the association. No page text is needed for routing.
    const last=page||pageTurns.has(previous)?'Read this letter.':(previous?.content||'');
    const {task,subject,view}=await api('companion/intent',{text:prompt,previous_question:last.slice(0,300)});
    if(previewHold){
      const held=previewHold;
      previewHold=null;
      const locked=await held;
      if(task!=='document'&&locked&&!active&&ReachyDevice.headReady&&!ReachyDevice.headBusy)
        await ReachyDevice.holdPage(false).catch(e=>warning(e.message));
      paperUntil=0;
    }
    if(page&&task==='document'&&!page.cancelled)return true;
    if(page){cancel();if(task!=='chat')await page.finished;}
    if(epoch!==voiceEpoch||inCheckIn())return true;
    if(task==='chat'){
      paperUntil=0;
      if(spoken){
        attend();
        if(stream&&!playbackActive&&!inCheckIn()&&performance.now()-lastGesture>4500)gesture('listen_cue');
      }
      return false;
    }
    bubble('user',prompt);$('chatInput').value='';run(task,subject,locale,view,null,prompt);
    return true;
  }
  let floorIncident=null;
  function safetyUpdate(data){
    const i=data.incident;
    if(active?.incidentId&&(!i||i.id!==active.incidentId||i.state==='resolved')&&!active.cancelled)cancel();
    if(!i||i.state==='resolved'){floorIncident=null;floorTarget=null;floorTargetId=null;return;}
    if(floorTargetId!==i.id){floorTargetId=i.id;floorTarget=MonitorCore.fallViewBearing(i,monitor.frames.items,personTrack);}
    resetTurnContext();
    if(followUntil||followTimer||followWork)stopFollowing().catch(e=>warning(e.message));
    if(active&&active.kind!=='floor'&&!active.cancelled)cancel();
    // A supplemental view follows delivery; the check-in and its timeout run independently.
    if(prefs?.floor_followup&&monitor.enabled&&i.awaiting_response&&i.deadline&&i.attempt===1&&!active&&
       /fall|down/i.test(i.hazard||'')&&floorIncident!==i.id&&ReachyDevice.headReady&&!ReachyDevice.headBusy){
      floorIncident=i.id;run('floor','','en_US','floor',i.id);
    }
  }
  async function beginListening(){
    ensureFollowing();
    if(prefs?.listen_with_video&&oneShotMic){oneShotMic=false;ownsAudio=true;}
    if(prefs?.listen_with_video&&!conversationEnabled){
      await startRecording(true);
      ownsAudio=conversationEnabled;
      if(ownsAudio)monitorMessage('Video monitoring is on. '+listeningHint());
    }
  }
  async function endListening(){
    await stopFollowing(true);
    if(ownsAudio){ownsAudio=false;if(conversationEnabled)await stopAudioConversation();}
  }
  function beforeReminder(){
    if(prefs?.gestures&&ReachyDevice.headReady&&!ReachyDevice.headBusy&&!inCheckIn())
      ReachyDevice.headAction('cue').catch(()=>{});
  }
  function robotFramesFresh(){
    return ReachyDevice.headReady&&ReachyDevice.frameAge<1000&&stream?.active&&
      stream.getVideoTracks().some(t=>t.readyState==='live');
  }
  async function switchToReachy(reason, startup=false){
    if(handoff)return handoff;
    const epoch=monitor.epoch;
    const owner=()=>epoch===monitor.epoch&&!monitor.stopping&&(startup||monitor.enabled);
    const work=async()=>{
      if(!prefs?.camera_fallback)throw Error(reason+' Select Reachy camera and restart monitoring.');
      warning(reason+' Checking the Reachy camera.');
      const end=performance.now()+9000;
      await stopFollowing(true,true);
      while(owner()&&(ReachyDevice.headBusy||!robotFramesFresh())&&performance.now()<end)await delay(80);
      if(!owner())return;
      if(ReachyDevice.headBusy||!robotFramesFresh())throw Error(reason+' No verified Reachy view is available.');
      // Complete the switch before optional recentering. An open incident keeps its owner and timeout.
      releaseFixed();monitor.lastGrey=null;
      if($('fixedCamera'))$('fixedCamera').disabled=true;
      if($('listFixedCameras'))$('listFixedCameras').disabled=true;
      warning(reason+' Safety monitoring is using Reachy.');
      if(!inCheckIn()&&ReachyDevice.view!=='front')
        await ReachyDevice.headAction('follow_center').catch(e=>warning('Using Reachy. '+e.message));
    };
    handoff=work().finally(()=>{handoff=null;});
    return handoff;
  }
  function lostFixed(reason){
    if(handoff||!monitor.enabled||monitor.stopping)return;
    switchToReachy(reason).catch(e=>{
      if(!monitor.enabled||monitor.stopping)return;
      stopMonitoring().finally(()=>warning(e.message));
    });
  }
  async function safetyCamera(){
    const id=$('fixedCamera')?.value;
    if($('listFixedCameras'))$('listFixedCameras').disabled=true;
    if(!id){if($('fixedCamera'))$('fixedCamera').disabled=true;return;}
    let media,v;
    try{
      media=await navigator.mediaDevices.getUserMedia({audio:false,video:{deviceId:{exact:id},width:{ideal:1280},height:{ideal:720}}});
      v=document.createElement('video');v.muted=true;v.playsInline=true;v.srcObject=media;
      await v.play();
    }catch(error){
      media?.getTracks().forEach(t=>t.stop());
      const advice=error.name==='NotAllowedError'?'Allow camera access in your browser and retry.':'Check that it is connected and available.';
      await switchToReachy('The selected fixed safety camera could not open. '+advice,true);
      return;
    }
    fixed=media;fixedVideo=v;fixedLastFrame=performance.now();
    fixedFrames=new CameraFrameSource(media.getVideoTracks()[0],()=>captureHiddenCameraFrame(true));
    function frameArrived(){
      if(v!==fixedVideo)return;
      fixedLastFrame=performance.now();
      v.requestVideoFrameCallback(frameArrived);
    }
    if(v.requestVideoFrameCallback)v.requestVideoFrameCallback(frameArrived);
    media.getVideoTracks()[0].onended=()=>{if(v===fixedVideo)lostFixed('The fixed safety camera disconnected.');};
    $('fixedCamera').disabled=true;
  }
  function safetyView(){
    if(handoff)return null;
    if(fixedVideo?.requestVideoFrameCallback&&performance.now()-Math.max(fixedLastFrame,fixedFrames?.arrived||0)>3000){
      lostFixed('The fixed safety camera stopped delivering frames.');
      return null;
    }
    if(fixedFrames?.frame&&(document.hidden||performance.now()-fixedLastFrame>1000))
      return performance.now()-fixedFrames.arrived<1000?fixedFrames.frame:null;
    return fixedVideo||$('video');
  }
  function releaseFixed(){
    fixedFrames?.close();fixedFrames=null;
    if(fixed)for(const t of fixed.getTracks()){t.onended=null;t.stop();}
    if(fixedVideo){fixedVideo.pause();fixedVideo.srcObject=null;}
    fixed=null;fixedVideo=null;if($('fixedCamera'))$('fixedCamera').disabled=false;
    if($('listFixedCameras'))$('listFixedCameras').disabled=false;
  }
  async function listCameras(){
    const list=$('fixedCamera');
    const devices=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput'&&d.deviceId);
    if(monitor.starting||monitor.enabled||monitor.stopping||list.disabled)return;
    const saved=list.value;
    list.replaceChildren(new Option('Reachy camera',''),...devices.map((d,i)=>new Option(d.label||`Mac camera ${i+1}`,d.deviceId)));
    if(saved&&!devices.some(d=>d.deviceId===saved))list.add(new Option('Selected fixed camera unavailable',saved));
    list.value=saved;
  }
  async function authorizeFixedCamera(){
    const message=$('robotConfigStatus');
    try{
      await listCameras();
      if($('fixedCamera').options.length===1){
        message.textContent='Allow camera access in Chrome to see cameras connected to the Mac.';
        const permission=navigator.mediaDevices.getUserMedia({video:true,audio:false}).then(async preview=>{
          preview.getTracks().forEach(track=>track.stop());
          await listCameras();
        });
        await Promise.race([permission,delay(7000)]);
        if($('fixedCamera').options.length===1)return;
      }
      message.textContent=$('fixedCamera').options.length>1?'Choose the fixed safety camera and save settings.':'No additional camera was found.';
    }catch(e){message.textContent='Camera access: '+e.message;}
  }
  function bindVolume(device){
    const slider=$(device+'Level'),label=$(device+'Percent'),path='companion/volume/'+device;
    let revision=0,pending=Promise.resolve(),writes=0;
    function show(value){
      slider.value=value;label.textContent=value+'%';slider.setAttribute('aria-valuetext',value+' percent');
    }
    async function refresh(){
      if(writes)return;
      const version=++revision;
      try{
        const result=await api(path);
        if(version===revision){show(result.volume);slider.disabled=false;}
      }catch(e){if(version===revision){label.textContent='Unavailable';slider.disabled=true;}}
    }
    slider.oninput=()=>{revision++;show(slider.value);};
    slider.onchange=()=>{
      const volume=Number(slider.value),version=++revision;writes++;
      pending=pending.then(async()=>{
        try{
          const applied=await api(path,{volume});
          if(version===revision){show(applied.volume);$('volumeMessage').textContent='';}
        }catch(e){$('volumeMessage').textContent=e.message;label.textContent='Read current levels to retry';}
        finally{writes--;}
      });
    };
    return refresh;
  }
  async function initialize(){
    if(!(await ReachyDevice.settings).enabled)return;
    prefs=await api('companion/preferences');
    const panel=$('reachyStatus').closest('section');
    panel.insertAdjacentHTML('beforeend',`
      <div class="controls"><button type="button" id="askOnce">Ask one question</button></div>
      <p id="listeningHint" role="status"></p><p id="viewWarning" role="status"></p>
      <fieldset class="speakerLevels"><legend>Speaker volume</legend>
        <label for="reachyLevel">Reachy <output id="reachyPercent" for="reachyLevel"></output></label>
        <input type="range" id="reachyLevel" min="0" max="100" step="1" disabled>
        <label for="macLevel">Mac Studio <output id="macPercent" for="macLevel"></output></label>
        <input type="range" id="macLevel" min="0" max="100" step="1" disabled>
        <small>Changes the device volume. Choose the speaker for replies in Companion settings.</small>
        <button type="button" class="secondary" id="refreshVolume">Read current levels</button>
        <span id="volumeMessage" role="status"></span>
      </fieldset>
      <div class="controls"><label>Room task <select id="roomKind"><option value="find">Find an object</option><option value="document">Read or position a document</option><option value="remember">Remember a place</option><option value="changes">Check what changed</option><option value="floor">Look toward the floor</option></select></label>
      <label id="subjectLabel">Object or place <input id="roomSubject" maxlength="80" placeholder="e.g. my glasses"></label>
      <label id="viewLabel" hidden>View to remember <select id="roomView"><option value="front">Front</option><option value="left">Left</option><option value="right">Right</option></select></label>
      <button id="roomRun" type="button">Run room task</button><button id="roomCancel" class="secondary" disabled>Stop room task</button></div>
      <p id="roomTaskStatus" role="status"></p>
      <details><summary>Companion settings</summary>
      <div class="controls"><label>Companion name <input id="robotName" maxlength="32" required></label>
      <label>Spoken replies <select id="robotSpeaker"><option value="reachy">Reachy speaker</option><option value="mac">Mac Studio speaker</option></select></label>
      <label>Safety camera <select id="fixedCamera"><option value="">Reachy camera</option></select></label><button id="listFixedCameras" type="button" class="secondary">Find attached cameras</button></div>
      <label><input type="checkbox" id="robotListen"> Start audio conversation with video monitoring</label>
      <label><input type="checkbox" id="robotGestures"> Gentle head and antenna gestures</label>
      <label><input type="checkbox" id="robotCue"> Spoken acknowledgment before the first reply</label>
      <label><input type="checkbox" id="robotFace"> Follow the speaker during conversation</label>
      <label><input type="checkbox" id="robotWalk"> Follow a person walking during monitoring, including in silence</label>
      <label><input type="checkbox" id="robotFallback"> Use Reachy if the selected fixed safety camera disconnects</label>
      <label><input type="checkbox" id="robotScan"> Look left and right when an object is missing from the front view</label>
      <label><input type="checkbox" id="robotFloor"> Take an additional floor view after a fall check-in is delivered</label>
      <div class="controls"><button id="robotSave">Save settings</button><button id="roomRecheck" class="secondary">Confirm current room view</button>
      <button id="roomForget" class="secondary">Forget saved objects and places</button></div>
      <p id="robotConfigStatus" role="status"></p></details>`);
    const fields={listen_with_video:'robotListen',gestures:'robotGestures',spoken_cue:'robotCue',face_speaker:'robotFace',walk_follow:'robotWalk',camera_fallback:'robotFallback',scan:'robotScan',floor_followup:'robotFloor'};
    function render(){
      $('reachyHeading').textContent=prefs.name+' · Reachy Mini';
      $('robotName').value=prefs.name;$('robotSpeaker').value=prefs.speaker;
      for(const [key,id] of Object.entries(fields))$(id).checked=prefs[key];
      updateListeningHint();
      $('chatStatus').textContent=conversationEnabled?listeningHint():'Start audio conversation to listen, or ask one question above.';
    }
    render();
    api('reachy/calibration').then(value=>{calibration=value;}).catch(()=>{});
    $('askOnce').onclick=async()=>{
      $('askOnce').disabled=true;
      try{await askOnce();updateListeningHint();}
      catch(e){warning(e.message);}
      finally{$('askOnce').disabled=false;}
    };
    const refreshers=['reachy','mac'].map(bindVolume);
    const refreshVolumes=()=>Promise.all(refreshers.map(refresh=>refresh()));
    $('refreshVolume').onclick=refreshVolumes;
    window.addEventListener('focus',refreshVolumes);refreshVolumes();
    $('listFixedCameras').onclick=authorizeFixedCamera;
    const savedCamera=localStorage.getItem('ziggy.fixedCamera');
    if(savedCamera){$('fixedCamera').add(new Option('Saved fixed camera',savedCamera));$('fixedCamera').value=savedCamera;}
    listCameras().catch(()=>{});
    $('autoSpeak').checked=false;$('autoSpeak').disabled=true;
    $('robotSave').onclick=async()=>{
      try{
        const input={name:$('robotName').value,speaker:$('robotSpeaker').value};
        for(const [key,id] of Object.entries(fields))input[key]=$(id).checked;
        const renamed=prefs.name!==input.name;
        prefs=await api('companion/preferences',input);
        if(renamed||(!prefs.face_speaker&&!prefs.walk_follow))await stopFollowing();
        if(renamed)resetTurnContext();
        localStorage.setItem('ziggy.fixedCamera',$('fixedCamera').value);render();
        $('robotConfigStatus').textContent='Settings saved on this Mac.';
      }catch(e){$('robotConfigStatus').textContent=e.message;}
    };
    $('roomKind').onchange=()=>{const kind=$('roomKind').value;$('subjectLabel').hidden=!['find','remember','changes'].includes(kind);$('viewLabel').hidden=kind!=='remember';};
    $('roomRun').onclick=()=>run($('roomKind').value,$('roomSubject').value.replace(/^(?:my|the)\s+/i,''),responseLocale(),$('roomView').value);
    $('roomCancel').onclick=()=>{cancel();status('Stopping room task and returning to the monitoring view…');};
    $('roomRecheck').onclick=async()=>{try{const r=await ReachyDevice.headAction('recheck');warning(r.imu?'Room view confirmed.':'Room view confirmed; tilt sensor unavailable.');}catch(e){warning(e.message);}};
    $('roomForget').onclick=async()=>{if(confirm('Forget the companion’s saved object locations and named views?')){await api('companion/forget',{});status('Saved objects and places cleared.');}};
  }
  document.addEventListener('DOMContentLoaded',()=>initialize().catch(e=>{const el=$('reachyStatus');if(el)el.textContent=e.message;}));
  return {run,route,ensureFollowing,speechMotion,spokenCue,spokenReplyStarted,acknowledge,cancel,safetyUpdate,beforeReminder,hearStart,hearLevel,attend,stopFollowing,listeningHint,updateListeningHint,safetyCamera,safetyView,releaseFixed,beginListening,endListening,
    get fixedVideo(){return fixedVideo;},get fixedFrameSource(){return fixedFrames;},get waiting(){return performance.now()<reserveUntil;},get busy(){return !!active;}};
})();
