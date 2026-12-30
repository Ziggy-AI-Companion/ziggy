// Exercise both browser entry points' shared audio controller without any device.
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const test=require('node:test'),assert=require('node:assert/strict');

function setup(){
  const calls=[], elements={}, clock={now:0};
  const room=vm.createContext({
    window:{addEventListener(){}},action(){},performance:{now:()=>clock.now},
    $:name=>elements[name]??={style:{}}, bounded:(id,min,max,d)=>d,
    ReachyDevice:{enabled:true,settings:{enabled:true}}, Companion:{hearStart(){},updateListeningHint(){},safetyUpdate(){}},
    btoa, api:async (route,body)=>{calls.push({route,body});return {stopped:true};},
    monitor:{enabled:false,reviewQueue:{lag:()=>0,items:[]}},monitorNow:()=>0,
  });
  const run=code=>vm.runInContext(code,room);
  for(const file of ['monitor-core.js','conversation.js','safety.js']){
    run(fs.readFileSync(path.join(__dirname,'../../vlm',file),'utf8'));
  }
  run(`conversationEnabled=true;
    sessionCapture=new MonitorCore.SessionTurns(48000,{shortAddress:true});
    const utterance={id:'a'.repeat(24),output:'reachy',state:'playing',purpose:'safety',announcement_id:'a1'};
    safetyUI.data={incident:{id:'open',announcement_id:'a1',awaiting_response:true}};
    const feed=()=>handleSessionAudio(new Float32Array(480).fill(.045));`);
  return {calls,room,run,clock};
}

test('Reachy checks for speech before end-of-turn without discarding audio or cancelling vision',async()=>{
  const {calls,run,clock}=setup();
  await run('maybeResumeConversation({speaking:true,speech_records:[utterance]})');
  for(let i=0;i<60;i++){clock.now+=10;run('feed()');}
  await new Promise(setImmediate);
  assert.equal(calls.length,1);
  assert.equal(calls[0].route,'speech/interrupt');
  assert.equal(calls[0].body.incident_id,'open');
  assert.equal(calls[0].body.speech_id,'a'.repeat(24));
  assert.equal(run('sessionCapture.samples'),28800);
  assert.equal(run('probeTarget'),null);
  const pcm=Buffer.from(calls[0].body.audio,'base64');
  assert.equal(pcm.readUInt32LE(24),16000);
  assert(pcm.length>=9644&&pcm.length<=15404);
});

test('an interrupted check-in waits for a reply without replay or an audio error',async()=>{
  const {calls,run,room}=setup();
  room.api=async route=>{calls.push(route);return {enabled:false,incident:{
    id:'open',state:'checking',announcement_id:'a1',announcement:null,awaiting_response:true}};};
  await run(`safetyUI.delivery={id:'open',announcement:'a1',speechId:utterance.id};
    observeSafety({safety_protocol:9,speech_records:[{...utterance,state:'interrupted',interrupted_for_input:true}]})`);
  assert.deepEqual(calls,['safety']);
  assert.equal(run('safetyUI.audioError'),null);
  assert.equal(run('safetyUI.delivery'),null);
  assert.equal(run('safetyUI.data.incident.awaiting_response'),true);
});

test('first safety question takes a fresh mic turn, even over ongoing room noise',()=>{
  const {run}=setup();
  run("safetyUI.data={incident:null}; for(let i=0;i<250;i++)feed()");
  assert.equal(run('sessionCapture.samples'),120000);
  assert.equal(run('captureIncident'),null);
  run("const incoming={incident:{id:'new',state:'checking',announcement_id:'a2',awaiting_response:true}};renderSafety(incoming)");
  assert.equal(run('sessionCapture.samples'),0);
  run("for(let i=0;i<55;i++)feed();renderSafety(incoming)");
  assert.equal(run('captureIncident'),'new');
  assert.equal(run('sessionCapture.samples'),26400);
  assert.equal(run('sessionCapture.detector.maxSeconds'),5);
  // Polls and a repeat question for this same event must not cut off the reply.
  run("renderSafety({incident:{...incoming.incident,announcement_id:'a3'}})");
  assert.equal(run('sessionCapture.samples'),26400);
});

