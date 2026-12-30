const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const fs = require('node:fs');
require('../../vlm/monitor-core.js');
const source = fs.readFileSync(require.resolve('../../vlm/companion.js'), 'utf8');

function room() {
  let now=0;
  const video={readyState:4,videoWidth:1920,videoHeight:1080,currentTime:0};
  const elements={video,roomCancel:{},chatSpeak:{checked:true},roomTaskStatus:{}};
  const spoken=[], requests=[];
  const env={
    window:{addEventListener(){}}, MonitorCore, crypto:require('node:crypto'),
    $:id=>elements[id], stream:{}, monitor:{enabled:true}, safetyUI:{data:{}}, careUI:{},
    document:{addEventListener(){},createElement(){
      return {getContext:()=>({drawImage(){}}),toDataURL:(type,quality)=>{
        assert.equal(type,'image/jpeg');assert.equal(quality,.94);
        return 'frame'+video.currentTime;
      }};
    }},
    setTimeout:(fn,ms)=>{now+=ms;video.currentTime+=ms/1000;queueMicrotask(fn);},
    clearTimeout(){},performance:{now:()=>now}, playbackActive:false,voiceEpoch:0,
    ReachyDevice:{enabled:true,headReady:true,cameraImage:v=>v},
    recentTurn:()=>false,conversationHistory:[],bubble(){},
    speak:async line=>{spoken.push(line);},
    api:async (path,body)=>{
      if(path==='companion/intent')return {task:'chat'};
      assert.equal(path,'companion/inspect');requests.push(body);
      return requests.length===1?{status:'partial',issue:'blur',text:'Hold still.'}:
        {status:'readable',issue:'clear',text:'Library hours'};
    }
  };
  const companion=vm.runInNewContext(source+'\nCompanion;',env);
  return {env,companion,spoken,requests,read:()=>companion.run('document','','en_US','front',null,'Read this letter.')};
}

test('the reader requests two new views per attempt and one guided retry',async()=>{
  const r=room();
  assert.equal(await r.read(),'Library hours');
  assert.deepEqual(r.spoken,['Hold still.','Library hours']);
  assert.equal(r.requests.length,2);
  assert.equal(new Set(r.requests.flatMap(req=>[req.frame,req.second_frame])).size,4);
  assert.equal(r.companion.busy,false);
});

test('a check-in takes priority during a page retry',async()=>{
  const r=room();
  r.env.speak=async line=>{r.spoken.push(line);r.env.safetyUI.data.incident={id:'1',state:'checking'};};
  assert.equal(await r.read(),null);
  assert.deepEqual(r.spoken,['Hold still.']);
  assert.equal(r.requests.length,1);
  assert.equal(r.companion.busy,false);
});

test('a different question stops the old page from talking over the new reply',async()=>{
  const r=room();
  let routed;
  r.env.speak=async line=>{r.spoken.push(line);routed=await r.companion.route('What time is it?','en_US',true);};
  assert.equal(await r.read(),null);
  assert.equal(routed,false);
  assert.deepEqual(r.spoken,['Hold still.']);
  assert.equal(r.requests.length,1);
  assert.equal(r.companion.busy,false);
});

test('a failed camera request produces a spoken cue, with no retry loop',async()=>{
  const r=room();
  r.env.api=async()=>{throw Error('Camera unavailable');};
  assert.equal(await r.read(),null);
  assert.equal(r.spoken.length,1);
  assert.match(r.spoken[0],/show me again/i);
});

test('reading owns the current head pose through a silent recapture and releases it',async()=>{
  const r=room(),commands=[];
  r.env.ReachyDevice.holdPage=async flag=>commands.push(flag);
  r.env.api=async(path,body)=>{
    assert.equal(path,'companion/inspect');
    r.requests.push(body);
    return r.requests.length===1?{status:'partial',issue:'unstable',text:'Show me again.'}:
      {status:'readable',issue:'rectified',text:'Library hours'};
  };
  assert.equal(await r.read(),'Library hours');
  assert.deepEqual(r.spoken,['Library hours']);
  assert.deepEqual(commands,[true,true,false]);
  assert.ok(r.requests[0].retry_motion&&!r.requests[1].retry_motion);
  assert.equal(r.requests.length,2);
  assert.ok(r.requests.every(r=>!r.preview&&!r.prompt));
});

test('a camera failure and a safety interruption both release the page hold',async()=>{
  for(const fail of [true,false]){
    const r=room(),commands=[];
    r.env.ReachyDevice.holdPage=async flag=>commands.push(flag);
    r.env.api=async()=>{
      if(fail)throw Error('Camera unavailable');
      r.env.safetyUI.data.incident={id:'x',state:'checking'};
      return {issue:'clear',status:'readable',text:'do not speak this'};
    };
    assert.equal(await r.read(),null);
    assert.deepEqual(commands,[true,false]);
    assert.ok(!r.spoken.includes('do not speak this'));
    assert.equal(r.companion.busy,false);
  }
});
