// Test input device only. Camera requests use Chromium's file-backed camera.
// The app consumes this stream through its normal AudioWorklet, VAD and Whisper.
(async encoded => {
  const devices=navigator.mediaDevices;
  const original=devices.getUserMedia.bind(devices);
  const audio=new AudioContext();
  await audio.resume();
  const wav=Uint8Array.from(atob(encoded), c=>c.charCodeAt(0));
  const words=await audio.decodeAudioData(wav.buffer);
  const mic=audio.createMediaStreamDestination();
  const silence=audio.createConstantSource();silence.offset.value=0;
  silence.connect(mic);silence.start();
  let opened=false;
  const answered=new Set();
  devices.getUserMedia=opts=>{
    if(!opts.audio||opts.video)return original(opts);
    opened=true;
    return Promise.resolve(mic.stream.clone());
  };
  window.replayMic={
    opened:()=>opened && audio.state==='running',
    reply:id=>{
      if(!opened || audio.state!=='running' || answered.has(id))return false;
      const voice=audio.createBufferSource();voice.buffer=words;
      voice.connect(mic);voice.connect(audio.destination); // audible to the observer too
      voice.start();answered.add(id);return true;
    }
  };
  return true;
})
