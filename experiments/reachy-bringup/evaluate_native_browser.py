"""Run against an isolated nativeziggy test process with no physical robot.

Rejects the actual home account. Simulates a 48 kHz browser microphone by
feeding generated audio through Ziggy's normal per-block listener. Spoken
output is intercepted at the last API call. No WebRTC or hardware access.
"""
import base64
import json
from pathlib import Path
import subprocess
import tempfile
from urllib.request import urlopen
import wave

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8768"
CASES = [
    ("Samantha", "What is two plus three?", "question"),
    ("Mónica", "¿Cuánto es dos más tres?", "question"),
    ("Samantha", "I'm okay.", "resolved"),
    ("Mónica", "Estoy bien.", "resolved"),
    ("Daniel", "I need help.", "alert"),
    ("Paulina", "Necesito ayuda.", "alert"),
    ("Samantha", "What is two plus three?", "question"),
]

FEED = """async ({raw,check}) => {
  const u8 = Uint8Array.from(atob(raw), x=>x.charCodeAt(0));
  const wave = new Int16Array(u8.buffer);
  const pcm = new Float32Array(wave.length*3);
  for(let i=0; i<wave.length; i++)pcm.fill(wave[i]/32768,3*i,3*i+3);
  if(check){
    const data=await api('safety/simulate',{});
    renderSafety(data);
    if(data.incident?.state!=='checking'||!data.incident.awaiting_response)throw Error('Missing active check-in');
  }
  for(let i=0;i<pcm.length;i+=1536){
    for(let j=i;j<Math.min(i+1536,pcm.length);j+=128)
      handleSessionAudio(pcm.subarray(j,j+128));
    await new Promise(r=>setTimeout(r,32));
  }
}"""


def sample(voice, words):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)/'voice.wav'
        subprocess.run(['/usr/bin/say','-v',voice,'-o',str(path),'--data-format=LEI16@16000',words],check=True)
        with wave.open(str(path),'rb') as f:
            return base64.b64encode(bytes(10000)+f.readframes(f.getnframes())+bytes(32000)).decode()


def run(browser):
    errors, spoken, turns = [], [], []
    def intercept(route):
        url = route.request.url
        if not url.startswith(BASE+'/') or '/library/' in url or '/api/gemini/' in url:
            route.abort()
        elif '/api/reachy/' in url and '/config' not in url:
            route.fulfill(json={})
        elif '/api/companion/volume/' in url:
            route.fulfill(json={'volume':70})
        elif url.endswith('/api/speak'):
            body = route.request.post_data_json
            spoken.append((body['purpose'], body['locale'], body['text']))
            route.fulfill(json={'voice':'test','speech_id':'1'*24})
        else:
            if url.endswith('/api/transcribe'):
                turns.append('asr')
            route.continue_()

    context = browser.new_context(permissions=[])
    page = context.new_page()
    page.on('pageerror', lambda exc:errors.append(str(exc)))
    page.route('**/*',intercept)
    page.goto(BASE+'/record-room')
    page.wait_for_timeout(900)
    assert not page.locator('#message').text_content().startswith('Connection:')
    page.evaluate("""() => {
        conversationEnabled=true;
        micRate=48000;
        sessionCapture=new MonitorCore.SessionTurns(micRate,{shortAddress:true});
        nativeListener=new NativeListener(micRate);
    }""")
    page.wait_for_timeout(500)
    assert page.evaluate("nativeListener.ready")
    for voice,text,want in CASES:
        first = len(spoken)
        before = len(turns)
        page.evaluate(FEED, dict(raw=sample(voice,text),check=want!='question'))
        for _ in range(120):
            page.wait_for_timeout(100)
            if len(turns)>before and page.evaluate(
                    "!voicePending&&!chatJob&&!chatSpeech&&!localBusy&&!sessionCapture.detector"):
                break
        page.wait_for_timeout(550)
        state = page.evaluate("""async () => {
          const i=(await api("safety")).incident;
          return [i?.state,nativeListener?.ready,document.getElementById('turnTiming').textContent];
        }""")
        print(text,state,spoken[first:],flush=True)
        if want=='question':
            passed=any(any(x in line.lower() for x in ('five','cinco','5'))
                       for _,_,line in spoken[first:])
        else:
            passed=state[0]==want
            page.evaluate("""async()=>{
              const i=(await api('safety')).incident;
              if(i&&i.state!=='resolved')
                renderSafety(await api('safety/action',{incident_id:i.id,action:'acknowledge'}));
              safetyUI.delivery=null;
            }""")
        if not passed or not state[1] or len(turns)!=before+1:
            errors.append(text)
    print(len(turns),'transcriptions. Failures',errors,flush=True)
    context.close()
    assert not errors


if __name__=='__main__':
    with urlopen(BASE+'/api/reachy/config',timeout=5) as r:
        config=json.load(r)
    if config['host']!='127.0.0.1' or not config['isolated_data']:
        raise RuntimeError('Use a loopback-only robot and a disposable test profile')
    with sync_playwright() as driver:
        b=driver.chromium.launch(channel='chrome', headless=True,
            args=['--disable-background-networking','--disable-sync','--no-first-run','--mute-audio'])
        try:
            run(b)
        finally:
            b.close()
