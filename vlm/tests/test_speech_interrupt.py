"""No camera, robot, speakers, model calls, real incident log or credentials."""
import base64
import io
import time
import wave
from unittest.mock import Mock

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app
from playback_filter import should_interrupt, subtract_playback
from safety import SafetyController


def wav(data):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as out:
        out.setparams((1, 2, 16000, 0, 'NONE', 'PCM'))
        out.writeframes((data*32767).astype('<i2').tobytes())
    return base64.b64encode(buf.getvalue()).decode()


def signals():
    rng = np.random.default_rng(1076)
    frame = np.arange(320)*np.pi/8000
    def voice():
        return np.sin(rng.uniform(130, 2700, (24,1))*frame).astype('f').ravel()
    ref = .12 * voice()
    echo = np.pad(ref, (651,0))[:len(ref)]*.25
    echo[24:] += .19 * echo[:-24]
    return ref, echo, .018*voice()


def test_predictable_echo_is_removed_without_muting_other_talker():
    ref, echo, voice = signals()
    mixed = echo+voice
    before = mixed.copy()
    residual = subtract_playback(mixed, ref)
    assert np.std(residual-voice) < .3*np.std(voice)
    assert np.array_equal(before,mixed)
    assert not should_interrupt(echo,ref,check_in=True)
    assert should_interrupt(mixed,ref,check_in=True)
    assert should_interrupt(mixed,ref,check_in=False)
    assert not should_interrupt(np.r_[np.zeros(7350),voice[-330:]],ref,check_in=True)


@pytest.fixture
def room(monkeypatch, tmp_path):
    ref, echo, voice = signals()
    c = SafetyController(tmp_path/'fake.json')
    monkeypatch.setattr(app, 'safety', c)
    monkeypatch.setattr(app.reachy_device, 'HOST', 'offline')
    monkeypatch.setattr(app, 'speech_echo', [])
    speaker = Mock(play_started=time.monotonic()-.5, playback_pcm=[np.tile(ref,6)])
    speaker.poll.return_value = None
    monkeypatch.setattr(app, 'speaker', speaker)
    monkeypatch.setattr(app, 'cancel_event', Mock())
    monkeypatch.setattr(app, 'speech_records', [])
    i = app.safety_simulate()['incident']
    record = dict(id='f'*24, purpose='safety', state='playing', output='reachy',
                  announcement_id=i['announcement_id'])
    monkeypatch.setattr(app, 'active_speech', record)
    req = dict(speech_id=record['id'], incident_id=i['id'], audio=wav(echo+voice))
    with TestClient(app.app) as client:
        def post(**changes):
            response = client.post('/api/speech/interrupt', json={**req,**changes})
            assert response.status_code==200, response.text
            return response.json()['stopped']
        yield post, c, speaker, record, i


def test_barge_in_keeps_checkin_open_and_bounded(room):
    post,c,speaker,record,i = room
    assert not post(speech_id='d'*24)
    assert not post(incident_id='stale')
    assert not post(audio=wav(signals()[1]))
    assert not post(audio=wav(np.zeros(5200)))
    speaker.terminate.assert_not_called()
    assert post()
    assert record['interrupted_for_input'] and record['state']=='interrupted'
    assert not post()
    speaker.terminate.assert_called_once()
    app.cancel_event.set.assert_not_called()
    active=c.snapshot()['incident']
    assert active['awaiting_response'] and active['state']=='checking'
    assert active['announcement'] is None and active['deadline'] is not None
    # A duplicate delivery poll cannot extend the clock, nor can a probe resolve an incident.
    assert c.delivered(i['id'],i['announcement_id'])['incident']['deadline']==active['deadline']
    assert c.spoken_verdict(i['id'],'help','I need help')
    assert c.snapshot()['incident']['state']=='alert'


def test_final_alert_and_reminder_cannot_be_cut_off(room):
    post,c,speaker,record,i=room
    alert=c.respond(i['id'],'help')['incident']
    record['announcement_id']=alert['announcement_id']
    assert not post()
    record['purpose']='reminder'
    assert not post(incident_id=None)
    speaker.terminate.assert_not_called()


def test_stale_probe_after_playback_replaced_cannot_stop_new_output(room,monkeypatch):
    post,c,speaker,record,i=room
    def change_output(*a,**kw):
        record['id']='c'*24
        return True
    monkeypatch.setattr('playback_filter.should_interrupt',change_output)
    assert not post()
    speaker.terminate.assert_not_called()


def test_conversation_can_be_interrupted_without_cancelling_inference(room):
    post,c,speaker,record,i=room
    c.respond(i['id'],'okay')
    record['purpose']='conversation'
    assert post(incident_id=None)
    speaker.terminate.assert_called_once()
    app.cancel_event.set.assert_not_called()


def test_unrecognized_interruption_still_retries_and_escalates(room):
    post,c,_,_,i=room
    assert i['announcement']=='Are you okay?' and post()
    deadline=c.snapshot()['incident']['deadline']
    c.clock=lambda: deadline+1
    retry=c.snapshot()['incident']
    assert retry['attempt']==2 and retry['announcement']=='Are you okay?'
    c.delivered(i['id'],retry['announcement_id'])
    c.clock=lambda: deadline+12
    assert c.snapshot()['incident']['state']=='alert'


def test_ready_line_protected_but_safety_can_still_preempt(room):
    post,c,speaker,record,i=room
    c.respond(i['id'],'okay')
    record.update(purpose='conversation', startup_greeting=True)
    assert not post(incident_id=None)
    assert not app.stop_speech(app.PlaybackStop(preserve_safety=True))['stopped']
    speaker.terminate.assert_not_called()
    assert app.stop_speech()['stopped']
    speaker.terminate.assert_called_once()
