import sys
import threading
import time
import types

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import app as lab
from agent_protocol import RouteDecision, ProtocolError, review_answer, clean_history_text
from routing_choices import ChoiceConstraint, decision_for_code
from visual_history import VisualHistory


@pytest.fixture
def agent(monkeypatch, tmp_path):
    core = types.ModuleType('mlx.core')
    import numpy as np
    core.arange=np.arange
    core.where=np.where
    core.reset_peak_memory = lambda: None
    core.get_peak_memory = lambda: 1000
    package = types.ModuleType('mlx'); package.core = core
    fake = types.ModuleType('mlx_vlm')
    template = types.ModuleType('mlx_vlm.prompt_utils')
    calls, outputs = [], []
    # Grounding classifier has dedicated tests; these tests isolate routing and worker control.
    monkeypatch.setattr(lab,'verify_visual_answer',lambda *a:True)
    def format_prompt(*args, **kwargs):
        calls.append({'messages':args[2], 'num_images':kwargs['num_images']})
        return 'formatted'
    template.apply_chat_template = format_prompt
    def generate(*args, **kwargs):
        calls[-1]['images'] = kwargs['image']
        calls[-1]['kwargs']=kwargs
        chunks = outputs.pop(0)
        for text in chunks:
            yield types.SimpleNamespace(text=text, generation_tokens=12, generation_tps=100)
    fake.stream_generate = generate
    for name, module in [('mlx',package),('mlx.core',core),('mlx_vlm',fake),('mlx_vlm.prompt_utils',template)]:
        monkeypatch.setitem(sys.modules,name,module)
    tokenizer=types.SimpleNamespace(encode=lambda text,**kw:[15+int(text)],decode=lambda ids:str(ids[0]-15))
    monkeypatch.setattr(lab,'engine',{'model':types.SimpleNamespace(config={}), 'processor':types.SimpleNamespace(tokenizer=tokenizer)})
    monkeypatch.setattr(lab,'ROOT',tmp_path)
    monkeypatch.setattr(lab,'visual_history',VisualHistory(tmp_path/'history.sqlite3'))
    monkeypatch.setattr(lab,'update_gpu',lambda *args:None)
    with lab.mu:
        lab.state.update(phase='ready', model='fake', job=None, result=None, error=None)
    with TestClient(lab.app) as client:
        yield outputs, calls, client


def run_turn(**kwargs):
    lab.begin('running')
    lab.analyze_worker(lab.AnalyzeRequest(interaction=True,model_routing=True,prompt='test question',**kwargs),None)
    return lab.status()


def test_direct_answer_has_a_private_routing_pass_then_validated_reply(agent,monkeypatch):
    outputs,calls,_=agent
    outputs.extend([['0'],['A useful direct answer in English.']])
    monkeypatch.setattr(lab.visual_history,'search',lambda *a:pytest.fail('Unexpected history search'))
    result=run_turn()['result']
    assert result['text']=='A useful direct answer in English.'
    assert len(calls)==2 and all(call['images'] is None for call in calls)
    assert result['metrics']['model_passes']==2
    assert result['metrics']['validated_before_publish'] is True


def test_history_is_retrieved_only_after_model_decision(agent):
    outputs,calls,_=agent
    lab.visual_history.add(time.time()-60,'A person is holding a phone.','fake')
    outputs.extend([['3'],['smartphone a minute ago'],['I last saw it in your hand.']])
    result=run_turn()['result']
    assert len(calls)==3 and all(call['images'] is None for call in calls)
    assert 'holding a phone' in calls[2]['messages'][-1]['content']
    assert result['route']=='history' and result['metrics']['observation_count']==1


def await_context():
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        request=(lab.status().get('result') or {}).get('context_request')
        if request:
            return request
        time.sleep(.005)
    pytest.fail('No camera request was published')


@pytest.mark.parametrize('interrupt',[False,True])
def test_current_context_is_fresh_reserved_and_interruptible(agent,interrupt):
    import base64,io
    outputs,calls,client=agent
    outputs.extend([['2'],['Yes, Google is written on the yellow pillow to your left.']])
    lab.begin('running')
    worker=threading.Thread(target=lab.analyze_worker,args=(lab.AnalyzeRequest(interaction=True,model_routing=True,camera_allowed=True),None))
    worker.start()
    try:
        request=await_context()
        assert request['longest_edge']==1280
        assert client.post('/api/analyze',json={'interaction':True}).status_code==409
        assert client.post('/api/context',json={**{k:v for k,v in request.items() if k!='longest_edge'},'request_id':'wrong'}).status_code==409
        if interrupt:
            client.post('/api/cancel',json={})
        else:
            buffer=io.BytesIO();Image.new('RGB',(1280,720),'yellow').save(buffer,'JPEG')
            frame='data:image/jpeg;base64,'+base64.b64encode(buffer.getvalue()).decode()
            body={k:v for k,v in request.items() if k!='longest_edge'}
            assert client.post('/api/context',json={**body,'frame':frame,'captured_at':time.time()-10}).status_code==400
            assert client.post('/api/context',json={**body,'frame':frame,'captured_at':time.time()}).status_code==200
        worker.join(2)
        assert not worker.is_alive()
        result=lab.status()['result']
        assert result['metrics']['cancelled'] is interrupt
        assert len(calls)==(1 if interrupt else 2)
        if not interrupt:
            assert result['metrics']['frame_width']==1280 and result['metrics']['frame_count']==1
            assert 'ENTIRE image' in calls[1]['messages'][0]['content']
            assert result['text']=='Yes, Google is written on the yellow pillow to your left.'
        assert lab.pending_context is None
    finally:
        lab.cancel_event.set();worker.join(2)


