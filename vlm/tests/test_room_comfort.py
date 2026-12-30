"""Private, device-free checks for room use and document reading."""
import asyncio
import io
import base64
import time

from fastapi import HTTPException
from PIL import Image, ImageDraw
import pytest

import app
import companion
import document_reading as reader
from cosmos_safety import Observation
from safety import Assessment, SafetyController, explicit_reply


@pytest.mark.parametrize('text',[
    'Can you read the letter for me?', 'Read this letter.', 'Read this aloud.',
    'Can you read this for me?', 'What does this say?', 'Read this letter to me.',
    'Can you read the letter I am holding up?', 'Will you read my letter please?',
    'Can you tell me what is written on this paper?', 'What does this document say?',
    'Read my notebook.', 'Read this out loud.', 'Lee esta carta.', 'यह पत्र पढ़ो।',
    'Can you tell me what this letter says?', 'Read me this letter.',
    'Please read this document and tell me what it says.',
])
def test_explicit_page_reading(text):
    assert companion.intent(text)['task']=='document'


@pytest.mark.parametrize('text', ['Read it again.', 'Try again.', 'Can you see it now?',
                                  'How about now?', 'What about now?', 'Tell me what it says.'])
def test_document_retry_needs_previous_paper_question(text):
    assert companion.intent(text,'Read this letter to me.')['task']=='document'
    assert companion.intent(text,'What is the weather?')['task']=='chat'


@pytest.mark.parametrize('text', [
    'Can you read the weather forecast?', 'Read my medication reminders.',
    'What does this mean?', 'Can you tell me the news?', 'What should I do about a tax letter?',
])
def test_no_unrequested_page_capture(text):
    assert companion.intent(text)['task']=='chat'


def test_verbatim_document_requires_two_agreeing_readings(monkeypatch):
    image=Image.new('RGB',(400,200),'white')
    rows=[dict(x=.2,y=.2,right=.6,top=.6,text='Meet at 8 on Friday')]
    other=[dict(rows[0],text='Meet at 6 on Friday')]
    monkeypatch.setattr(reader,'_page_quality',lambda *_:'clear')
    pairs=iter([rows,other,rows,rows])
    monkeypatch.setattr(reader,'read',lambda *_:next(pairs))
    refusal=reader.verify_page([image,image],'en_US')
    assert refusal['issue']=='unstable'
    assert 'Friday' not in refusal['text'] and '8' not in refusal['text']
    good=reader.verify_page([image,image],'en_US')
    assert good['status']=='readable' and rows[0]['text'] in good['text']


def test_avoid_speaking_clipped_or_unreadable_letters(monkeypatch):
    image=Image.new('RGB',(400,200),'white')
    for rows,issue in [(None,'unavailable'),([],'no_text'),
                       ([dict(x=.01,y=.3,right=.8,top=.5,text='Clipped amount 52')],'clipped'),
                       ([dict(x=.2,y=.3,right=.8,top=.33,text='small 12')],'small')]:
        monkeypatch.setattr(reader,'read',lambda *_:rows)
        result=reader.verify_page([image,image],'en_US')
        assert result['issue']==issue and result['status']=='partial'
        assert '52' not in result['text'] and '12' not in result['text']


def test_page_logic_does_not_take_over_safety_worker_or_log_read_text(monkeypatch):
    monkeypatch.setattr(app,'engine',{'repo':'mock'})
    monkeypatch.setattr(app,'state',{'job':'safety','phase':'running'})
    monkeypatch.setattr(app,'safety_active',lambda:False)
    monkeypatch.setattr(app,'stream_tokens',lambda *a:pytest.fail('Unexpected model call'))
    events=[]
    monkeypatch.setattr(app,'metrics',events.append)
    def frame(offset):
        buf=io.BytesIO()
        image=Image.new('RGB',(640,360),'white')
        ImageDraw.Draw(image).text((80+offset,75),'Sample page',fill='black')
        image.save(buf,'JPEG')
        return 'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()
    req=companion.Inspection(identity='page',task='document',frame=frame(0),second_frame=frame(2),captured_at=time.time())
    def process(images,locale):
        assert len(images)==2
        return dict(text='private example',status='readable',issue='clear')
    monkeypatch.setattr(reader,'verify_page',process)
    assert asyncio.run(app.inspect_companion_view(req))['text']=='private example'
    assert app.state=={'job':'safety','phase':'running'}
    assert events[0]['outcome']=='clear' and 'private example' not in str(events)
    for changed in [dict(second_frame=None),dict(captured_at=time.time()-10)]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(app.inspect_companion_view(req.model_copy(update=changed)))
        assert error.value.status_code==422
    steps=iter([False,True])
    monkeypatch.setattr(app,'safety_active',lambda:next(steps))
    with pytest.raises(HTTPException) as error:asyncio.run(app.inspect_companion_view(req))
    assert error.value.status_code==409 and events[-1]['cancelled']


