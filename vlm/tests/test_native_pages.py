
"""Local regression tests for page capture, camera holds and verified excerpts."""
from types import SimpleNamespace
import math

import pytest
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient

import companion
import document_reading as doc
import reachy_device as device


def test_page_lease_suspends_only_tracking_and_releases_on_danger(monkeypatch):
    calls = []
    now = [500]
    danger = [False]

    class Head:
        owns_motors = False
        follow_yaw = None
        follow_pitch = 0

        def __init__(self, request): pass
        def raise_head(self): calls.append('wake')
        def rest(self): calls.append('rest')
        def check(self): pass

        def follow(self, yaw, limit, pitch):
            calls.append('turn')
            self.follow_yaw = math.radians(yaw)
            return yaw

        def center_after_follow(self):
            calls.append('center')
            self.follow_yaw = None

    monkeypatch.setenv('VLM_PORT','8769')
    monkeypatch.setattr(device,'HOST','127.0.0.1')
    monkeypatch.setattr(device,'MonitoringHead', Head)
    monkeypatch.setattr(device,'time', SimpleNamespace(monotonic=lambda:now[0]))
    monkeypatch.setattr(device,'request',lambda *args: (_ for _ in ()).throw(OSError()))
    app=FastAPI()
    device.register(app,lambda:danger[0],lambda:SimpleNamespace(face_speaker=True,walk_follow=True))
    with TestClient(app) as client, client.websocket_connect('/api/reachy/monitor-head',
            headers={'origin':'http://127.0.0.1:8769'}) as ws:
        assert ws.receive_json()['state']=='upright'
        def send(command):
            ws.send_text(command)
            return ws.receive_json()
        def center():
            assert ws.receive_json()['event']=='follow_centering'
            assert ws.receive_json()['event']=='follow_centered'
        for stop in ('page_release','expire','hazard'):
            now[0]+=2
            assert send('follow/8/0/room')['yaw']==8
            assert send('page_hold')['event']=='done'
            now[0]+=4
            assert send('follow/2/0/room')['event']=='declined'
            assert send('listen_cue')['event']=='declined'
            assert calls[-1]=='turn'
            if stop=='expire':
                now[0]+=2
                ws.send_text('seen')
            elif stop=='hazard':
                danger[0]=True
                assert send('page_hold')['event']=='declined'
            else:
                assert send(stop)['event']=='done'
            center()
        assert send('stop')['state']=='resting'
    assert calls==['wake','turn','center','turn','center','turn','center','rest']


@pytest.mark.parametrize('prompt',[
    'Can you read this printed letter?', 'Read the letter in my hand.',
    '¿Puedes leer esta carta?', 'Léeme el documento.', 'What is on this paper?'])
def test_natural_request(prompt):
    assert companion.intent(prompt)['task']=='document'


def test_ambiguous_print_is_never_completed_by_guessing(monkeypatch):
    a,b=object(),object()
    calls=[]
    def verify(pair,locale,**kw):
        calls.append((pair,kw))
        return {'status':'partial','issue':'unstable','text':'Try again'}
    monkeypatch.setattr(doc,'verify_page',verify)
    monkeypatch.setattr(doc,'page_view',lambda image:image)
    result,views=doc.read_pair([a,b],'en_US')
    assert result['status']=='partial' and views==[a,b]
    assert len(calls)==2 and calls[1][1]['corrected']


def test_page_extraction_needs_visible_edges():
    from PIL import Image, ImageDraw
    page=Image.new('RGB',(760,480),'#302f2d')
    d=ImageDraw.Draw(page)
    d.rectangle((230,35,530,445),fill='#eeeeee')
    for y in range(100,300,36):
        d.text((252,y),'This is my letter.',fill='#151515',font_size=22)
    assert doc.page_view(page).width>400
    assert doc.page_view(page.crop((310,0,760,480))) is None
    assert doc.page_view(Image.new('RGB',(760,480),'white')) is None


def test_excerpt_never_splices_around_an_uncertain_deadline():
    def rows(lines):
        return [dict(text=text,x=.2,right=.8,y=.8-i*.12,top=.85-i*.12)
                for i,text in enumerate(lines)]
    first=rows(['Your library card is ready.', 'Pick it up at the front desk.',
                'Please come before May 16.', 'Thank you.'])
    second=[line.copy() for line in first]
    second[2]['text']='Please come before May 18.'
    part=doc.agreed_excerpt(first,second,'en_US')
    assert 'only verify' in part and 'front desk' in part
    assert 'May' not in part and 'Thank' not in part
    assert doc.agreed_excerpt(first,second[:2],'en_US') is None
    second[0]['text']='Other page.'
    assert doc.agreed_excerpt(first,second,'en_US') is None