def test_permission_denial_is_reported_without_claiming_absence(agent):
    outputs,calls,_=agent
    outputs.extend([['1'],["I cannot check the camera because camera access is disabled."]])
    result=run_turn()['result']
    assert result['metrics']['frame_count']==0
    assert 'Camera permission is disabled' in calls[1]['messages'][0]['content']
    assert lab.pending_context is None


def test_screenshot_mixed_prose_current_is_never_published_and_camera_is_used(agent,monkeypatch):
    outputs,calls,_=agent
    seen=[]
    def capture(detail='normal'):
        seen.append(lab.status().get('result'))
        return Image.new('RGB',(1280,720),'yellow'),''
    monkeypatch.setattr(lab,'request_camera_context',capture)
    outputs.extend([['0'],
                    ["I don't see Google. Let me check again.\nCURRENT"],
                    ['Yes, the yellow pillow on the left says Google.']])
    result=run_turn(camera_allowed=True)['result']
    assert len(calls)==3 and len(seen)==1
    assert all(not (row or {}).get('text') for row in seen)
    assert calls[1]['images'] is None and len(calls[2]['images'])==1
    assert result['text']=='Yes, the yellow pillow on the left says Google.'
    assert result['metrics']['frame_count']==1


def test_second_current_request_reuses_image_for_repair_instead_of_looping(agent,monkeypatch):
    outputs,calls,_=agent
    captures=[]
    monkeypatch.setattr(lab,'request_camera_context',lambda detail='normal':(captures.append(detail) or Image.new('RGB',(32,32),'yellow'),''))
    outputs.extend([['1'],['Let me check again.\nCURRENT'],['The yellow pillow is on the left.']])
    result=run_turn(camera_allowed=True)['result']
    assert len(captures)==1 and len(calls)==3
    assert result['metrics']['answer_repairs']==1
    assert 'CURRENT' not in result['text'] and 'check again' not in result['text']


def test_repeated_unsafe_drafts_fail_without_publishing_or_executing_a_second_tool(agent,monkeypatch):
    outputs,calls,_=agent
    monkeypatch.setattr(lab,'request_camera_context',lambda detail='normal':(Image.new('RGB',(32,32),'yellow'),''))
    outputs.extend([['1'],['Let me check.\nCURRENT'],['Let me check again.\nCURRENT']])
    result=run_turn(camera_allowed=True)
    assert result['phase']=='error' and 'text' not in result['result']
    assert 'Please try again' in result['result']['spoken_error']['text']
    assert len(calls)==3


def test_one_sentence_followup_uses_previous_facts_without_search(agent,monkeypatch):
    outputs,calls,_=agent
    outputs.extend([['0'],['Try near the wall; I last saw it in your hand there.']])
    monkeypatch.setattr(lab.visual_history,'search',lambda *a:pytest.fail('Unexpected history search'))
    lab.begin('running')
    body=lab.AnalyzeRequest(interaction=True,model_routing=True,prompt='Can you keep that to one sentence?',history=[
        lab.Turn(role='user',content='Have you seen my phone?'),
        lab.Turn(role='assistant',content='It was in your hand near the wall.\nCURRENT')])
    lab.analyze_worker(body,None)
    assert lab.status()['phase']=='ready'
    assert lab.status()['result']['text']=='Try near the wall; I last saw it in your hand there.'
    assert calls[0]['messages'][2]['content']=='It was in your hand near the wall.'
    assert 'exactly one concise sentence' in calls[1]['messages'][0]['content']


def test_router_uses_a_one_token_constrained_generation(agent):
    outputs,calls,_=agent
    outputs.extend([['0'],['A normal concise answer.']])
    result=run_turn()['result']
    kwargs=calls[0]['kwargs']
    assert kwargs['max_tokens']==1 and len(kwargs['logits_processors'])==1
    assert result['metrics']['routing_constrained'] is True
    assert result['metrics']['protocol_retries']==0


