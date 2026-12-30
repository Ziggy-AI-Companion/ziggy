// Hardware-free checks of the actual monitoring owner's readiness checks.
const fs=require('node:fs'), path=require('node:path'), vm=require('node:vm');
const assert=require('node:assert/strict'), test=require('node:test');
require('../../vlm/monitor-core.js');
const js=fs.readFileSync(path.resolve(__dirname,'../../vlm/monitoring.js'),'utf8');
function room(){
  let clock=0;
  const sends=[],now=Date.now()/1000,track={readyState:'live',muted:false};
  const device={headReady:true,monitorId:'wake',frameAge:200,count:8,
    stats:async()=>({connected:true,audio:{packetsReceived:device.count}})};
  const s={model:'local',models:{vision:'vision',conversation:'conversation'},asr_ready:true,phase:'ready'};
  const review={health:'active',enabled:true,last_review:now,last_assessment:{observed_through:now}};
  const ctx=vm.createContext({
    MonitorCore,performance:{now:()=>clock},ReachyDevice:device,stream:{active:true},safetyUI:{data:review},
    conversationEnabled:true,audioPausedByVoice:false,micNode:{},micContext:{state:'running'},
    micStream:{getAudioTracks:()=>[track]},playbackActive:false,voicePending:false,isMicActive:()=>false,
    chatJob:null,chatSpeech:null,careUI:{reminders:[]},$:()=>({checked:true,value:'reachy'}),
    api:async(route,body)=>{sends.push([route,body.monitor_id]);return {speech_id:'line'};},
  });
  const ctrl=vm.runInContext(js.slice(0,js.indexOf('function eventRecord'))+'\n({monitor,greetWhenReady})',ctx);
  const mon=ctrl.monitor;
  mon.enabled=true;mon.wake={id:'wake',started:now-1,attempts:0,next:0};mon.frames.items.push({timestamp:now});
  const tick=()=>{clock+=400;return ctrl.greetWhenReady(s);};
  return {tick,sends,mon,device,track,review,s,ctx};
}

test('the greeting waits for new mic packets and then plays once',async()=>{
  const r=room();
  await r.tick();await r.tick();
  assert.equal(r.sends.length,0);
  r.device.count++;
  await r.tick();
  r.s.speech_records=[{id:'line',state:'playing',robot_playback_at:1}];
  r.device.count++;await r.tick();await r.tick();
  assert.deepEqual(r.sends,[['reachy/ready','wake']]);
});

test('missing devices, stale frames, disabled speech, and higher-priority turns keep startup quiet',async()=>{
  for(const change of [
    r=>r.device.headReady=false, r=>r.device.frameAge=6000, r=>r.device.monitorId='other',
    r=>r.ctx.micContext.state='suspended',r=>r.track.muted=true,r=>r.ctx.conversationEnabled=false,
    r=>r.ctx.$=()=>({checked:false}),r=>r.s.asr_ready=false,r=>r.s.models.vision=null,
    r=>r.s.models.conversation=null,r=>r.s.phase='error',r=>r.review.last_assessment.observed_through-=4,
    r=>r.review.incident={state:'checking'},r=>r.review.incident={state:'alert'},
    r=>r.mon.reviewQueue.fault='stalled',r=>r.ctx.chatJob='active',r=>r.ctx.careUI.reminders=[{spoken:false}]
  ]){
    const r=room();
    await r.tick();r.device.count++;change(r);await r.tick();
    assert.equal(r.sends.length,0,String(change));
  }
});

test('a delayed network result cannot greet after stopping',async()=>{
  const r=room();await r.tick();
  r.device.stats=async()=>{r.mon.wake=null;return {connected:true,audio:{packetsReceived:200}};};
  await r.tick();assert.equal(r.sends.length,0);
});

test('room speech does not delay the readiness line',async()=>{
  const r=room();r.ctx.isMicActive=()=>true;r.ctx.voicePending=true;
  await r.tick();r.device.count++;await r.tick();
  assert.deepEqual(r.sends,[['reachy/ready','wake']]);
});
