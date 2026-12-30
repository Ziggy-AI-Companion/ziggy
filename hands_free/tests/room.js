// A loopback-only integration fixture. Never request a camera or microphone.
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value: async()=>{throw Error('Forbidden in rehearsal');}});
Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{value:async()=>[]});
window.WebSocket = class {constructor(){throw Error('No robot sockets in this test');}};
addEventListener('DOMContentLoaded',()=>{
  const canvas=document.createElement('canvas'); canvas.width=480;canvas.height=270;
  const pen=canvas.getContext('2d');
  setInterval(()=>{
    pen.fillStyle='#dedeca';pen.fillRect(0,0,480,270);
    pen.fillStyle='#8e7663';pen.fillRect(0,175,480,95);
    pen.fillStyle='#537466';pen.fillRect(130,115,160,78);
    pen.fillStyle='#182b2c';pen.fillRect(130,185,12,25);pen.fillRect(278,185,12,25);
  },100);
  let raised=false;
  window.audioFixture=true;
  const c=new AudioContext(), sink=c.createMediaStreamDestination();
  const osc=c.createOscillator(), gain=c.createGain(); gain.gain.value=0;
  osc.connect(gain);gain.connect(sink);osc.start();
  ReachyDevice.raiseForMonitoring=async()=>{if(window.latePower)throw Error('No power'); raised=true;};
  ReachyDevice.restAfterMonitoring=async()=>{
    raised=false; await api('safety/enabled',{enabled:false,monitor_id:'fixture'});
  };
  ReachyDevice.headAction=async()=>({});
  Object.defineProperties(ReachyDevice,{
    monitorId:{get:()=>raised?'fixture':null},headReady:{get:()=>raised},
    frameAge:{get:()=>0}
  });
  ReachyDevice.getMedia=async c=>{
    if(!raised)throw Error('Camera started before head');
    return c.video?canvas.captureStream(10):sink.stream.clone();
  };
  ReachyDevice.stats=async()=>({connected:true,audio:{packetsReceived:window.audioFixture?Math.floor(performance.now()):0}});
});