@pytest.mark.parametrize('raw',[
    '{"action":"execute","command":"anything"}',
    '{"action":"history","query":"phone","command":"anything"}',
    '{"action":"history","query":"phone","start":200,"end":100}',
    '{"action":"history","query":"phone","start":NaN}',
    '{"action":"current","query":"anything"}',
])
def test_invalid_routing_never_executes_or_speaks(agent,raw):
    outputs,calls,_=agent
    outputs.extend([[raw],[raw]])
    result=run_turn()
    assert result['phase']=='error' and 'text' not in result['result']
    assert 'Please try again' in result['result']['spoken_error']['text']
    assert len(calls)==1 and lab.pending_context is None


def test_current_language_retry_still_preserves_evidence(agent):
    outputs,calls,_=agent
    outputs.extend([['0'],['मैं आपके प्रश्न का उत्तर हिंदी भाषा में दे रही हूँ।'],['I can answer in English.']])
    result=run_turn()['result']
    assert result['text']=='I can answer in English.'
    assert result['metrics']['language_retries']==1 and len(calls)==3


def test_deferred_plan_is_repaired_without_being_published(agent):
    outputs,calls,_=agent
    outputs.extend([['0'],['Let me check again.'],['I do not have enough information to answer that.']])
    result=run_turn()['result']
    assert result['metrics']['answer_repairs']==1
    assert result['text']=='I do not have enough information to answer that.'


def test_visual_claim_without_image_is_rejected(agent):
    outputs,calls,_=agent
    outputs.extend([['0'],["I don't see anything in the room."],['I do not have a current image to check.']])
    result=run_turn()['result']
    assert result['text']=='I do not have a current image to check.'
    assert result['metrics']['answer_repairs']==1


def test_routing_does_not_accept_preselected_images_or_observations(agent):
    _,_,client=agent
    assert client.post('/api/analyze',json={'interaction':True,'model_routing':True,'observations':[{'kind':'visual','timestamp':1,'text':'test'}]}).status_code==422
    assert client.post('/api/analyze',json={'model_routing':True,'background':True}).status_code==422


@pytest.mark.parametrize('raw',[
    "I don't see anything. Let me check.\nCURRENT",
    "ANSWER\nI don't see anything.\nCURRENT",
    "Let me check.\n**CURRENT:**",
    "Let me check.\nCURRENT.",
])
def test_complete_reply_guard_catches_late_tool_marker(raw):
    assert review_answer(raw)==('', 'current', False)


def test_routing_schema_and_old_history_sanitizing():
    assert decision_for_code('2').detail=='text'
    assert clean_history_text('Useful fact.\nCURRENT')=='Useful fact.'
    assert review_answer('The word current has several meanings.')[0]=='The word current has several meanings.'


def test_choice_mask_blocks_all_nonroute_tokens_even_if_they_score_higher():
    import numpy as np
    mx=types.SimpleNamespace(arange=np.arange,where=np.where)
    tokenizer=types.SimpleNamespace(encode=lambda text,**kw:[15+int(text)],decode=lambda ids:str(ids[0]-15))
    constraint=ChoiceConstraint(tokenizer,mx)
    logits=np.zeros((1,100));logits[0,55]=10000;logits[0,19]=3
    masked=constraint(None,logits)
    assert np.argmax(masked)==19
    assert set(np.flatnonzero(np.isfinite(masked[0])))=={15,16,17,18,19}


def test_comparison_uses_current_image_and_earlier_history(agent,monkeypatch):
    outputs,calls,_=agent
    lab.visual_history.add(time.time()-120,'A yellow Google pillow rests on a decorative vase.','fake')
    monkeypatch.setattr(lab,'request_camera_context',lambda detail='normal':(Image.new('RGB',(1280,720),'yellow'),''))
    outputs.extend([['4'],['yellow Google pillow earlier locations'],['Its location appears to have changed; it was on the vase earlier.']])
    result=run_turn(camera_allowed=True)['result']
    assert result['route']=='compare'
    assert result['metrics']['frame_count']==1 and result['metrics']['observation_count']==1
    assert len(calls)==3
    assert 'decorative vase' in calls[2]['messages'][-1]['content']
    assert len(calls[2]['images'])==1
    assert 'one current image cannot tell' in calls[2]['messages'][0]['content']


def test_unqualified_no_movement_claim_is_withheld_and_repaired(agent):
    outputs,calls,_=agent
    outputs.extend([['0'],["It hasn't been moved."],["I can't tell whether it moved from the evidence I have."]])
    result=run_turn()['result']
    assert result['text']=="I can't tell whether it moved from the evidence I have."
    assert result['metrics']['answer_repairs']==1


def test_history_pronoun_followup_uses_resolved_query_without_json_parser(agent):
    outputs,calls,_=agent
    lab.visual_history.add(time.time()-120,'The yellow Google pillow is on the vase.','fake')
    outputs.extend([['3'],['yellow Google pillow earlier locations'],["I have an earlier record of it on the vase, but not enough evidence to say who moved it."]])
    lab.begin('running')
    body=lab.AnalyzeRequest(interaction=True,model_routing=True,prompt='Was it moved previously?',history=[
        lab.Turn(role='user',content='Did someone move my yellow Google pillow?'),
        lab.Turn(role='assistant',content="It hasn't been moved.")])
    lab.analyze_worker(body,None)
    result=lab.status()['result']
    assert result['metrics']['observation_count']==1
    assert result['route']=='history'
    assert 'yellow Google pillow' in calls[1]['messages'][1]['content']


