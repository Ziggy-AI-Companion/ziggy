from safety import SafetyController, Assessment
import pytest

@pytest.fixture
def system(tmp_path):
    clock=[100.0]
    controller=SafetyController(tmp_path/'incidents.json',lambda:clock[0]);controller.enable(True)
    return controller,clock

def incident(c,verdict='possible'):
    return c.assess(Assessment(verdict=verdict,evidence='Visible posture transition'),c.clock()-1,c.clock())['incident']

def delivered(c,i):
    return c.delivered(i['id'],i['announcement_id'])

def test_uncertain_transition_checks_in_and_no_response_escalates(system):
    c,t=system;i=incident(c);assert i['state']=='checking'
    delivered(c,i);t[0]+=11;i=c.snapshot()['incident']
    assert i['attempt']==2 and i['state']=='checking'
    delivered(c,i);t[0]+=11;i=c.snapshot()['incident']
    assert i['state']=='alert' and not i['awaiting_response']
    delivered(c,i);t[0]+=100;assert c.snapshot()['incident']['deadline'] is None

def test_clear_fall_immediately_alerts(system):
    c,_=system;assert incident(c,'fall')['state']=='alert'

def test_failed_audio_delivery_does_not_wait_forever(system):
    c,t=system;incident(c);t[0]+=31;c.snapshot();t[0]+=31
    assert c.snapshot()['incident']['state']=='alert'

def test_reply_captured_before_timeout_can_finish_without_a_second_question(system):
    c,t=system
    i=incident(c)
    delivered(c,i)
    t[0]+=9.8
    c.processing_reply(i['id'],i['announcement_id'])
    t[0]+=.6
    assert c.snapshot()['incident']['attempt']==1
    assert c.spoken_verdict(i['id'],'okay','Yes, I am okay.')==i['announcement_id']
    assert c.snapshot()['incident']['state']=='resolved'
    assert c.spoken_verdict(i['id'],'okay','I am okay.') is None
    assert sum(r['event']=='response' for r in c.events)==1

def test_processing_time_is_bounded_and_cannot_clear_a_help_request(system):
    c,t=system
    i=incident(c)
    delivered(c,i)
    t[0]+=9.9
    c.processing_reply(i['id'],'stale')
    c.processing_reply('stale',i['announcement_id'])
    t[0]+=.2
    second=c.snapshot()['incident']
    assert second['attempt']==2
    delivered(c,second)
    t[0]+=9.95
    for _ in range(6):
        c.processing_reply(i['id'],second['announcement_id'])
        t[0]+=.5
    assert c.snapshot()['incident']['state']=='alert'
    assert c.spoken_verdict(i['id'],'okay','yes I am okay') is None
    assert c.snapshot()['incident']['state']=='alert'

def test_spoken_help_takes_precedence_over_a_delayed_reassurance(system):
    c,t=system
    i=incident(c)
    delivered(c,i)
    assert c.spoken_verdict('other','okay','I am fine') is None
    c.spoken_verdict(i['id'],'help','I need help')
    assert c.spoken_verdict(i['id'],'okay','I am okay') is None
    assert c.snapshot()['incident']['reason']=='Person requests help'

@pytest.mark.parametrize('words,outcome',[
    ('Yes, I am OK!', 'okay'),("I'm okay. Yes, I am okay.",'okay'),
    ('I am okay, I am okay, I am okay.','okay'),
    ("Yes I'm okay but I need help.",'help'),('I am okay, but I am hurt.','help'),
    ('I am okay but I am not sure',None),('okay',None),('Yes, yes',None),
    ("She says I'm okay.",None),('Are you okay?',None)
])
def test_spoken_confirmation_requires_the_whole_reply(words,outcome):
    from safety import explicit_reply
    assert explicit_reply(words)==outcome

def test_positive_reassurance_resolves_but_keeps_event(system):
    c,t=system;i=incident(c);c.respond(i['id'],'okay')
    assert c.snapshot()['incident']['state']=='resolved'
    assert len(c.events)==2
    assert incident(c)['state']=='resolved' # short possible-event cooldown
    assert incident(c,'fall')['state']=='resolved' # same acknowledged footage must not re-alert
    t[0]+=2
    assert incident(c,'fall')['state']=='alert' # a genuinely later strong event is not suppressed

def test_help_alert_does_not_start_repeated_timeout(system):
    c,t=system;i=incident(c);i=c.respond(i['id'],'help')['incident'];delivered(c,i)
    t[0]+=100;assert c.snapshot()['incident']['reason']=='Person requests help'

def test_repeated_unclear_response_alerts(system):
    c,_=system;i=incident(c);c.respond(i['id'],'unclear');c.respond(i['id'],'unclear')
    assert c.snapshot()['incident']['state']=='alert'