def test_dense_page_excerpt_handles_shifted_lines_without_reading_an_edge():
    def line(i,text):
        return dict(x=.15,right=.85,y=.92-i*.03,top=.94-i*.03,text=text)
    left=[line(0,'Cut-off line 99'),line(1,'Bring a copy of the form.'),
          line(2,'The front desk is open.'),line(3,'An appointment is required.'),
          line(4,'Please keep this letter for your records.'),
          line(5,'The library is located in the community center.'),
          line(6,'The next reading group meets in the garden.'),
          line(7,'Payment due May 16.'),line(8,'Later line.')]
    left[0]['x']=.01
    right=[dict(r) for i,r in enumerate(left) if i!=2]
    right[-2]['text']='Payment due May 18.'
    part=doc.agreed_excerpt(left,right,'en_US')
    assert 'only verify' in part and 'appointment' in part and 'garden' in part
    for word in ['99','May','form','Later']:
        assert word not in part
    assert doc.agreed_excerpt(left,[dict(r,x=.45) for r in right],'en_US') is None


def test_cropped_page_can_offer_verified_interior_only(monkeypatch):
    from PIL import Image
    monkeypatch.setenv('NATIVE_ZIGGY','1')
    rows=[dict(x=.25,right=.8,y=.8-.08*i,top=.85-.08*i,text=text)
          for i,text in enumerate(['Never read 87','This is the second line.',
                                    'This is the third line.','Keep the letter.'])]
    rows[0]['x']=.005
    monkeypatch.setattr(doc,'read',lambda *_:rows)
    monkeypatch.setattr(doc,'_page_quality',lambda im,lines:'clear')
    monkeypatch.setattr(doc,'page_view',lambda im:None)
    result,_=doc.read_pair([Image.new('RGB',(800,600)) for _ in range(2)],'en_US')
    assert result['status']=='partial' and result['issue']=='excerpt'
    assert '87' not in result['text'] and 'second line' in result['text']


def test_long_matching_passage_ends_at_a_whole_line():
    rows=[dict(x=.1,right=.88,y=.9-i*.035,top=.93-i*.035,text=f'Line {i} contains some useful information for our readers.')
          for i in range(22)]
    partial=doc.agreed_excerpt(rows,rows,'en_US')
    assert 'Line 0' in partial and 'Line 21' not in partial
    assert partial.endswith('readers.”')

def test_snapshot_checks_numbers_on_same_picture_and_keeps_other_lines(monkeypatch):
    im=Image.new('RGB',(720,480),'white')
    def row(y,text):
        return dict(text=text,confidence=1,x=.2,right=.8,y=y,top=y+.05)
    def ocr(view,locale,**kwargs):
        return [row(.7,'Dear reader.'),row(.5,'May 16' if view.width==720 else 'May 18'),row(.2,'See you soon.')]
    monkeypatch.setattr(doc,'read',ocr)
    monkeypatch.setattr(doc,'page_view',lambda *a:None)
    monkeypatch.setattr(doc,'_page_quality',lambda *a:'clear')
    result=doc.read_snapshot(im,'en_US')
    assert result['issue']=='excerpt' and result['lines']==2
    assert 'Dear reader' in result['text'] and 'See you soon' in result['text']
    assert 'May' not in result['text']


def test_slow_accurate_engine_uses_bounded_rapid_ocr(monkeypatch):
    def ocr(view,locale,**kw):
        assert kw['timeout']<=1.6
        if not kw.get('fast'):return None
        return [dict(text='Open house',confidence=.5,x=.2,right=.6,y=.4,top=.5)]
    monkeypatch.setattr(doc,'read',ocr)
    monkeypatch.setattr(doc,'page_view',lambda *a:None)
    monkeypatch.setattr(doc,'_page_quality',lambda *a:'clear')
    answer=doc.read_snapshot(Image.new('RGB',(720,480)),'en_US')
    assert answer['quick'] and 'Open house' in answer['text'] and answer['issue']=='excerpt'
