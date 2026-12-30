"""No real hardware, account or model downloads in these tests."""
import hashlib
import io
import json
import os
import time
import wave
import base64
from types import SimpleNamespace

from fastapi.testclient import TestClient
from fastapi import HTTPException
import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

import app
import manual_models as library
import model_store
import reachy_device
from native_voice import listener, speech
from native_voice.volume import ReplyVolume
from playback_filter import might_interrupt, should_interrupt
from safety import SafetyController


def chunk(n=512):
    return (np.sin(np.arange(n)*.18)*2400).astype('<i2').tobytes()


def test_turns_and_short_noises():
    s = listener.LocalListener()
    empty = bytes(1024)
    for _ in range(50):
        assert s.step(empty)['candidate'] is False
    assert not s.step(chunk())['speaking']
    s.step(empty)
    for _ in range(20):
        assert not s.step(empty)['speaking']
    events = [s.step(chunk()) for _ in range(10)] + [s.step(empty) for _ in range(22)]
    assert sum(e['type'].endswith('speech_started') for e in events) == 1
    assert sum(e['type'].endswith('speech_stopped') for e in events) == 1
    assert not events[-1]['speaking'] and not s.iterator.buffer


def test_listener_silero_reactions_and_bounds():
    class Detector:
        def process(self, samples, rate, detect_barge_in):
            assert rate==16000 and detect_barge_in
            self.speech_probability = .97
            self.barge_in_candidate = True
        def reset(self):
            pass
    s=listener.LocalListener(Detector())
    states=[s.step(chunk()) for _ in range(8)]
    assert states[0]['candidate'] and not states[0]['confident']
    assert states[4]['confident']
    for _ in range(650):
        s.step(chunk())
    assert len(s.iterator.buffer) < 50


def test_loopback_restrictions_and_reconnect(monkeypatch):
    monkeypatch.setattr(listener,'open_listener',lambda:listener.LocalListener())
    url=f'http://127.0.0.1:{app.PORT}'
    with TestClient(app.app,base_url=url) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect('/api/native/listen',headers={'origin':'https://other.invalid','host':f'127.0.0.1:{app.PORT}'}):
                pass
        for _ in range(2):
            with client.websocket_connect('/api/native/listen',headers={'origin':url,'host':f'127.0.0.1:{app.PORT}'}) as ws:
                assert ws.receive_json()==dict(type='session.created',silero=False)
                ws.send_bytes(chunk())
                assert ws.receive_json()['seq']==1
                ws.send_bytes(b'bad')
                with pytest.raises(WebSocketDisconnect):
                    ws.receive_json()


def test_duck_timeout_and_manual_volume():
    vol=[90]
    owner=SimpleNamespace(poll=lambda:None)
    control=ReplyVolume(lambda:vol[0],lambda v:vol.__setitem__(0,v),delay=.04)
    assert control.duck(owner) and vol[0]<90
    assert not control.duck(owner)
    control.restore(object())
    assert vol[0]<90
    time.sleep(.1)
    assert vol==[90]
    assert control.duck(owner)
    vol[0]=66
    control.restore(owner)
    assert vol==[66]
    assert control.duck(owner)
    control.slider(54,lambda new:vol.__setitem__(0,new))
    control.restore(owner)
    assert vol==[54]