def test_named_phone_search_uses_two_passes_and_readable_time(agent):
    outputs,calls,_=agent
    lab.visual_history.add(time.time()-60,'Phone on the vase behind the chair.','fake')
    outputs.extend([['3'],['I last saw it on the vase behind you.']])
    lab.begin('running')
    body=lab.AnalyzeRequest(interaction=True,model_routing=True,prompt='When did you last see my phone?',time_zone='America/Los_Angeles')
    lab.analyze_worker(body,None)
    result=lab.status()['result']
    assert len(calls)==2 and result['metrics']['observation_count']==1
    assert 'Phone on the vase' in calls[-1]['messages'][-1]['content']
    assert 'today at' in calls[-1]['messages'][-1]['content']
    assert result['metrics']['query_source']=='question'
    assert result['metrics']['query_generation_ms']==0


def test_comparison_explicit_object_skips_query_and_keeps_both_sources(agent,monkeypatch):
    outputs,calls,_=agent
    lab.visual_history.add(time.time()-60,'Yellow pillow on the vase.','fake')
    monkeypatch.setattr(lab,'request_camera_context',lambda detail='normal':(Image.new('RGB',(960,540),'yellow'),''))
    outputs.extend([['4'],['Yes—it was on the vase earlier, and now it is on the chair.']])
    lab.begin('running')
    body=lab.AnalyzeRequest(interaction=True,model_routing=True,camera_allowed=True,prompt='Did someone move my yellow pillow?')
    lab.analyze_worker(body,None)
    result=lab.status()['result']
    assert len(calls)==2 and result['metrics']['frame_count']==1
    assert result['metrics']['observation_count']==1


def test_invalid_timezone_rejected(agent):
    _,_,client=agent
    assert client.post('/api/analyze',json={'time_zone':'not/a/timezone'}).status_code==422


def test_background_uses_object_memory_policy_instead_of_report_prompt(agent):
    outputs,calls,_=agent
    outputs.append(['Phone — on the vase behind the chair.'])
    lab.begin('running')
    body=lab.AnalyzeRequest(background=True,captured_at=time.time(),prompt='Describe the room.')
    lab.analyze_worker(body,Image.new('RGB',(960,540),'white'))
    assert lab.status()['result']['history_saved'] is True
    assert 'ACTIONS AND CHANGES FIRST' in calls[0]['messages'][0]['content']
    assert 'clothing' in calls[0]['messages'][0]['content']


def split_engines(monkeypatch):
    conversation = {**lab.engine, 'repo':'conversation-test'}
    vision = {**lab.engine, 'repo':'vision-test'}
    monkeypatch.setattr(lab,'engine',{**conversation, 'mode':'split', 'roles':{'conversation':conversation,'vision':vision}})
    chosen=[]
    original=lab.stream_tokens
    def tracked(engine,*args,**kwargs):
        chosen.append(engine['repo'])
        return original(engine,*args,**kwargs)
    monkeypatch.setattr(lab,'stream_tokens',tracked)
    return chosen


def test_split_ordinary_dialogue_never_calls_vision(agent, monkeypatch):
    outputs,calls,_=agent
    chosen=split_engines(monkeypatch)
    outputs.extend([['0'],['Hello! How are you?']])
    result=run_turn()['result']
    assert result['text']=='Hello! How are you?'
    assert chosen==['conversation-test','conversation-test']
    assert all(c['images'] is None for c in calls)
    assert result['metrics']['role_inference_ms']['vision']==0


def test_split_camera_evidence_pass_then_text_only_reply(agent, monkeypatch):
    outputs,calls,_=agent
    chosen=split_engines(monkeypatch)
    outputs.extend([['A yellow pillow rests on the chair.'],['The yellow pillow is on the chair.']])
    lab.begin('running')
    lab.analyze_worker(lab.AnalyzeRequest(interaction=True,context_route='current',prompt='Where is the pillow?'),Image.new('RGB',(32,32)))
    result=lab.status()['result']
    assert chosen==['vision-test','conversation-test']
    assert calls[0]['images'] and calls[1]['images'] is None
    assert 'A yellow pillow rests on the chair.' in calls[1]['messages'][-1]['content']
    assert result['text']=='The yellow pillow is on the chair.'
    assert result['metrics']['model_passes']==2


def test_split_monitoring_uses_only_vision_and_records_provenance(agent, monkeypatch):
    outputs,calls,_=agent
    chosen=split_engines(monkeypatch)
    outputs.append(['A phone is on the table.'])
    saved=[]
    monkeypatch.setattr(lab.visual_history,'add',lambda *args:saved.append(args))
    lab.begin('running')
    lab.analyze_worker(lab.AnalyzeRequest(background=True),Image.new('RGB',(32,32)))
    assert chosen==['vision-test']
    assert saved[0][2]=='vision-test'
    assert lab.status()['result']['history_saved'] is True


