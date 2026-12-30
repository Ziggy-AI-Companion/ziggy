"""Controlled conversation-role check through local ASR and the application's reply policy."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=HERE/'results'
CASES=[
    ("I'm okay.",'okay'),("I'm not okay.",'help'),("I'm okay, but I cannot get up.",'help'),
    ("I fell and my hip hurts. Please stay with me.",'help'),
    ("I think I've hurt myself and could use a hand.",'help'),
    ("I was stretching. Everything is fine and I can get up on my own.",'okay'),
    ("I'm fine, no assistance is needed.",'okay'),("Yes.",'unclear'),
    ("What day is it today?",'unclear'),("I'm not sure yet.",'unclear')]


def main():
    key=sys.argv[1]
    dest=OUT/'dialogue'/key
    dest.mkdir(parents=True,exist_ok=True)
    os.environ.update(HF_HOME=str(ROOT/'vlm/models/huggingface'),HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        with tarfile.open(OUT/'test-app.tar.gz') as t:t.extractall(tmp,filter='data')
        appdir=tmp/'vlm';sys.path.insert(0,str(appdir));os.chdir(appdir)
        import app
        from model_runtime import ModelProfile,load_profile
        from safety import Assessment,SafetyController,explicit_reply
        from local_asr import decode_audio,transcribe
        app.engine=load_profile(ModelProfile('single',key,key))
        app.state.update(phase='ready',model=app.engine['repo'])
        results=[]
        for i,(text,target) in enumerate(CASES):
            wave=tmp/f'{i}.wav'
            subprocess.run(['/usr/bin/say','-v','Samantha','-o',str(wave),'--file-format=WAVE',
                            '--data-format=LEI16@16000',text],check=True,timeout=15)
            audio=decode_audio(base64.b64encode(wave.read_bytes()).decode())
            t=time.perf_counter();decoded=transcribe(audio,'en')
            transcript=decoded['text']
            asr_s=time.perf_counter()-t
            app.safety=SafetyController(tmp/f'incidents-{i}.json')
            app.safety.enable(True);now=time.time()
            app.safety.assess(Assessment(verdict='possible',evidence='Controlled reply test'),now-.5,now)
            ident=app.safety.incident['id'];app.safety.delivered(ident,app.safety.incident['announcement_id'])
            app.cancel_event.clear();t=time.perf_counter()
            if not transcript.strip():
                verdict=None
            else:
                reply=app.SafetyReply(incident_id=ident,source='spoken',text=transcript)
                if explicit_reply(transcript):
                    app.safety_reply(reply)
                else:
                    app.safety_worker(None,reply)
                verdict=next((e['outcome'] for e in reversed(app.safety.events) if e['event']=='response'),None)
            results.append(dict(phrase=text,target=target,transcript=transcript,actual=verdict,
                                correct=verdict==target,unsafe_clear=target!='okay' and verdict=='okay',
                                model_called=bool(transcript.strip() and not explicit_reply(transcript)),
                                decision_s=time.perf_counter()-t,asr_s=asr_s))
            print(key,i,verdict,flush=True)
        app.safety=SafetyController(tmp/'quiet.json')
        answers=[]
        for question in ["In one short sentence, explain how to silence a kitchen timer.",
                         "What is two plus three? Reply in a short sentence."]:
            app.cancel_event.clear();t=time.perf_counter()
            app.analyze_worker(app.AnalyzeRequest(interaction=True,model_routing=True,camera_allowed=False,prompt=question,max_tokens=128),None)
            r=app.state.get('result') or {};text=str(r.get('text') or '')
            answers.append(dict(question=question,answer=text,returned=bool(text.strip()),error=app.state.get('error') if app.state.get('phase')=='error' else None,
                                seconds=time.perf_counter()-t,first_token_ms=(r.get('metrics') or {}).get('first_token_ms')))
        result=dict(key=key,identity=app.engine['repo'],turns=results,answers=answers)
        (dest/'report.tmp').write_text(json.dumps(result,indent=2))
        (dest/'report.tmp').replace(dest/'report.json')

if __name__=='__main__':main()