@pytest.mark.parametrize('down,loss,words',[
    (True,False,'Person on floor beside the bed.'),
    (False,True,'Person loses support and collapses on the bed.'),
    (True,True,'Person slides off bed onto floor.'),
    (True,False,'One person resting in bed. Another down on the floor.'),
])
def test_furniture_cannot_hide_a_positive_safety_fact(down,loss,words):
    o=Observation(action='monitor',kind='other',observation=words,
                  person_down=down,loss_of_support=loss)
    assert o.action=='check_in' and o.assessment().check_in_level=='direct'


@pytest.mark.parametrize('words',[
    "I'm okay, I'm just resting.", 'I am okay. I am lying in bed.',
    "Yes, I'm fine, thank you.", "Ziggy I'm okay.", "I'm okay, Ziggy.",
    "Yeah, I am okay.", "I'm okay, I'm just laying down on the bed.",
])
def test_clear_answer_while_resting(words):
    incident=dict(id='a',state='checking',awaiting_response=True)
    result=companion.route_speech(words,'Ziggy',incident,'a')
    assert result['kind']=='safety' and explicit_reply(result['transcript'])=='okay'


@pytest.mark.parametrize('words',[
    "I'm just resting.", "I'm lying on the bed.", "I'm okay but I need help.",
    "I'm okay. I can't get up.", "I am not fine.", "I'm okay, I'm just resting but it hurts.",
    "Tell her I'm okay.", 'Can you please read this letter?',
    "I'm okay. I am lying.", "Yeah.",
])
def test_never_assume_rest_or_a_question_is_safe(words):
    assert explicit_reply(words)!='okay'


def test_explain_silence_once_per_overdue_check_without_clearing_or_restarting(tmp_path,monkeypatch):
    import local_asr
    import threading
    import numpy as np
    now=[time.time()-80]
    c=SafetyController(tmp_path/'safety.json',lambda:now[0])
    c.enable(True)
    i=c.assess(Assessment(verdict='possible',evidence='possible fall'),now[0]-6,now[0]-3)['incident']
    assert not c.explain_paused_conversation(i['id'],now[0])
    for _ in range(2):
        c.delivered(i['id'],c.incident['announcement_id'])
        now[0]+=11
        c.snapshot()
    assert c.incident['state']=='alert'
    assert not c.explain_paused_conversation(i['id'],now[0])
    c.delivered(i['id'],c.incident['announcement_id'])
    assert not c.explain_paused_conversation(i['id'],now[0]-1)
    now[0]+=4
    monkeypatch.setattr(app,'safety',c)
    monkeypatch.setattr(app,'state',dict(phase='ready'))
    monkeypatch.setattr(app,'update_gpu',lambda *a,**kw:None)
    monkeypatch.setattr(app,'speaker',None)
    monkeypatch.setattr(app,'speech_echo',[])
    monkeypatch.setattr(app,'cancel_event',threading.Event())
    monkeypatch.setattr(app.reachy_device,'HOST','offline')
    events=[]
    monkeypatch.setattr(app,'metrics',events.append)
    def say(text,uncertain=False):
        monkeypatch.setattr(local_asr,'transcribe',lambda *args:dict(text=text,language='en',uncertain=uncertain))
        app.transcribe_worker(np.ones(16000,dtype='f')*.03,'auto',i['id'],now[0],now[0]-1)
        return app.state['result']
    assert say('Read this letter.',True)['kind']=='ignored'
    assert not c.incident['announcement']
    assert say('Read this letter.')['kind']=='ignored'
    assert events[-1]['explained_pause'] and 'letter' not in str(events)
    assert 'Before we continue' in c.incident['announcement']
    c.delivered(i['id'],c.incident['announcement_id'])
    assert say('What time is it?')['kind']=='ignored'
    assert not c.incident['announcement'] and c.incident['deadline'] is None
    assert c.incident['state']=='alert'
    assert say("I'm okay. I'm just resting.")['applied']=='okay'
    assert c.incident['state']=='resolved'
    now[0]+=3
    monkeypatch.setattr(local_asr,'transcribe',lambda *args:"I'm okay.")
    app.transcribe_worker(np.ones(16000,dtype='f')*.03,'auto',None,now[0],now[0]-1)
    assert app.state['result']['kind']=='ignored' and events[-1]['repeated_okay']
    monkeypatch.setattr(local_asr,'transcribe',lambda *args:"I need help.")
    app.transcribe_worker(np.ones(16000,dtype='f')*.03,'auto',None,now[0],now[0]-1)
    assert app.state['result']['kind']=='help' and c.incident['state']=='alert'


def test_speech_metrics_exclude_personal_details(monkeypatch):
    events=[]
    monkeypatch.setattr(app,'metrics',events.append)
    monkeypatch.setattr(app.reachy_device,'HOST','offline')
    row={'requested_at':100.,'robot_playback_at':100.75,'output':'reachy',
         'purpose':'conversation','text':'private response','id':'secret'}
    app.playback_finished(row,'completed')
    assert events[0]['start_ms']==750 and events[0]['outcome']=='completed'
    assert 'private' not in str(events) and 'secret' not in str(events)