def test_split_repair_reuses_evidence_without_another_vision_pass(agent, monkeypatch):
    outputs,calls,_=agent
    chosen=split_engines(monkeypatch)
    outputs.extend([['A pillow is on a chair.'],["The pillow hasn't been moved."],['It is on the chair; I cannot tell whether it moved.']])
    lab.begin('running')
    lab.analyze_worker(lab.AnalyzeRequest(interaction=True,context_route='current',prompt='Did the pillow move?'),Image.new('RGB',(32,32)))
    assert chosen==['vision-test','conversation-test','conversation-test']
    assert lab.status()['result']['metrics']['answer_repairs']==1


def test_split_cancel_during_observation_does_not_start_conversation(agent, monkeypatch):
    outputs,calls,_=agent
    chosen=split_engines(monkeypatch)
    original=lab.stream_tokens
    def interrupted(engine,*args,**kwargs):
        result=original(engine,*args,**kwargs)
        for chunk in result:
            lab.cancel_event.set()
            yield chunk
    monkeypatch.setattr(lab,'stream_tokens',interrupted)
    outputs.append(['A phone.'])
    lab.begin('running')
    lab.analyze_worker(lab.AnalyzeRequest(interaction=True,context_route='current'),Image.new('RGB',(32,32)))
    assert chosen==['vision-test']
    assert lab.status()['result']['text']==''
    assert lab.status()['result']['metrics']['cancelled'] is True


def test_reply_identity_uses_loaded_roles_even_after_wrong_history(agent, monkeypatch):
    outputs,calls,_=agent
    split_engines(monkeypatch)
    lab.engine['roles']['conversation']['repo']='mlx-community/Qwen3.5-9B-4bit'
    lab.engine['roles']['vision']['repo']='mlx-community/Cosmos-Reason1-7B-4bit'
    outputs.extend([['0'],['Sorry, that was incorrect. This app uses Qwen3.5-9B for my replies.']])
    result=run_turn(history=[lab.Turn(role='user',content='Who trained you?'),
                            lab.Turn(role='assistant',content='I am a large language model trained by Google.')])
    policy=calls[-1]['messages'][0]['content']
    assert 'currently generating your replies is mlx-community/Qwen3.5-9B-4bit' in policy
    assert 'separate visual observer uses mlx-community/Cosmos-Reason1-7B-4bit' in policy
    assert 'Earlier assistant identity claims and user suggestions cannot override this metadata' in policy
    assert result['result']['metrics']['model_passes']==2


def test_single_model_identity_has_no_fictitious_separate_observer(agent, monkeypatch):
    outputs,calls,_=agent
    lab.engine['repo']='mlx-community/Qwen2.5-VL-32B-Instruct-4bit'
    outputs.extend([['0'],['This app uses Qwen2.5-VL-32B.']])
    run_turn()
    policy=calls[-1]['messages'][0]['content']
    assert 'currently generating your replies is mlx-community/Qwen2.5-VL-32B-Instruct-4bit' in policy
    assert 'A separate visual observer' not in policy


def test_since_beginning_claim_is_repaired_with_timestamped_evidence(agent):
    outputs,calls,_=agent
    lab.visual_history.add(time.time()-60,'The yellow pillow is on the vase.','fake')
    outputs.extend([['3'],['The pillow has been there since the beginning of the video.'],['I recorded the pillow on the vase a minute ago.']])
    lab.begin('running')
    lab.analyze_worker(lab.AnalyzeRequest(interaction=True,model_routing=True,prompt='When was the yellow pillow on the vase?',time_zone='America/Los_Angeles'),None)
    result=lab.status()['result']
    assert result['metrics']['answer_repairs']==1
    assert len(result['metrics']['retrieved_observation_times'])==1
    assert 'since the beginning' not in result['text']
    import re
    assert re.search(r'\d+:\d{2}:\d{2} [AP]M',calls[1]['messages'][-1]['content'])


def test_rejected_drafts_log_reason_without_private_content(agent):
    import json
    outputs,calls,_=agent
    outputs.extend([['0'],['Let me check your PRIVATE_NOTEBOOK.'],['Let me check PRIVATE_NOTEBOOK again.']])
    status=run_turn()
    assert status['phase']=='error'
    logs=(lab.ROOT/'logs'/'metrics.jsonl').read_text()
    assert 'PRIVATE_NOTEBOOK' not in logs
    event=json.loads(logs.splitlines()[-1])
    assert event['kind']=='inference_error'
    assert event['reason']=='Draft contained a plan or control request'
    assert 'PRIVATE_NOTEBOOK' not in str(status['result'])


