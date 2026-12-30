// Local browser microphone timing, with no live WebSocket or robot.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');
const assert = require('node:assert/strict');

function create(rate) {
  const sockets=[], status={}, timers=new Set();
  const ctx = vm.createContext({
    clock:0, location:{host:'127.0.0.1:8768'},
    document:{getElementById(){return status;}},
    setTimeout(fn){timers.add(fn);return fn;}, clearTimeout(fn){timers.delete(fn);},
    WebSocket:class {
      constructor(url) {
        this.url=url; this.frames=[]; this.readyState=1; this.bufferedAmount=0;
        sockets.push(this);
      }
      send(frame){this.frames.push(Array.from(frame));}
      close(){this.readyState=3;this.onclose();}
      emit(value){this.onmessage({data:JSON.stringify(value)});}
    }
  });
  ctx.performance={now:()=>ctx.clock};
  const code=fs.readFileSync(path.join(__dirname,'../../vlm/native-voice.js'),'utf8');
  const listener=vm.runInContext(code+'\nnew NativeListener('+rate+')',ctx);
  return {listener,ctx,sockets,timers,status};
}

for(const rate of [44100,48000]){
  test('one second of speech at '+rate+' Hz reaches only the local listener in order',()=>{
    const {listener,sockets}=create(rate), socket=sockets[0];
    assert.equal(socket.url,'ws://127.0.0.1:8768/api/native/listen');
    socket.emit({type:'session.created',silero:false});
    for(let n=0;n<rate;n+=128){
      listener.feed(new Float32Array(Math.min(128,rate-n)).fill(.2));
      socket.emit({seq:listener.sent,speaking:true});
    }
    assert.equal(socket.frames.length,31);
    assert.equal(listener.cursor,128);
    assert.equal(socket.frames[0].length,512);
    assert.equal(socket.frames[0][0],6553);
    listener.close();
  });
}

test('late detection falls back immediately, then reconnects without stale speech',()=>{
  const {listener,ctx,sockets,timers}=create(48000),socket=sockets[0];
  socket.emit({type:'session.created',silero:true});
  listener.feed(new Float32Array(1536));
  socket.emit({seq:1,candidate:true});
  assert.equal(listener.feed([]).candidate,true);
  ctx.clock=170;
  assert.equal(listener.feed([]),null);
  socket.bufferedAmount=9000;
  assert.equal(listener.feed(new Float32Array(1536)),null);
  assert.equal(timers.size,1);
  [...timers][0]();
  sockets[1].emit({type:'session.created',silero:false});
  socket.emit({seq:2,candidate:true});
  assert.equal(listener.feed([]),null);
  assert.equal(listener.ready,true);
  listener.close();
  assert.equal(timers.size,0);
});