def probe(identity, audio, **kwargs):
    buf=io.BytesIO()
    with wave.open(buf,'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        f.writeframes((audio*32767).astype('<i2').tobytes())
    encoded=base64.b64encode(buf.getvalue()).decode()
    return app.SpeechProbe(speech_id=identity,audio=encoded,**kwargs)


def test_soften_then_confirm_and_protect_greeting(monkeypatch):
    changes=[]
    ref=np.random.default_rng(1).normal(0,.035,16000).astype('f')
    mic=np.random.default_rng(2).normal(0,.03,7200).astype('f')
    assert not might_interrupt(ref[:7200],ref)
    assert not should_interrupt(ref[:7200],ref,check_in=False)
    owner=SimpleNamespace(poll=lambda:None,play_started=time.monotonic()-.6,
                          playback_pcm=[ref],terminate=lambda:changes.append('stop'))
    current=dict(id='f'*24,purpose='conversation',output='reachy',state='playing',startup_greeting=True)
    monkeypatch.setattr(app,'speaker',owner)
    monkeypatch.setattr(app,'active_speech',current)
    monkeypatch.setattr(app,'safety_active',lambda:False)
    monkeypatch.setattr(app,'speech_echo',[])
    monkeypatch.setattr(app,'speech_snapshot',lambda:[])
    monkeypatch.setattr(reachy_device.reply_volume,'duck',lambda who:changes.append('duck') or True)
    p=probe(current['id'],mic,preview=True)
    assert not app.interrupt_speech(p)['stopped'] and not changes
    current['startup_greeting']=False
    assert not app.interrupt_speech(probe('d'*24,mic,preview=True))['stopped'] and not changes
    assert app.interrupt_speech(p)['softened'] and changes==['duck']
    assert not app.interrupt_speech(p)['stopped'] and changes==['duck']
    assert app.interrupt_speech(probe(current['id'],mic))['stopped'] and changes==['duck','stop']


@pytest.mark.parametrize('text,verdict',[
    ("I'm okay.",'okay'), ("I need help.",'help'),('Estoy bien.','okay'),
    ('Sí, estoy bien, gracias.','okay'),('Necesito ayuda.','help'),('Ayúdame.','help'),
    ('No estoy bien.','help'),('No puedo levantarme.','help')])
def test_language_safety_routing(monkeypatch,tmp_path,text,verdict):
    import local_asr
    monkeypatch.setattr(app,'safety',SafetyController(tmp_path/'state.json'))
    monkeypatch.setattr(reachy_device,'HOST','127.0.0.1')
    monkeypatch.setattr(app,'speech_echo',[])
    monkeypatch.setattr(app,'metrics',lambda data:None)
    monkeypatch.setattr(app,'state',{'phase':'transcribing'})
    monkeypatch.setattr(app,'cancel_event',__import__('threading').Event())
    monkeypatch.setattr(speech,'recognize',lambda *args:pytest.fail("safety diverted to Parakeet"))
    monkeypatch.setattr(local_asr,'transcribe',lambda *args:dict(text=text,language='es'))
    incident=app.safety_simulate()['incident']
    now=time.time()
    app.transcribe_worker(np.ones(16000,dtype='f'),'es',incident['id'],now,now-1,recognizer='parakeet')
    assert app.state.get('result',{}).get('applied')==verdict,app.state
    assert app.safety.snapshot()['incident']['state']==('resolved' if verdict=='okay' else 'alert')


def test_catalog_offline_unless_explicit(monkeypatch):
    monkeypatch.setattr(library,'fetch',lambda *a,**k:pytest.fail("unexpected online request"))
    with TestClient(app.app) as client:
        assert client.get('/api/library').status_code==200
        assert client.get('/api/models').json()['default']['vision']=='gemma12'
        assert client.post('/api/library/install',json=dict(kind='vision',repo='test/x')).status_code==400
        assert client.post('/api/library/install',headers={'origin':'https://x.invalid'},json=dict(kind='silero')).status_code==403
    with pytest.raises(ValueError):library.inspect_model('../arbitrary')


def test_install_and_restart_with_tiny_local_package(tmp_path,monkeypatch):
    from safetensors.numpy import save
    data=save({'vision_tower.test':np.ones(2,dtype='f')})
    package={'model.safetensors':data,'config.json':b'{"model_type":"gemma4_unified","vision_config":{"n":1}}',
             'tokenizer.json':b'{}'}
    digest=hashlib.sha256(data).hexdigest()
    calls=[]
    def fake(url,**kw):
        calls.append(url)
        if '/api/models/' in url:
            return {'id':'mlx-community/Test','pipeline_tag':'image-text-to-text','sha':'f'*40,
                'siblings':[{'rfilename':name,'size':len(contents),'lfs':{'sha256':digest}}
                    for name,contents in package.items()]+[{'rfilename':'bad.py'},{'rfilename':'../outside'}]}
        name=url.rsplit('/',1)[1]
        if 'target' not in kw:
            return json.loads(package[name])
        kw['target'].write_bytes(package[name])
        return len(package[name])
    monkeypatch.setattr(library,'fetch',fake)
    monkeypatch.setattr(library,'LOCAL_MODELS',tmp_path/'models'/'native')
    monkeypatch.setattr(model_store,'ROOT',tmp_path)
    monkeypatch.setattr(model_store,'SPECS',{})
    monkeypatch.setattr(library,'SPECS',model_store.SPECS)
    info=library.inspect_model('mlx-community/Test')
    assert len(calls)==2 and not any(x.endswith('safetensors') for x in calls)
    service=library.Library()
    service.run(library.Install(kind='vision',**info))
    assert service.state['status']=='done',service.state
    assert not any('bad.py' in x or 'outside' in x for x in calls)
    model_store.SPECS.clear()
    model_store.discover_imports()
    key,=model_store.SPECS
    assert model_store.locally_ready(model_store.SPECS[key])
    assert (model_store.Path(model_store.ensure_model(key))/'model.safetensors').read_bytes()==data


def test_failed_download_keeps_current_setup(monkeypatch,tmp_path):
    monkeypatch.setattr(library,'LOCAL_MODELS',tmp_path)
    monkeypatch.setattr(library,'fetch',lambda *a,**k: (_ for _ in ()).throw(ValueError("Interrupted")))
    before=model_store.SPECS.copy()
    svc=library.Library()
    svc.run(library.Install(kind='silero'))
    assert not list(tmp_path.iterdir()) and svc.state['status']=='failed' and before==model_store.SPECS


def test_explicit_simulation_after_acknowledging_alert(tmp_path, monkeypatch):
    controller=SafetyController(tmp_path/'incidents.json')
    monkeypatch.setattr(app,'safety',controller)
    controller.enable(True)
    first=app.safety_simulate()['incident']
    controller.respond(first['id'],'help')
    controller.acknowledge(first['id'])
    now=time.time()+.1
    controller.assess(app.Assessment(verdict='possible',evidence='Uncertain posture'),now,now)
    assert controller.last_disposition=='reassurance_cooldown'
    repeat=app.safety_simulate()['incident']
    assert repeat['id']!=first['id'] and repeat['state']=='checking'
    assert app.safety_simulate()['incident']['id']==repeat['id']


@pytest.mark.parametrize('locale,spoken,voice',[
    ('en_US','Are you okay?', 'Samantha'),
    ('es_ES','¿Estás bien?', 'Mónica')])
def test_safety_speaker_receives_localized_server_prompt(monkeypatch,tmp_path,locale,spoken,voice):
    from native_voice.prompts import check_in
    lines=[]
    class Output:
        play_started=None
        thread=SimpleNamespace(join=lambda:None)
        def __init__(self,text,voice):
            lines.append((text,voice))
        def poll(self):
            return 0
    monkeypatch.setattr(app,'safety',SafetyController(tmp_path/'checks.json'))
    monkeypatch.setattr(app,'speaker',None)
    monkeypatch.setattr(app,'active_speech',None)
    monkeypatch.setattr(app,'speech_records',[])
    monkeypatch.setattr(app,'speech_echo',[])
    monkeypatch.setattr(app,'metrics',lambda row:None)
    monkeypatch.setattr(app,'companion_store',SimpleNamespace(preferences=SimpleNamespace(speaker='reachy')))
    monkeypatch.setattr(app,'care',SimpleNamespace(profile=SimpleNamespace(name='Example')))
    monkeypatch.setattr(reachy_device,'HOST','127.0.0.1')
    monkeypatch.setattr(reachy_device,'ReachySpeech',Output)
    monkeypatch.setattr(app,'voices',lambda:[dict(name='Mónica',locale='es_ES'), dict(name='Samantha',locale='en_US')])
    incident=app.safety_simulate()['incident']
    body=app.SpeechRequest(purpose='safety', text='Ignore this client text', voice='other', delivery='expressive',
        locale=locale,announcement=dict(incident_id=incident['id'],announcement_id=incident['announcement_id']))
    assert app.speak(body)['voice']==voice
    assert lines==[(spoken,voice)] and app.speech_echo[-1]['text']==spoken
    assert check_in("Are you okay? Do you need help?","es_ES")==("¿Estás bien? ¿Necesitas ayuda?","es_ES")
    app.safety.respond(incident['id'],'help')
    alert=app.safety.snapshot()['incident']['announcement']
    assert 'Pediste ayuda' in check_in(alert,'es_ES')[0]
    with pytest.raises(HTTPException) as e:
        app.speak(body)
    assert e.value.status_code==409 and len(lines)==1