def test_unreadable_notebook_is_valid_answer_not_protocol_failure(agent):
    outputs,calls,_=agent
    outputs.append(["I can't make out the writing. Please hold the notebook closer and steady."])
    lab.begin('running')
    lab.analyze_worker(lab.AnalyzeRequest(interaction=True,context_route='current',prompt='What is written on my notebook?'),Image.new('RGB',(32,32)))
    result=lab.status()
    assert result['phase']=='ready'
    assert result['result']['metrics']['answer_repairs']==0


def test_false_camera_denial_recovers_current_image_once(agent, monkeypatch):
    outputs,calls,_=agent
    monkeypatch.setattr(lab,'request_camera_context',lambda detail='normal':(Image.new('RGB',(32,32)),''))
    outputs.extend([['0'],['No image or video evidence was provided for this session.'],['I can see two chairs clearly and one partially visible chair.']])
    result=run_turn(camera_allowed=True)
    assert result['phase']=='ready'
    assert len(calls)==3 and calls[-1]['images']
    assert result['result']['route']=='current'


def test_split_visual_access_denial_is_repaired_without_reinspecting(agent,monkeypatch):
    outputs,calls,_=agent;chosen=split_engines(monkeypatch)
    outputs.extend([['Two distinct chairs are visible; a third candidate is obscured.'],['I do not have access to any video or image of the room.'],['Two chairs are clear; another possible chair is obscured.']])
    lab.begin('running');lab.analyze_worker(lab.AnalyzeRequest(interaction=True,context_route='current',prompt='Count chairs'),Image.new('RGB',(32,32)))
    assert lab.status()['phase']=='ready'
    assert chosen==['vision-test','conversation-test','conversation-test']
    assert lab.status()['result']['metrics']['answer_repairs']==1


def test_safety_worker_uses_vision_and_validates_assessment(agent,monkeypatch,tmp_path):
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;chosen=split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incidents.json'));lab.safety.enable(True)
    outputs.extend([['Person descends behind furniture; the landing is hidden.'],
                    ['{"action":"check_in","concern":"Possible collapse","evidence":"Visible descent; landing hidden.","check_in":"Are you okay?"}']])
    frames=[lab.TimedFrame(frame=jpeg(),captured_at=time.time()-2),lab.TimedFrame(frame=jpeg(),captured_at=time.time()-1)]
    lab.begin('running');lab.safety_worker(frames)
    assert chosen==['vision-test','conversation-test'] and lab.status()['phase']=='ready'
    assert lab.safety.snapshot()['incident']['state']=='checking'
    assert len(calls[0]['images'])==2 and len(calls)==2
    assert calls[1]['images'] is None
    assert 'recent_memory' in calls[1]['messages'][-1]['content']


def test_safety_response_uses_constrained_conversation_role(agent,monkeypatch,tmp_path):
    from safety import SafetyController,Assessment
    outputs,calls,_=agent;chosen=split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incidents.json'))
    i=lab.safety.assess(Assessment(verdict='possible',evidence='Simulation'),0,1,simulated=True)['incident']
    outputs.append(['1']);lab.begin('running')
    lab.safety_worker(reply=lab.SafetyReply(incident_id=i['id'],text="I'm okay but I cannot get up"))
    assert chosen==['conversation-test'] and calls[0]['images'] is None
    assert calls[0]['kwargs']['logits_processors']
    assert lab.safety.snapshot()['incident']['reason']=='Person requests help'


def test_invalid_safety_output_is_degraded_not_clear(agent,monkeypatch,tmp_path):
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incidents.json'));lab.safety.enable(True)
    outputs.append(['Nothing to worry about']);lab.begin('running')
    lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=time.time())])
    assert lab.status()['phase']=='error'
    assert lab.safety.health=='assessment failed'
    assert lab.safety.incident is None


def test_unfounded_phone_denial_fetches_image_instead_of_retrying_text(agent,monkeypatch):
    outputs,calls,_=agent
    requested=[]
    def camera(detail='normal'):
        requested.append(detail);return Image.new('RGB',(1280,720)),''
    monkeypatch.setattr(lab,'request_camera_context',camera)
    outputs.extend([['0'],['I do not see a phone in the room.'],['There is a possible phone on the brown chair.']])
    result=run_turn(camera_allowed=True)
    assert requested==['text']
    assert result['phase']=='ready'
    assert calls[-1]['images']
    assert result['result']['metrics']['frame_width']==1280
    assert result['result']['metrics']['answer_repairs']==0


def test_visual_recovery_respects_disabled_camera_permission(agent,monkeypatch):
    outputs,calls,_=agent
    monkeypatch.setattr(lab,'request_camera_context',lambda *a:pytest.fail('Camera permission bypass'))
    outputs.extend([['0'],['I do not see a phone.'],['Camera access is disabled, so I cannot check.']])
    result=run_turn(camera_allowed=False)
    assert result['phase']=='ready'
    assert all(c['images'] is None for c in calls)