def test_no_event_does_not_clear_existing_incident(system):
    c,_=system;i=incident(c)
    c.assess(Assessment(verdict='no_event',evidence='Standing now'),90,99)
    assert c.snapshot()['incident']['id']==i['id']
    assert c.snapshot()['incident']['state']=='checking'

def test_uncertain_view_and_stale_reviews_are_not_green(system):
    c,t=system;c.assess(Assessment(verdict='unknown',evidence='Occluded'),90,99)
    assert c.snapshot()['health']=='view uncertain'
    t[0]+=16;assert c.snapshot()['health']=='review overdue'

def test_stale_reply_and_delivery_cannot_resolve_new_incident(system):
    c,_=system;i=incident(c)
    with pytest.raises(ValueError):c.respond('wrong','okay')
    c.delivered('wrong','wrong');assert c.snapshot()['incident']['deadline'] is None

def test_stopped_monitor_does_not_create_real_incident(system):
    c,_=system;c.enable(False)
    assert incident(c) is None
    assert c.assess(Assessment(verdict='possible',evidence='Simulation'),90,99,simulated=True)['incident']['simulated']

def test_invalid_model_assessment_rejected():
    with pytest.raises(ValueError):Assessment(verdict='probably yes',evidence='x')


def test_delivered_is_idempotent_and_logged(system):
    c,t=system;i=incident(c);delivered(c,i);deadline=c.incident['deadline']
    t[0]+=4;delivered(c,i)
    assert c.incident['deadline']==deadline
    assert sum(e['event']=='checkin_delivered' for e in c.events)==1


def test_new_transition_after_normal_activity_is_not_suppressed(system):
    c,t=system;i=incident(c);c.respond(i['id'],'okay');t[0]+=3
    c.assess(Assessment(verdict='no_event',evidence='Standing upright'),100,101)
    assert incident(c)['state']=='checking'

@pytest.mark.parametrize('text,outcome',[("I'm okay",'okay'),('I am okay.','okay'),('No, I am not okay','help'),('I need help','help'),("I'm okay but I cannot get up",None),('I am not sure I am okay',None),('yes',None)])
def test_explicit_reply_does_not_use_unsafe_substring_matching(text,outcome):
    from safety import explicit_reply
    assert explicit_reply(text)==outcome

def test_spoken_reassurance_is_persisted(system):
    import json
    c,t=system;i=incident(c)
    c.respond(i['id'],'okay',source='spoken',transcript="I'm okay")
    t[0]+=90
    assert c.snapshot()['incident']['state']=='resolved'
    assert not c.incident['awaiting_response']
    row=json.loads(c.path.read_text())[-1]
    assert row['source']=='spoken' and row['transcript']=="I'm okay"

def test_help_and_silence_explicitly_simulate_emergency_call(system):
    c,t=system;i=incident(c)
    assert 'simulating an emergency call' in c.respond(i['id'],'help')['incident']['announcement']
    c.respond(i['id'],'okay');t[0]+=21;i=incident(c)
    delivered(c,i);t[0]+=11;i=c.snapshot()['incident'];delivered(c,i);t[0]+=11
    i=c.snapshot()['incident']
    assert i['state']=='alert' and 'No call is being placed' in i['announcement']


def test_simulation_does_not_fake_real_review_health(system):
    c,t=system;c.assess(Assessment(verdict='possible',evidence='Simulation'),99,100,simulated=True)
    assert c.last_review is None

def test_temporal_followup_guard_is_narrow():
    from routing_choices import temporal_followup
    assert temporal_followup('What was he doing before that?')
    assert temporal_followup('What was he doing before he placed it on the chair?')
    assert not temporal_followup('Make that one sentence')
    assert not temporal_followup('What is a pillow made of?')


@pytest.mark.parametrize('action,state',[('monitor',None),('view_uncertain',None),('check_in','checking'),('alert','alert')])
def test_reasoner_actions_control_workflow_without_hazard_taxonomy(system,action,state):
    from safety import SafetyDecision
    c,t=system
    d=SafetyDecision(action=action,concern='Unfamiliar moving equipment',evidence='An observed concern outside a predefined taxonomy.',check_in='Are you okay?')
    i=c.assess(d.assessment(),99,100)['incident']
    assert (i['state'] if i else None)==state

def test_invalid_reasoner_action_cannot_execute_external_tool():
    from safety import SafetyDecision
    with pytest.raises(ValueError):SafetyDecision(action='call_911',concern='x',evidence='x')

def test_reasoner_question_used_for_checkin(system):
    from safety import SafetyDecision
    c,_=system
    d=SafetyDecision(action='check_in',concern='Unclear descent',evidence='Person descends behind furniture; landing hidden.',check_in='I noticed you went down. Are you okay?')
    assert c.assess(d.assessment(),99,100)['incident']['announcement']==d.check_in
