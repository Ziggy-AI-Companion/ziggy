"""Actual local Qwen extraction/routing; synthetic profile never saved to the user's profile."""
import base64,fcntl,json,os,subprocess,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'vlm'))
from care_profile import CareStore
from gemini_fallback import GeminiFallback
from model_runtime import load_profile,ModelProfile
import app

if __name__=='__main__':
    lock=(ROOT/'experiments/november13-continuous/results/gpu.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    os.environ['HF_HUB_OFFLINE']='1'
    engine=load_profile(ModelProfile('single','balanced','balanced'))
    result={'profile_turns':[],'cloud_calls':[]}
    with tempfile.TemporaryDirectory() as tmp:
        care=CareStore(Path(tmp)/'profile.json')
        def fake(payload,key):
            result['cloud_calls'].append(payload)
            return {'candidates':[{'content':{'parts':[{'text':'Test cloud answer.'}]}}]}
        cloud=GeminiFallback(Path(tmp),transport=fake)
        cloud._save(cloud.config_path,{'api_key':'synthetic-test-key','enabled':True,'paid_usage_authorized':True})
        with patch.object(app,'engine',engine),patch.object(app,'care',care),patch.object(app,'cloud',cloud),patch.object(app,'state',{'model':'balanced','phase':'ready','job':'test'}):
            sid=care.start('America/Los_Angeles')['session']
            for prompt in ['Please call me Jordan.','I usually wake up at seven AM.','I go to sleep at ten thirty PM.','Please remind me about my prescribed morning medication every day at eight AM.','Yes, save it.']:
                app.cancel_event.clear();start=time.perf_counter()
                app.care_worker(app.AnalyzeRequest(interaction=True,care_session=sid,prompt=prompt))
                item={'prompt':prompt,'result':dict(app.state),'seconds':round(time.perf_counter()-start,3)}
                result['profile_turns'].append(item);print(json.dumps(item),flush=True)
            result['saved_profile']=care.profile.model_dump()
            # One synthetic spoken answer through the real local ASR and profile
            # worker. This neither records the user nor changes their real profile.
            spoken=Path(tmp)/'wake.wav'
            subprocess.run(['/usr/bin/say','-v','Samantha','-o',str(spoken),
                            '--file-format=WAVE','--data-format=LEI16@16000',
                            'I usually wake up at seven AM.'],check=True)
            from local_asr import decode_audio
            app.cancel_event.clear();app.transcribe_worker(decode_audio(base64.b64encode(spoken.read_bytes()).decode()),'en')
            transcript=app.state['result']['transcript']
            audio_sid=care.start('America/Los_Angeles')['session'];care.advance(audio_sid,'Jordan',{'value':'Jordan'})
            app.care_worker(app.AnalyzeRequest(interaction=True,care_session=audio_sid,prompt=transcript))
            result['audio_interview']={'transcript':transcript,'draft':care.session(audio_sid)['draft']}
            for prompt in ['What is the latest news about the Mars rover today?', 'What is my usual wake up time?']:
                app.cancel_event.clear();start=time.perf_counter()
                app.analyze_worker(app.AnalyzeRequest(interaction=True,prompt=prompt,max_tokens=128),None)
                item={'prompt':prompt,'result':dict(app.state),'seconds':round(time.perf_counter()-start,3)}
                result.setdefault('questions',[]).append(item);print(json.dumps(item),flush=True)
        cloud.pool.shutdown()
    (Path(__file__).resolve().parent/('results/feature-smoke-'+(sys.argv[1] if len(sys.argv)>1 else 'v1')+'.json')).write_text(json.dumps(result,indent=2))
    assert result['saved_profile']['name']=='Jordan'
    assert result['saved_profile']['wake']=='07:00' and result['saved_profile']['sleep']=='22:30'
    assert result['saved_profile']['reminders']==[{'label':'morning medication','at':'08:00'}]
    assert len(result['cloud_calls'])==1
    assert result['audio_interview']['draft']['wake']=='07:00'
    assert result['questions'][0]['result']['result'].get('cloud_job')
    assert not result['questions'][1]['result']['result'].get('cloud_job')