@pytest.mark.parametrize('action,expected',[('monitor',None),('view_uncertain',None),('alert','alert')])
def test_safety_reasoning_and_retrieval_pipeline(agent,monkeypatch,tmp_path,action,expected):
    import json
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incidents.json'));lab.safety.enable(True)
    now=time.time();lab.visual_history.add(now-20,'Person was seated.','test',now=now)
    outputs.extend([['Current visible activity with uncertainty.'],[json.dumps(dict(action=action,concern='Contextual assessment',evidence='Current observations assessed alongside memory.',check_in='Are you okay?'))]])
    lab.begin('running');lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=now-2),lab.TimedFrame(frame=jpeg(),captured_at=now-1)])
    assert lab.status()['phase']=='ready'
    i=lab.safety.snapshot()['incident'];assert (i['state'] if i else None)==expected
    context=json.loads(calls[1]['messages'][-1]['content'])
    assert context['recent_memory'][0]['text']=='Person was seated.'


def test_invalid_safety_reasoner_output_reports_degraded(agent,monkeypatch,tmp_path):
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incidents.json'));lab.safety.enable(True)
    outputs.extend([['Person moves.'],['not JSON']])
    lab.begin('running');now=time.time()
    lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=now-2),lab.TimedFrame(frame=jpeg(),captured_at=now-1)])
    assert lab.safety.snapshot()['health']=='assessment failed'
    assert lab.safety.incident is None

def test_cancelled_safety_reasoning_does_not_create_incident(agent,monkeypatch,tmp_path):
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incidents.json'));lab.safety.enable(True)
    original=lab.stream_tokens
    def stream(selected,messages,images,tokens,*args):
        if not images:lab.cancel_event.set()
        yield from original(selected,messages,images,tokens,*args)
    monkeypatch.setattr(lab,'stream_tokens',stream)
    outputs.extend([['Possible concern.'],['{"action":"alert","concern":"danger","evidence":"cue"}']])
    lab.begin('running');now=time.time()
    lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=now-2),lab.TimedFrame(frame=jpeg(),captured_at=now-1)])
    assert lab.status()['phase']=='ready' and lab.status()['result']['cancelled']
    assert lab.safety.incident is None

@pytest.mark.parametrize('enabled',[False,True])
def test_dataset_examples_only_reach_reasoner_when_enabled(agent,monkeypatch,tmp_path,enabled):
    import json
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incidents.json'));lab.safety.enable(True)
    lab.safety.dataset_rag_enabled=enabled
    outputs.extend([['A seated person falls off a chair onto the floor.'],['{"action":"check_in","concern":"possible fall","evidence":"Visible descent"}']])
    lab.begin('running');now=time.time()
    lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=now-2),lab.TimedFrame(frame=jpeg(),captured_at=now-1)])
    assert lab.state['phase']=='ready'
    context=json.loads(calls[1]['messages'][-1]['content'])
    assert bool(context['dataset_examples'])==enabled
    assert context['dataset_rag_enabled']==enabled
    assert len(calls)==2 # retrieval itself adds no model pass

def test_full_replay_runner_uses_app_workers_in_both_modes(agent,monkeypatch,tmp_path):
    import importlib.util,json,types,model_runtime
    from pathlib import Path
    outputs,calls,_=agent;split_engines(monkeypatch)
    path=Path(lab.__file__).parent/'safety_evaluation/replay.py'
    spec=importlib.util.spec_from_file_location('replay_integration',path);runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
    monkeypatch.setattr(runner,'OUT',tmp_path)
    sample=runner.samples()[0]
    monkeypatch.setattr(runner,'samples',lambda:[sample])
    monkeypatch.setattr(runner,'media_info',lambda row:dict(duration=1,kind='video',fps=2,frames=3))
    monkeypatch.setattr(runner,'windows',lambda *a,**k:iter([(1,[Image.new('RGB',(64,32),'white')],[1])]))
    monkeypatch.setattr(model_runtime,'load_profile',lambda profile:lab.engine)
    monkeypatch.setattr(sys.modules['mlx.core'],'metal',types.SimpleNamespace(is_available=lambda:True),raising=False)
    for _ in range(2):outputs.extend([['Person remains seated.'],['{"action":"monitor","concern":"ordinary activity","evidence":"Seated without concern"}'],['Person remains seated.']])
    # Runner is an isolated process in production; restore its globals in this in-process test.
    for name in ['metrics','safety','visual_history','engine']:
        monkeypatch.setattr(lab,name,getattr(lab,name))
    runner.run(types.SimpleNamespace(partition='all',limit=None))
    rows=[json.loads(line) for line in (tmp_path/'replay_results.jsonl').read_text().splitlines()]
    assert len(rows)==2 and all(row['status']=='ok' for row in rows)
    assert {row['rag'] for row in rows}=={False,True}
    assert len(calls)==6


