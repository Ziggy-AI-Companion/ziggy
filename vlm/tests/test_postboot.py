"""Offline replays of the startup session. No user footage, devices, or secrets."""
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

import app
import companion
import local_asr
from safety import Assessment, SafetyController


def review(controller, start, end, verdict='possible'):
    return controller.assess(Assessment(verdict=verdict, evidence='test scene', new_event=True),
                             start, end, relation='distinct')['incident']


@pytest.fixture
def session(tmp_path,monkeypatch):
    clock=[time.time()-90]
    c=SafetyController(tmp_path/'fake.json',lambda:clock[0])
    c.enable(True)
    monkeypatch.setattr(app,'safety',c)
    monkeypatch.setattr(app,'state',dict(phase='ready',job='test'))
    monkeypatch.setattr(app,'metrics',Mock())
    monkeypatch.setattr(app,'update_gpu',Mock())
    monkeypatch.setattr(app,'visual_history',Mock())
    monkeypatch.setattr(app,'cancel_event',threading.Event())
    monkeypatch.setattr(app,'speaker',None)
    monkeypatch.setattr(app,'speech_echo',[])
    monkeypatch.setattr(app.reachy_device,'HOST','offline')
    return c,clock


def test_clear_extends_through_capture_end_and_survives_next_incident(session):
    c,clock=session
    t=clock[0]
    first=review(c,t-6,t-3)
    clock[0]+=9.281
    assert c.spoken_verdict(first['id'],'okay','Yes, I am okay.',captured_at=t+7,ended_at=t+9.20)
    # Last frame was captured before the answer, result arrived 2.5s after.
    clock[0]+=2.505
    for until in (t+8.82,t+9.20):
        assert review(c,t+5.32,until)['state']=='resolved'
        assert c.last_disposition=='cleared_before_reply'
    # The queue can be delayed. Subsequent danger is judged by capture time.
    new=review(c,t+9.21,t+9.25)
    assert new['id']!=first['id'] and new['state']=='checking'
    assert not c.spoken_verdict(first['id'],'okay','I am okay.',captured_at=t+8,ended_at=t+9)
    assert review(c,t+6,t+8,'fall')['state']=='checking'
    assert review(c,t+10,t+11,'fall')['state']=='alert'
    assert len([e for e in c.events if e['event']=='incident'])==2


def test_review_overlap_never_shows_pre_answer_fall_in_fresh_batch(session,monkeypatch):
    c,clock=session
    t=clock[0]
    first=review(c,t-6,t-3)
    c.spoken_verdict(first['id'],'okay',"I'm okay.",captured_at=t-1,ended_at=t)
    clock[0]+=2
    frames=[SimpleNamespace(frame=str(n),captured_at=t+n) for n in (-2,-1,0,1,2)]
    def decode(s):
        assert int(s)>0
        im=Image.new('RGB',(16,16))
        im.putpixel((3,3),(255,255,255))
        return im
    monkeypatch.setattr(app,'decode_frame',decode)
    monkeypatch.setattr(app,'engine',{'repo':'fake'})
    result='{"action":"check_in","kind":"fall","loss_of_support":true,"observation":"New fall."}'
    monkeypatch.setattr(app,'stream_tokens',lambda *args:iter([SimpleNamespace(text=result)]))
    app.safety_worker(frames)
    assert app.state['phase']=='ready'
    assert app.state['result']['safety_trace']['frame_times']==[t+1,t+2]
    assert c.incident['id']!=first['id'] and c.incident['state']=='checking'


def test_queued_clear_cannot_cancel_newer_danger_even_with_same_id(session):
    c,clock=session
    t=clock[0]
    i=review(c,t-6,t-3)
    clock[0]+=5
    assert review(c,t+2,t+3,'fall')['state']=='alert'
    assert not c.spoken_verdict(i['id'],'okay','I am okay.',captured_at=t,ended_at=t+1)
    assert c.incident['state']=='alert'


def test_interrupted_prompt_is_not_part_of_reassurance():
    i=dict(id='a',state='checking',awaiting_response=True)
    def hear(text):
        return companion.route_speech(text,'Ziggy',i,'a','Are you okay?')
    assert hear('Are you okay I am okay.')['transcript']=='I am okay.'
    assert hear('Are you okay I am okay but I need help.')['transcript'].endswith('need help.')
    assert hear('Are you okay?')['kind']=='ignored'


@pytest.mark.parametrize('reason',['timeout','unclear','requested_help','soft'])
def test_late_clear_requires_a_fresh_clear_reply_then_allows_chat(session,monkeypatch,reason):
    c,clock=session
    t=clock[0]
    i=c.assess(Assessment(verdict='possible',evidence='testing',
                          check_in_level='soft' if reason=='soft' else 'direct'),t-5,t-3)['incident']
    if reason=='requested_help':
        clock[0]+=2
        c.respond(i['id'],'help')
    else:
        for _ in range(2):
            current=c.snapshot()['incident']
            c.delivered(i['id'],current['announcement_id'])
            if reason=='unclear':
                clock[0]+=1
                c.respond(i['id'],'unclear')
            else:
                clock[0]+=11
                c.snapshot()
    alert=c.snapshot()['incident']
    assert not alert['awaiting_response'] and alert['late_reply_after']==clock[0]
    assert alert['state']==('checking' if reason=='soft' else 'alert')
    c.delivered(i['id'],alert['announcement_id'])
    assert c.incident['deadline'] is None
    assert not c.spoken_verdict(i['id'],'okay',"I'm okay",captured_at=t-1,ended_at=t)
    assert not c.spoken_verdict('other','okay',"I'm okay",captured_at=clock[0])
    clock[0]+=3
    def say(text,weak=False):
        monkeypatch.setattr(local_asr,'transcribe',lambda *a:dict(text=text,language='en',uncertain=weak))
        app.transcribe_worker(np.ones(16000,dtype='f')*.025,'auto',i['id'],clock[0],clock[0]-1)
        return app.state['result']
    assert say('What time is it?')['kind']=='ignored'
    assert say('Yes.')['kind']=='ignored'
    assert say("I am okay but I cannot get up.")['kind']!='question'
    assert say("I'm okay.",True)['kind']=='ignored'
    assert companion.route_speech("I'm okay.",'Ziggy',alert,i['id'],acoustic_echo=True)['kind']=='ignored'
    assert c.incident['state']!='resolved'
    assert say("Yes, I'm okay. I am okay now.")['applied']=='okay'
    assert c.snapshot()['incident']['state']=='resolved'
    assert not app.safety_active()
    assert companion.route_speech('What is the time?', 'Ziggy', c.incident, None)['kind']=='question'
    assert all('transcript' not in args[0][0] for args in app.metrics.call_args_list)
