'use strict';
// One copy of Reachy's existing microphone stream, sent only to this Mac.
// The browser retains the utterance. A missing or late socket cannot stall it.
class NativeListener {
  constructor(rate) {
    this.rate=rate;
    this.phase=0; this.sum=0; this.count=0;
    this.frame=new Int16Array(512); this.cursor=0;
    this.closed=false;
    this.connect();
  }
  status(message) {
    const el=document.getElementById('nativeStatus');
    if (el) el.textContent=message;
  }
  connect() {
    if(this.closed)return;
    this.event=null;this.ready=false;this.sent=0;
    this.cursor=this.phase=this.count=this.sum=0;
    const ws=this.ws=new WebSocket('ws://'+location.host+'/api/native/listen');
    ws.onmessage=({data})=>{
      if(this.ws!==ws||this.closed)return;
      const e=JSON.parse(data);
      if(e.type==='session.created'){
        this.ready=true;
        this.silero=e.silero;
        this.status((e.silero?'Silero':'Adaptive level detection')+' · local turn timing active');
        return;
      }
      if(!Number.isInteger(e.seq)||this.sent-e.seq>5)return;
      this.at=performance.now();this.event=e;
    };
    ws.onclose=()=>{
      if(this.closed||ws!==this.ws)return;
      this.ready=false;this.event=null;
      this.status('Browser listening active · reconnecting to local turn timing');
      this.retry=setTimeout(()=>this.connect(),2500);
    };
  }
  feed(samples) {
    if(!this.ready||this.ws.readyState!==1)return null;
    // Retain fractional position across 128-sample blocks at both 44.1 and 48 kHz.
    for(const v of samples) {
      this.sum+=v;this.count++;this.phase+=16000;
      if(this.phase<this.rate)continue;
      this.phase-=this.rate;
      this.frame[this.cursor++]=Math.round(Math.min(1,Math.max(-1,this.sum/this.count))*32767);
      this.sum=this.count=0;
      if(this.cursor!==512)continue;
      this.cursor=0;
      if(this.ws.bufferedAmount>8192||this.sent-(this.event?.seq||0)>16) {
        this.ready=false;this.ws.close();return null;
      }
      this.ws.send(this.frame);this.sent++;
    }
    if(!this.event||performance.now()-this.at>160)return null;
    return this.event;
  }
  close() {
    this.closed=true;clearTimeout(this.retry);this.ws?.close();this.event=null;
    this.status('Voice analysis idle · runs locally while conversation is on');
  }
}