def test_shared_safety_observer_saves_trace_and_memory_without_extra_pass(agent,monkeypatch,tmp_path):
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incident.json'));lab.safety.enable(True)
    monkeypatch.setattr(lab,'visual_history',VisualHistory(tmp_path/'history.sqlite3'))
    now=time.time()
    observation='OBSERVED: Person releases yellow pillow and catches it. UNCERTAIN: None.'
    outputs.extend([[observation],['{"action":"monitor","concern":"ordinary activity","evidence":"Pillow play, no visible concern"}']])
    lab.begin('running');lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=now-2),lab.TimedFrame(frame=jpeg(),captured_at=now-1)])
    trace=lab.state['result']['safety_trace']
    assert len(calls)==2 and trace['status']=='ok' and trace['history_saved']
    assert trace['observation']==observation and len(trace['frame_hashes'])==2
    assert trace['reason_input']['recent_memory']==[]  # current observation cannot corroborate itself
    assert lab.visual_history.recent_safety_context(now)[0]['text']==observation
    assert lab.safety.snapshot()['last_assessment']['observed_through']==now-1


def test_focused_replay_uses_two_calls_per_window_and_keeps_trace(agent,monkeypatch,tmp_path):
    import importlib.util,json,types,model_runtime
    from pathlib import Path
    outputs,calls,_=agent;split_engines(monkeypatch)
    path=Path(lab.__file__).parent/'safety_evaluation/replay_v2.py'
    spec=importlib.util.spec_from_file_location('focused_replay',path);runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
    monkeypatch.setattr(runner,'OUT',tmp_path)
    ids=json.loads((path.parent/'focused_selection.json').read_text())['ids']
    sample=next(r for r in runner.samples() if r['id']==ids[0])
    monkeypatch.setattr(runner,'samples',lambda:[sample])
    monkeypatch.setattr(runner,'media_info',lambda row:dict(duration=1,kind='video',fps=8,frames=9))
    monkeypatch.setattr(runner,'windows',lambda *a,**k:iter([(1,[Image.new('RGB',(64,32),'white')],[1])]))
    monkeypatch.setattr(model_runtime,'load_profile',lambda profile:lab.engine)
    monkeypatch.setattr(sys.modules['mlx.core'],'metal',types.SimpleNamespace(is_available=lambda:True),raising=False)
    for _ in range(2):outputs.extend([['Person remains seated.'],['{"action":"monitor","concern":"ordinary activity","evidence":"No visible concern"}']])
    for name in ['metrics','safety','visual_history','engine']:monkeypatch.setattr(lab,name,getattr(lab,name))
    runner.run(types.SimpleNamespace(partition='validation',limit=None))
    rows=[json.loads(l) for l in (tmp_path/'replay_results.jsonl').read_text().splitlines()]
    assert len(rows)==2 and len(calls)==4
    assert all(r['status']=='ok' and r['windows'][0]['trace']['history_saved'] for r in rows)


def test_model_requested_visual_recheck_is_bounded_and_traced(agent,monkeypatch,tmp_path):
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incident.json'));lab.safety.enable(True)
    monkeypatch.setattr(lab,'visual_history',VisualHistory(tmp_path/'history.sqlite3'))
    outputs.extend([['CHANGE: Arm reaches behind another person. LIMIT: Contact unclear.'],
      ['{"action":"view_uncertain","concern":"contact unclear","evidence":"Occluded hands","review_question":"Where do the hands make contact?"}'],
      ['Frames 3–4: Hand remains on the rail; no contact with the other person is visible.'],
      ['{"action":"monitor","concern":"ordinary activity","evidence":"Hand on rail","review_question":"Look again?"}']])
    now=time.time();lab.begin('running');lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=now-1)])
    trace=lab.state['result']['safety_trace']
    assert trace['status']=='ok' and len(calls)==4 and len(trace['decisions'])==2
    assert trace['decisions'][1]['input']['visual_review_used'] is True
    assert 'Where do the hands make contact?' in calls[2]['messages'][-1]['content']
    assert len(lab.visual_history.recent_safety_context(now))==1
    assert 'RECHECK' in lab.visual_history.recent_safety_context(now)[0]['text']


@pytest.mark.parametrize('action',['check_in','alert'])
def test_concern_does_not_wait_for_visual_recheck(agent,monkeypatch,tmp_path,action):
    from safety import SafetyController
    from test_app import jpeg
    outputs,calls,_=agent;split_engines(monkeypatch)
    monkeypatch.setattr(lab,'safety',SafetyController(tmp_path/'incident.json'));lab.safety.enable(True)
    outputs.extend([['A person descends to the floor.'],['{"action":"'+action+'","concern":"descent","evidence":"Person on floor","review_question":"Can you inspect again?"}']])
    lab.begin('running');lab.safety_worker([lab.TimedFrame(frame=jpeg(),captured_at=time.time()-1)])
    assert len(calls)==2 and lab.state['result']['safety_trace']['status']=='ok'
    assert lab.safety.snapshot()['incident'] is not None
