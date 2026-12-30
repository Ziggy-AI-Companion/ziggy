/* Run after monitor-core.js in a JavaScript engine; no DOM or media needed. */
globalThis.runMonitorCoreTests=function(){
  const {FloatRing,TimedBuffer,SpeechGate,differentSource}=MonitorCore;
  let checks=0;const assert=(ok,message)=>{if(!ok)throw Error(message);checks++;};
  const ring=new FloatRing(10);for(let i=0;i<10000;i++)ring.push(new Float32Array([i,i,i]));
  assert(ring.bytes===40&&ring.count===10,'Audio ring allocation must remain fixed');
  ring.push(new Float32Array(100).fill(7));assert(ring.data.every(n=>n===7),'Oversized audio chunk keeps newest samples');
  const frames=new TimedBuffer(30,3,100);
  for(let i=0;i<20;i++)frames.push({timestamp:i,bytes:30,id:i});
  assert(frames.items.length===3&&frames.bytes===90,'Frame byte/count bounds');
  frames.prune(60);assert(frames.items.length===0&&frames.bytes===0,'Expired frames released');
  frames.push({timestamp:60,bytes:101});assert(frames.items.length===0,'Oversized frame rejected');
  for(let i=0;i<3;i++)frames.push({timestamp:61+i,bytes:20,id:i});
  assert(frames.select(1,63)[0].id===2,'Latest frame selected');
  assert(frames.select(3,63).map(f=>f.id).join(',')==='0,1,2','Context preserves frame order');
  frames.clear();assert(frames.bytes===0,'Clear releases frame references');
  const gate=new SpeechGate(1000,.02),silence=new Float32Array(100),voice=new Float32Array(100).fill(.1);
  for(let i=0;i<100;i++)assert(gate.feed(silence).clip===null,'Silence cannot form a speech clip');
  assert(gate.bytes<=1600,'Pre-roll stays bounded during silence');
  for(let i=0;i<6;i++)gate.feed(voice);
  let clip=null;for(let i=0;i<9;i++)clip=gate.feed(silence).clip||clip;
  assert(clip instanceof Float32Array&&clip.length<=2000,'Speech closes after silence');
  for(let i=0;i<6;i++)gate.feed(voice);
  assert(gate.feed(voice,true).clip===null&&!gate.open&&gate.bytes===0,'Speaker suppression discards speech segment');
  let longest=0;for(let i=0;i<200;i++){const c=gate.feed(voice).clip;if(c)longest=Math.max(longest,c.length);}
  assert(longest<=8100&&gate.bytes<=33000,'Long speech is segmented within the cap');
  assert(differentSource(-35,30,true),'A clear change in speaker direction is detected');
  assert(!differentSource(-35,30,false),'A new conversation can start anywhere in the room');
  assert(!differentSource(null,70,true)&&!differentSource(-80,undefined,true),'Missing direction is neutral');
  assert(!differentSource(12,23,true),'Small head and speaker movements are tolerated');
  const {TurnEndDetector,firstSentenceLength}=MonitorCore;
  const rate=1000,quiet=new Float32Array(100),talk=new Float32Array(100).fill(.1);
  const turn=new TurnEndDetector(rate,{pause:.9});
  for(let i=0;i<30;i++)assert(!turn.feed(quiet).end,'Initial silence must not submit an empty turn');
  for(let i=0;i<5;i++)turn.feed(talk);
  for(let i=0;i<5;i++)assert(!turn.feed(quiet).end,'Short thinking pause stays inside turn');
  turn.feed(talk);
  for(let i=0;i<8;i++)assert(!turn.feed(quiet).end,'Resumed speech resets pause countdown');
  const ended=turn.feed(quiet);assert(ended.end&&ended.hasSpeech,'Speech plus sufficient pause ends turn');
  assert(ended.start>0&&ended.stop<turn.total,'Trim leading wait and long endpoint silence');
  assert(!turn.feed(quiet).end,'Endpoint must fire only once');
  const noise=new TurnEndDetector(rate,{maxSeconds:1});let stopped;
  for(let i=0;i<10;i++)stopped=noise.feed(quiet);
  assert(stopped.end&&!stopped.hasSpeech,'No-speech deadline discards instead of hallucinating a question');
  const brief=new TurnEndDetector(rate,{pause:.5});brief.feed(talk);
  for(let i=0;i<10;i++)assert(!brief.feed(quiet).end,'Brief click or noise cannot count as an utterance');
  const long=new TurnEndDetector(rate,{maxSeconds:1});
  for(let i=0;i<9;i++)long.feed(talk);
  assert(long.feed(talk).end,'Continuous speech must respect recording cap');
  assert(firstSentenceLength('The value is approximately 3.14 units')===0,'Decimal must not trigger speech chunk');
  assert(firstSentenceLength('A complete sentence is ready. Still generating')>0,'Completed sentence can stream');
  assert(firstSentenceLength('यह एक स्थानीय उत्तर है। आगे')>0,'Hindi sentence boundary can stream');
  const session=new MonitorCore.SessionTurns(1000,{pause:.9});
  let silentClip=false;for(let i=0;i<10000;i++)silentClip=!!session.feed(quiet).clip||silentClip;assert(!silentClip,'Indefinite silence cannot emit audio');
  assert(session.bytes<=1600,'Indefinite silence has bounded memory');
  session.feed(talk);assert(session.feed(talk).start,'Sustained speech starts turn');
  for(let i=0;i<5;i++)session.feed(talk);
  let emitted;for(let i=0;i<9;i++)emitted=session.feed(quiet).clip||emitted;
  assert(emitted instanceof Float32Array,'Pause emits one bounded utterance');
  assert(emitted.length<=20000,'Submitted audio respects 20-second API cap');
  function shortOnset(playback,gap){
    const turns=new MonitorCore.SessionTurns(1000,{shortAddress:true});
    const voiced=new Float32Array(65).fill(.15);
    turns.feed(voiced,playback);turns.feed(new Float32Array(gap),playback);
    return turns.feed(voiced,playback).start;
  }
  assert(shortOnset(false,40),'A soft two-syllable name can begin a turn');
  assert(!shortOnset(false,80),'Isolated room sounds do not accumulate into speech');
  assert(!shortOnset(true,40),'Speaker playback keeps the original interruption threshold');
  function roomTest(level,ambient,playback,checking){
    const turns=new MonitorCore.SessionTurns(1000,{shortAddress:true});
    const chunk=x=>new Float32Array(10).fill(x);
    for(let i=0;i<100;i++)turns.feed(chunk(ambient));
    let started=false,clip;
    for(let i=0;i<40;i++)started=turns.feed(chunk(level),playback,checking).start||started;
    for(let i=0;i<110;i++)clip=turns.feed(chunk(ambient),false,checking).clip||clip;
    return !!(started&&clip);
  }
  assert(roomTest(.008,.001,false,false),'Quiet question across a quiet room');
  assert(roomTest(.008,.001,true,true),'Soft reply can begin during a check-in');
  assert(!roomTest(.008,.001,true,false),'Ordinary speaker playback still uses the interruption gate');
  assert(!roomTest(.008,.007,false,true),'Steady room noise cannot answer a check-in');
  assert(!roomTest(.002,.001,false,true),'Quiet background remains below the minimum');
  for(const checking of [false,true]){
    const turns=new MonitorCore.SessionTurns(16000,{shortAddress:true});
    let clips=0,endedAt=null,step=0;
    const send=(level,n)=>{
      for(let j=0;j<n;j++,step++){
        const {clip}=turns.feed(new Float32Array(160).fill(level),false,checking);
        if(clip){clips++;endedAt=step;}
      }
    };
    send(.001,100);send(.04,65);send(.007,40);
    assert(clips===0,'A short pause above the original noise level does not end an utterance');
    send(.025,40);send(.007,330);
    assert(clips===1&&endedAt<375,'A steady fan does not hold speech open or start another utterance');
    send(.05,65);send(.007,140);
    assert(clips===2,'The next question is heard over the same noise');
  }
  for(const rate of [16000,44100,48000]){
    const mic=new MonitorCore.SessionTurns(rate,{shortAddress:true,pause:.5});
    assert(!mic.probe(),'No probe before capture');
    for(let i=0;i<70;i++)mic.feed(new Float32Array(rate/100).fill(.04),true,true,true);
    const copy=mic.probe();
    assert(copy.length===7680&&Math.abs(copy[0]-.04)<.0001,'480 ms of recent local speech at 16 kHz');
    copy.fill(0);
    let answer;
    for(let i=0;i<55;i++)answer=mic.feed(new Float32Array(rate/100)).clip||answer;
    assert(answer?.length>rate*.7&&answer[0]>.039,'Probes never consume the start of an answer');
    assert(!mic.probe(),'No probe after turn end');
  }
  const echo=new MonitorCore.SessionTurns(1000,{bargeMultiplier:2});
  const leakage=new Float32Array(100).fill(.025);
  for(let i=0;i<30;i++)assert(!echo.feed(leakage,true).start,'Low residual playback must not interrupt');
  assert(!echo.feed(talk,true).start&&echo.feed(talk,true).start,'Interruption requires 200 ms of sustained stronger speech');
  const dense=Array.from({length:49},(_,i)=>({timestamp:i/4}));
  const selection=MonitorCore.temporalFrames(dense);
  assert(selection.length===10,'Sampler stays within visual budget');
  assert(selection[0].timestamp===0&&selection.at(-1).timestamp===12,'Retain context and latest frame');
  assert(selection.filter(f=>f.timestamp>=9).length===8,'Legacy recent-window sampler concentrates eight samples in the final three seconds');
  assert(selection.every((f,i)=>!i||f.timestamp>selection[i-1].timestamp),'No duplicate or reversed frames');
  assert(MonitorCore.temporalFrames(dense.slice(0,5)).length===5,'Sparse input preserves available evidence');
  const queue=new MonitorCore.ReviewQueue();
  for(let i=0;i<14;i++)queue.push({timestamp:i,bytes:10});
  assert(queue.next().map(f=>f.timestamp).join(',')==='0,1,2,3,4,5,6,7,8,9,10,11','Backlog batches bounded to twelve');
  assert(queue.next().at(-1).timestamp===11,'Failed review does not advance');
  queue.commit(11);
  assert(queue.next().map(f=>f.timestamp).join(',')==='11,12,13','One overlap, every remaining new sample retained');
  queue.commit(13);assert(queue.next().length===0,'All selected footage reviewed without gaps');
  queue.push({timestamp:14,bytes:10});queue.push({timestamp:15,bytes:10});
  assert(queue.next().map(f=>f.timestamp).join(',')==='13,14,15','Fresh evidence is not delayed to fill a batch');
  const boundedQueue=new MonitorCore.ReviewQueue(100,2);
  for(let i=0;i<3;i++)boundedQueue.push({timestamp:i,bytes:10});
  assert(!!boundedQueue.fault&&boundedQueue.items.length===2,'Overflow is visible, not silent eviction');
  return {checks,passed:true};
};
