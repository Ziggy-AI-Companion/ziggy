/* Pure bounded buffers and speech segmentation, shared by UI and tests. */
(function(root){
  'use strict';
  class FloatRing {
    constructor(capacity){this.data=new Float32Array(capacity);this.position=0;this.count=0;}
    push(samples){if(samples.length>=this.data.length){samples=samples.subarray(samples.length-this.data.length);this.position=0;this.count=0;}const first=Math.min(samples.length,this.data.length-this.position);this.data.set(samples.subarray(0,first),this.position);this.data.set(samples.subarray(first),0);this.position=(this.position+samples.length)%this.data.length;this.count=Math.min(this.data.length,this.count+samples.length);}
    get bytes(){return this.data.byteLength;}
  }
  class TimedBuffer {
    constructor(seconds,maxCount,maxBytes){this.seconds=seconds;this.maxCount=maxCount;this.maxBytes=maxBytes;this.items=[];this.bytes=0;}
    push(item){if(item.bytes>this.maxBytes)return;this.items.push(item);this.bytes+=item.bytes;this.prune(item.timestamp);}
    prune(now){while(this.items.length&&(this.items.length>this.maxCount||this.bytes>this.maxBytes||now-this.items[0].timestamp>this.seconds)){this.bytes-=this.items.shift().bytes;}}
    clear(){this.items=[];this.bytes=0;}
    select(count,now){this.prune(now);if(this.items.length<=count)return this.items.slice();if(count<=1)return this.items.slice(-1);const out=[];for(let i=0;i<count;i++)out.push(this.items[Math.round(i*(this.items.length-1)/(count-1))]);return out;}
  }
  class SpeechGate {
    constructor(rate,threshold=.018){this.rate=rate;this.threshold=threshold;this.pre=[];this.preCount=0;this.chunks=[];this.samples=0;this.voiced=0;this.silent=0;this.open=false;}
    reset(){this.pre=[];this.preCount=0;this.chunks=[];this.samples=0;this.voiced=0;this.silent=0;this.open=false;}
    get bytes(){return (this.preCount+this.samples)*4;}
    feed(chunk,suppressed=false){let square=0;for(const n of chunk)square+=n*n;const level=Math.sqrt(square/Math.max(1,chunk.length));if(suppressed){this.reset();return {level,clip:null};}const voiced=level>=this.threshold;if(!this.open){this.pre.push(chunk);this.preCount+=chunk.length;while(this.preCount>this.rate*.3&&this.pre.length>1)this.preCount-=this.pre.shift().length;if(!voiced)return {level,clip:null};this.open=true;this.chunks=this.pre;this.samples=this.preCount;this.pre=[];this.preCount=0;this.voiced=chunk.length;this.silent=0;}else{this.chunks.push(chunk);this.samples+=chunk.length;if(voiced){this.voiced+=chunk.length;this.silent=0;}else this.silent+=chunk.length;}
      if(this.samples>=this.rate*8||this.silent>=this.rate*.8){let clip=null;if(this.voiced>=this.rate*.3){clip=new Float32Array(this.samples);let offset=0;for(const part of this.chunks){clip.set(part,offset);offset+=part.length;}}this.reset();return {level,clip};}return {level,clip:null};}
  }
  // Counts samples, not wall-clock timers: browser scheduling jitter cannot end a turn.
  class TurnEndDetector {
    constructor(rate,{pause=.9,threshold=.018,minVoice=.25,maxSeconds=20}={}){
      Object.assign(this,{rate,pause,threshold,minVoice,maxSeconds});this.total=0;this.voiced=0;this.quiet=0;this.firstVoice=null;this.lastVoice=0;this.done=false;
    }
    feed(chunk){
      if(this.done)return {end:false,level:0};
      let power=0;for(const n of chunk)power+=n*n;
      const level=Math.sqrt(power/Math.max(1,chunk.length));this.total+=chunk.length;
      if(level>=this.threshold){if(this.firstVoice===null)this.firstVoice=this.total-chunk.length;this.voiced+=chunk.length;this.lastVoice=this.total;this.quiet=0;}
      else this.quiet+=chunk.length;
      const hasSpeech=this.voiced>=this.minVoice*this.rate;
      const end=(hasSpeech&&this.quiet>=this.pause*this.rate)||this.total>=this.maxSeconds*this.rate;
      this.done=end;
      return {end,hasSpeech,level,start:Math.max(0,(this.firstVoice??0)-Math.round(this.rate*.2)),stop:Math.min(this.total,this.lastVoice+Math.round(this.rate*.18))};
    }
  }
  class SessionTurns {
    constructor(rate,{pause=.9,threshold=.018,bargeMultiplier=1.7,shortAddress=false}={}){
      Object.assign(this,{rate,pause,threshold,bargeMultiplier,shortAddress});this.reset();
    }
    reset(){this.pre=[];this.preSamples=0;this.confirm=0;this.gap=0;this.detector=null;this.chunks=[];this.samples=0;this.tail=[];this.blockPower=0;this.blockSize=0;this.peak=0;}
    get bytes(){return (this.preSamples+this.samples)*4;}
    adaptPause(level,count){
      // A fan can turn on after speech starts. A fixed threshold then
      // treats the entire pause as speech. Measure 200 ms of steady sound
      // well below the voice peak before raising the endpoint threshold.
      this.blockPower+=level*level*count;this.blockSize+=count;
      if(this.blockSize<this.rate*.02)return;
      const rms=Math.sqrt(this.blockPower/this.blockSize);
      this.blockPower=0;this.blockSize=0;
      this.peak=Math.max(this.peak,rms);
      this.tail.push(rms);if(this.tail.length>10)this.tail.shift();
      if(this.tail.length<10||this.detector.voiced<this.rate*.12)return;
      const high=Math.max(...this.tail),low=Math.min(...this.tail);
      if(high>low*1.5||high>this.peak*.4||high>this.threshold*2||high<this.detector.threshold*.8)return;
      this.noise=(low+high)/2;
      // A steady sound can be louder than the usual ceiling. Without this
      // exception a fan can join two requests into one 20-second recording.
      // Require the same speech peak and stable tail as above. Bound the
      // change and release it as soon as the room quiets down.
      if(high>=this.threshold*.85){
        this.steadyGate=Math.min(this.threshold*2,high*1.25);
      }
      this.detector.threshold=Math.max(this.detector.threshold,Math.min(this.threshold,this.noise*1.65),this.steadyGate||0);
    }
    // The probe is a copy. Do not consume the syllables the recognizer needs.
    probe(early=false){
      const source=this.detector?this.chunks:this.pre;
      const count=Math.min(this.detector?this.samples:this.preSamples,Math.floor(this.rate*.48));
      if((!this.detector&&!early)||count<this.rate*.3)return null;
      const tail=new Float32Array(count);
      let end=count;
      for(let i=source.length-1;i>=0&&end;i--){
        const chunk=source[i],n=Math.min(end,chunk.length);
        tail.set(chunk.subarray(chunk.length-n),end-n);end-=n;
      }
      // Average adjacent input samples at the common 48/44.1 kHz rates.
      const scale=this.rate/16000,mono=new Float32Array(Math.floor(count/scale));
      for(let i=0;i<mono.length;i++){
        const from=Math.floor(i*scale),to=Math.max(from+1,Math.floor((i+1)*scale));
        let sum=0;
        for(let j=from;j<to;j++)sum+=tail[j];
        mono[i]=sum/(to-from);
      }
      return mono;
    }
    feed(chunk,playback=false,checkIn=false,probeEnabled=false,native=null){
      if(!this.detector){
        this.pre.push(chunk);this.preSamples+=chunk.length;
        while(this.preSamples>this.rate*.35&&this.pre.length>1)this.preSamples-=this.pre.shift().length;
        let energy=0;for(const n of chunk)energy+=n*n;
        const level=Math.sqrt(energy/Math.max(1,chunk.length));
        // The room microphone can be several metres from a seated or fallen person.
        // Learn the quiet level between turns. Keep the stronger interruption gate
        // for ordinary playback, but let a reply start during a safety question.
        const short=this.shortAddress&&(!playback||checkIn),minVoice=short ? .12 : .2;
        if(this.shortAddress&&!playback){
          if(this.steadyGate&&level<this.steadyGate*.5)this.steadyGate=0;
          const floor=this.noise??Math.min(level,this.threshold);
          const alpha=1-Math.exp(-chunk.length/(this.rate*(level<floor ? .08 : 2)));
          this.noise=floor+alpha*(Math.min(level,this.threshold)-floor);
        }
        // Permit softer voices only with an established, quiet room floor.
        // Keep both playback gates and the maximum noise threshold intact.
        const learnedQuiet=this.shortAddress&&!playback&&this.preSamples>=this.rate*.2&&this.noise>0&&this.noise<.0018;
        const adaptive=Math.min(this.threshold,Math.max(learnedQuiet ? .0035 : .005,(this.noise??0)*2.6));
        let threshold=short?Math.max(adaptive,playback?0:(this.steadyGate||0)):probeEnabled?Math.max(.007,adaptive):this.threshold;
        // Silero can rescue a quiet onset. Never raise the existing safety threshold.
        if(native?.confident && (!playback||checkIn))threshold=Math.min(threshold,.0035);
        if(level>=threshold*(playback&&!short?this.bargeMultiplier:1)){
          this.confirm+=chunk.length;this.gap=0;
        }else{
          this.gap+=chunk.length;
          if((!short&&!probeEnabled)||this.gap>this.rate*.06)this.confirm=0;
        }
        if(this.confirm<this.rate*minVoice)return {start:false,clip:null,level};
        // Bound an uninterrupted noise burst to less than the reply window.
        // Normal questions keep the full twenty seconds.
        this.detector=new TurnEndDetector(this.rate,{pause:this.pause,threshold,minVoice,
          maxSeconds:checkIn&&this.shortAddress?5:20});
        this.chunks=this.pre;this.samples=this.preSamples;this.pre=[];this.preSamples=0;this.confirm=0;
        for(const part of this.chunks)this.detector.feed(part);
        return {start:true,clip:null,level};
      }
      const remaining=Math.floor(this.rate*this.detector.maxSeconds)-this.samples;
      const data=chunk.length<=remaining?chunk:chunk.slice(0,remaining);
      this.chunks.push(data);this.samples+=data.length;
      // Shorten a confident pause only once the speech framework and
      // the local detector agree. Keep an explicitly longer user setting.
      if(native?.type==='input_audio_buffer.speech_stopped' && this.pause<=.9
          && this.detector.quiet>=.36*this.rate)
        this.detector.pause=Math.min(this.detector.pause,.52);
      const result=this.detector.feed(data);
      if(this.shortAddress&&!playback&&!result.end)this.adaptPause(result.level,data.length);
      if(!result.end)return {start:false,clip:null,level:result.level};
      const all=new Float32Array(this.samples);let offset=0;
      for(const part of this.chunks){all.set(part,offset);offset+=part.length;}
      const clip=result.hasSpeech?all.slice(result.start,result.stop):null;
      const pause=this.detector.quiet/this.rate;
      this.reset();return {start:false,clip,level:result.level,pause};
    }
  }
  function firstSentenceLength(text){
    // Wait for a boundary followed by whitespace, so a decimal point isn't a sentence.
    const match=text.match(/^([\s\S]{20,}?[.!?。！？।](?:["'”’)]*)(?:\s+))/u);
    return match?match[0].length:0;
  }
  // Only use a clear direction change for adjacent turns. The robot reports
  // offsets relative to the head, so the caller converts to room bearings.
  function differentSource(previous, current, followUp){
    return !!followUp && Number.isFinite(previous) && Number.isFinite(current) && Math.abs(previous-current)>50;
  }
  // Holds captured frames until a successful review. Overflow is a visible fault,
  // never an implicit jump to the latest footage. No change to capture cadence.
  class ReviewQueue {
    constructor(maxBytes=96*1024*1024,maxCount=480){this.maxBytes=maxBytes;this.maxCount=maxCount;this.reset();}
    reset(){this.items=[];this.bytes=0;this.through=null;this.fault=null;this.rejected=0;}
    push(f){
      if(this.items.length&&f.timestamp<=this.items.at(-1).timestamp)return;
      if(this.fault||this.items.length>=this.maxCount||this.bytes+f.bytes>this.maxBytes){this.fault='Unreviewed video capacity exceeded; stop and restart monitoring after investigating backlog.';this.rejected++;return;}
      this.items.push(f);this.bytes+=f.bytes;
    }
    next(){
      const fresh=this.items.filter(f=>this.through===null||f.timestamp>this.through);
      if(fresh.length<2)return [];
      const context=this.through===null?[]:this.items.filter(f=>f.timestamp<=this.through).slice(-1);
      // Consume more pending samples when behind, without waiting for a full
      // batch or discarding chronology. Capture cadence and detail stay intact.
      return [...context,...fresh.slice(0,12-context.length)];
    }
    commit(end){
      this.through=this.through===null?end:Math.max(end,this.through);
      while(this.items.length>2&&this.items[2].timestamp<=this.through)this.bytes-=this.items.shift().bytes;
    }
    lag(now){const f=this.items.find(f=>this.through===null||f.timestamp>this.through);return f?Math.max(0,now-f.timestamp):0;}
  }
  function temporalFrames(items) {
    const frames=[...items].sort((a,b)=>a.timestamp-b.timestamp);
    if(!frames.length)return [];
    const uniform=(a,n)=>a.length<=n?a.slice():Array.from({length:n},(_,i)=>a[Math.round(i*(a.length-1)/(n-1))]);
    const cutoff=frames.at(-1).timestamp-3;
    const recent=frames.filter(f=>f.timestamp>=cutoff);
    const older=frames.filter(f=>f.timestamp<cutoff);
    // Experiment: short dense action sequence plus earlier context, max ten frames.
    // This is not full temporal coverage; compare misses before adopting it.
    return [...uniform(older,2),...uniform(recent,8)];
  }
  // A short-lived room-relative location keeps a camera turn from looking like a person switch.
  class PersonTrack {
    constructor(){this.reset();}
    reset(){this.last=null;this.pending=null;this.trail=[];}
    observe(people,pose,now,calibration,talking){
      const c=calibration||{fx:.79,fy:1.08,cx:.5,cy:.5};
      const angle=(offset,focal)=>Math.atan(offset/focal)*180/Math.PI;
      const candidates=people.filter(p=>Number.isFinite(p.x)&&Number.isFinite(p.y)).map(p=>({
        yaw:pose.yaw+angle(c.cx-p.x,c.fx), pitch:pose.pitch+angle(p.y-c.cy,c.fy), p
      }));
      const previous=this.last&&now-this.last.at<3000?this.last:null;
      const reference=previous||this.pending;
      let selected=null;
      if(reference&&now-reference.at<3000){
        const ranked=candidates.map(t=>({t,d:Math.hypot(t.yaw-reference.yaw,(t.pitch-reference.pitch)*.40)})).sort((a,b)=>a.d-b.d);
        if(ranked.length&&ranked[0].d<22&&(ranked.length===1||ranked[1].d-ranked[0].d>6))selected=ranked[0].t;
      }
      if(!selected){
        if(candidates.length>1){
          this.trail=this.trail.filter(t=>now-t.at<15000);
          this.trail.push({at:now,yaw:null});
        }
        this.pending=!previous&&candidates.length===1?{...candidates[0],at:now}:null;
        return null;
      }
      const p=selected.p;
      this.last={yaw:selected.yaw,pitch:selected.pitch,at:now};this.pending=null;
      this.trail=this.trail.filter(t=>now-t.at<15000);this.trail.push(this.last);
      const x=talking&&Number.isFinite(p.face_x)?p.face_x:p.x;
      const face=talking&&Number.isFinite(p.face_y);
      const y=face?p.face_y:p.y;
      return {yaw:angle(c.cx-x,c.fx),pitch:angle(y-(face ? .42 : c.cy),c.fy)};
    }
    observedSince(now,age){return !!this.last&&now-this.last.at<age;}
    floorBearing(at){
      const hit=this.trail.findLast(t=>t.at<=at+150&&t.at>=at-10000);
      return Number.isFinite(hit?.yaw)?Math.max(-22,Math.min(22,Math.round(hit.yaw))):null;
    }
  }
  function fallViewBearing(incident,frames,track){
    // A separate fixed camera and the robot have no shared spatial calibration.
    const end=incident.end,start=Number.isFinite(incident.start)?incident.start:end;
    if(!Number.isFinite(end))return null;
    const evidence=frames.filter(frame=>frame.timestamp>=start-.30&&frame.timestamp<=end+.30);
    if(evidence.some(frame=>frame.camera_view==='fixed')||
       !evidence.some(frame=>frame.camera_view&&Math.abs(frame.timestamp-end)<=.30))return null;
    return track.floorBearing(end*1000);
  }
  root.MonitorCore={PersonTrack,fallViewBearing,ReviewQueue,temporalFrames,FloatRing,TimedBuffer,SpeechGate,TurnEndDetector,SessionTurns,firstSentenceLength,differentSource};
})(globalThis);