test('after an unanswered alert the next voice turn still belongs to that incident',()=>{
  const {run}=setup();
  run("renderSafety({incident:{id:'active',state:'alert',awaiting_response:false,late_reply_after:50}})");
  run("for(let n=0;n<25;n++)feed()");
  assert.equal(run('captureIncident'),'active');
  assert.equal(run('sessionCapture.detector.maxSeconds'),5);
  run("renderSafety({incident:{id:'active',state:'resolved',awaiting_response:false}});sessionCapture.reset();for(let n=0;n<25;n++)feed()");
  assert.equal(run('captureIncident'),null);
});

test('Reachy reviews video while the microphone is busy, but yields once to a completed turn',async()=>{
  const {calls,run,room,clock}=setup();
  room.api=async route=>{
    calls.push(route);
    if(route==='safety')return {enabled:true,health:'active',incident:null};
    if(route==='safety/review')return {job:77};
    throw Error(route);
  };
  room.monitorBusy=()=>false;room.localBusy=false;room.phase='ready';
  run("monitor.enabled=true;monitor.reviewQueue={lag:()=>6,items:[],next:()=>[{timestamp:-6},{timestamp:-5}]};$('safetyEnabled').checked=true;for(let i=0;i<30;i++)feed()");
  clock.now=6250;
  const review="observeSafety({safety_protocol:9,speech_records:[],phase:'ready',model:'test',speaking:false})";
  assert.equal(await run(review),true);
  assert.ok(calls.includes('safety/review'));
  run("monitor.pendingQuestion={spoken:true,prompt:'Question'};safetyUI.reviewJob=null");
  clock.now+=9000;
  assert.equal(await run(review),false);
  assert.equal(await run(review),true);
  assert.equal(calls.filter(c=>c==='safety/review').length,2);
});

test('an unanswered incident cannot hold video work for eight seconds of background sound',async()=>{
  const {calls,run,room,clock}=setup();
  const incident={id:'open',state:'alert',awaiting_response:false,late_reply_after:1,announcement_id:'a1'};
  room.api=async route=>{
    calls.push(route);
    if(route==='safety')return {enabled:true,health:'active',incident};
    if(route==='safety/review')return {job:88};
    throw Error(route);
  };
  room.monitorBusy=()=>false;room.localBusy=false;room.phase='ready';
  run("monitor.enabled=true;monitor.reviewQueue={lag:()=>5.3,items:[],next:()=>[{timestamp:-5.3},{timestamp:-5}]};$('safetyEnabled').checked=true;for(let i=0;i<30;i++)feed()");
  clock.now=5550;
  assert.equal(await run("observeSafety({safety_protocol:9,speech_records:[],phase:'ready',model:'test',speaking:false})"),true);
  assert.deepEqual(calls,['safety','safety/review']);
  assert.equal(run('captureIncident'),'open');
  assert.ok(run('sessionCapture.detector'));
});

test('a loud steady sound after speech neither joins turns nor hides later quiet replies',()=>{
  const {run}=setup();
  for(const check of [false,true]){
    const endTimes=run(`(()=>{
      const turns=new MonitorCore.SessionTurns(16000,{shortAddress:true}), ends=[];
      let time=0;
      function send(volume,n){
        for(let i=0;i<n;i++,time++){
          const result=turns.feed(new Float32Array(160).fill(volume),false,${check});
          if(result.clip)ends.push(time/100);
        }
      }
      send(.001,100);send(.09,55);send(.021,450);
      send(.08,45);send(.021,400);
      send(.001,150);send(.009,60);send(.001,160);
      return ends;
    })()`);
    assert.equal(endTimes.length,3);
    assert.ok(endTimes[0]<3&&endTimes[1]<8&&endTimes[2]<14);
  }
});

test('no probes during greetings, reminders, Mac playback, or idle listening',async()=>{
  for(const state of ["{...utterance,purpose:'conversation',startup_greeting:true}",
                      "{...utterance,purpose:'reminder'}","{...utterance,output:'mac'}","null"]){
    const {calls,run,clock}=setup();
    await run('maybeResumeConversation({speaking:true,speech_records:['+state+']})');
    for(let i=0;i<60;i++){clock.now+=10;run('feed()');}
    assert.equal(calls.length,0);
  }
});
