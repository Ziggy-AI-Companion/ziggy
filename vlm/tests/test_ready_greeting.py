"""The real readiness endpoint with no device, network, voice or model access."""
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app
from safety import Assessment, SafetyController


@pytest.fixture
def ready(monkeypatch, tmp_path):
    state = dict(phase='ready', model='local', asr_ready=True,
                 models={'vision':'vision', 'conversation':'chat'})
    controller = SafetyController(tmp_path/'events.json')
    controller.enable(True)
    controller.assess(Assessment(verdict='no_event', evidence='clear'), time.time()-1, time.time())
    monkeypatch.setattr(app, 'state', state)
    monkeypatch.setattr(app, 'safety', controller)
    monkeypatch.setattr(app, 'speaker', None)
    monkeypatch.setattr(app, 'active_speech', None)
    monkeypatch.setattr(app, 'speech_records', [])
    monkeypatch.setattr(app, 'speech_echo', [])
    monkeypatch.setattr(app, 'companion_store', app.companion.CompanionStore(tmp_path/'settings.json'))
    monkeypatch.setattr(app.app, 'state', SimpleNamespace(reachy_monitor_id='manual-1'))
    monkeypatch.setattr(app.reachy_device, 'HOST', 'offline')
    monkeypatch.setattr(app, 'voices', lambda:[dict(name='Samantha', locale='en_US')])
    lines = []

    class Output:
        play_started = None
        thread = SimpleNamespace(join=lambda:None)
        def __init__(self, text, voice):
            lines.append(text)
            self.play_started = time.monotonic()

        def poll(self):
            return 0

    monkeypatch.setattr(app.reachy_device,'ReachySpeech', Output)
    with TestClient(app.app) as client:
        def request(owner='manual-1'):
            res = client.post('/api/reachy/ready',json={'monitor_id':owner})
            assert res.status_code==200, res.text
            return res.json()
        yield request, lines


def test_only_one_per_manual_wake(ready):
    request, lines = ready
    assert not request('stale')['done'] and not lines
    assert request().get('speech_id')
    assert app.active_speech['startup_greeting'] is True
    assert request()['done'] and request()['done']
    assert lines == ["Hello! I'm here to help whenever you need me."]
    app.app.state.reachy_monitor_id='manual-2'
    assert not request().get('speech_id')
    assert request('manual-2').get('speech_id') and len(lines)==2


def test_require_both_roles_asr_and_recent_safety(ready):
    request, lines = ready
    for field,value in [('asr_ready',False),('phase','loading'),('phase','error'),
                        ('model',None),('models',{'vision':'vision'}),('models',{'conversation':'chat'})]:
        original=app.state[field]
        app.state[field]=value
        assert not request()['done'] and not lines
        app.state[field]=original
    app.safety.last_review=time.time()-30
    assert not request()['done'] and not lines
    app.safety.enable(False)
    assert not request()['done'] and not lines


def test_safety_and_existing_playback_take_priority(ready):
    request, lines = ready
    app.speaker=SimpleNamespace(poll=lambda:None)
    assert not request()['done'] and not lines
    app.speaker=None
    i=app.safety_simulate()['incident']
    assert not request()['done'] and not lines
    app.safety.respond(i['id'],'help')
    assert not request()['done'] and not lines
    app.safety.acknowledge(i['id'])
    assert request().get('speech_id') and len(lines)==1


def test_unattended_reconnect_is_not_another_wake(ready):
    request, lines = ready
    app.app.state.hands_free_wake='power-up'
    assert request().get('speech_id')
    app.app.state.reachy_monitor_id='reconnect'
    assert request('reconnect')['done'] and len(lines)==1
    app.app.state.hands_free_wake='resume'
    assert request('reconnect').get('speech_id') and len(lines)==2


def test_failed_start_can_retry_and_never_repeats_started_audio(ready):
    request,lines=ready
    request()
    app.speech_snapshot()
    prior=app.app.state.ready_greeting
    row=prior['speech']
    row.update(state='failed')
    assert request()['done'] and len(lines)==1
    row.pop('robot_playback_at')
    assert not request()['done'] and len(lines)==1
    prior['retry_at']=0
    assert request().get('speech_id') and len(lines)==2
