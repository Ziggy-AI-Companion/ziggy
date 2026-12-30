"""Evaluate a running local Ziggy with isolated test data. No hardware motion or cloud calls."""
import argparse
import base64
import io
import json
import random
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

URL = 'http://127.0.0.1:8767/api/'
CLASSES = {24:'backpack',25:'umbrella',26:'handbag',28:'suitcase',39:'bottle',41:'cup',56:'chair',
           57:'couch',58:'potted plant',59:'bed',60:'dining table',62:'television',63:'laptop',65:'remote control',
           67:'cell phone',74:'clock',75:'vase',77:'teddy bear'}


def api(path, body=None):
    req=Request(URL+path,data=json.dumps(body).encode() if body is not None else None,
                headers={'Content-Type':'application/json'})
    with urlopen(req,timeout=65) as response:return json.load(response)


def require_test_session():
    if not api('reachy/config').get('isolated_data'):
        raise RuntimeError('Start Ziggy with a separate ZIGGY_DATA_DIR before running evaluations.')


def inspect(task,subject,image):
    buf=io.BytesIO()
    image.convert('RGB').save(buf,'JPEG',quality=90)
    return api('companion/inspect', {'task':task,'subject':subject,'identity':str(uuid.uuid4()),
        'captured_at':time.time(),'frame':'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()})


def coco_cases(folder):
    images=folder/'images/train2017'
    labels={}
    for path in sorted((folder/'labels/train2017').glob('*.txt')):
        if not (images/(path.stem+'.jpg')).is_file():continue
        labels[path.stem]=[tuple(map(float,line.split())) for line in path.read_text().splitlines()]
    rng=random.Random(2718);used=set();rows=[]
    for cid,subject in CLASSES.items():
        for present in (True,False):
            eligible=[key for key,boxes in labels.items() if key not in used and boxes and
                (any(int(b[0])==cid and b[3]*b[4]>=.045 for b in boxes) if present
                 else all(int(b[0])!=cid for b in boxes))]
            if eligible:
                key=rng.choice(eligible);used.add(key)
                rows.append((images/(key+'.jpg'),subject,present))
    return rows


def card(text,clipped=False):
    paper=Image.new('RGB',(1000,720),'#494e56');d=ImageDraw.Draw(paper)
    d.rectangle([115,45,875,675],fill='ivory')
    font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',42)
    for i,line in enumerate(text):
        d.text((155,125+i*82),line,font=font,fill='black')
    return paper.crop((0,0,430,720)) if clipped else paper


def room(color,book):
    im=Image.new('RGB',(800,600),'#e3dfd8');p=ImageDraw.Draw(im)
    p.rectangle((0,390,800,426),fill='#84583a')
    for x in (55,700):p.rectangle((x,425,x+28,590),fill='#65472f')
    p.arc((338,315,418,371),-100,100,fill=color,width=13)
    p.rounded_rectangle((245,285,370,389),radius=15,fill=color)
    p.ellipse((245,275,370,303),fill='#302e2c',outline=color,width=7)
    if book:
        p.polygon([(455,359),(614,346),(650,375),(487,389)],fill='#2554a1')
        p.polygon([(487,389),(650,375),(650,382),(487,396)],fill='#d8cfb0')
    return im


def recognized(phrase, voice, incident=None, language='en'):
    with tempfile.TemporaryDirectory() as f:
        file=Path(f)/'voice.wav'
        subprocess.run(['/usr/bin/say','-v',voice,'-r','160','-o',str(file),'--data-format=LEI16@16000',phrase],check=True,capture_output=True)
        job=api('transcribe',{'audio':base64.b64encode(file.read_bytes()).decode(),'language':language,
                              'incident_id':incident,'ended_at':time.time()})['job']
    for _ in range(160):
        s=api('status')
        if s['job']==job and s['phase']=='ready':return s['result']
        if s['phase']=='error':raise RuntimeError(s['error'])
        time.sleep(.1)
    raise RuntimeError('ASR timed out')


def main(args):
    require_test_session()
    out={'source':'COCO128 / COCO train2017; box area >= 4.5% for positives; absence means no matching annotation.',
         'objects':[], 'documents':[], 'places':[], 'voice':[]}
    def save():args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2))
    default=api('companion/preferences')
    try:
        for path,subject,present in coco_cases(args.coco):
            st=time.monotonic()
            try:
                with Image.open(path) as im:r=inspect('find',subject,im)
                row={'clip':path.stem,'subject':subject,'present':present,'result':r['status'],'text':r['text'],
                     'correct':(r['status']=='visible')==present,'seconds':round(time.monotonic()-st,2)}
            except Exception as e:row={'clip':path.stem,'subject':subject,'present':present,'error':str(e),'correct':False}
            out['objects'].append(row);print('object',len(out['objects']),subject,present,row.get('result',row.get('error')),flush=True);save()
        for name,im,key in [
                ('notice',card(['LIBRARY NOTICE','Return by July 14','Desk number 47']),'July 14'),
                ('appointment',card(['Community Center','Dance class at 3 PM','Room 218']),'218'),
                ('clipped',card(['COMMUNITY NOTICE','Return by October 18','Reference 8074'],True),None),
                ('no paper',room('#ad2729',False),'not_seen'),
                ('garden club',card(['GARDEN CLUB','Meet on March 23','Table 16']),'March 23'),
                ('repair notice',card(['REPAIR NOTICE','Meeting room 652','Wednesday at noon']),'652')]:
            r=inspect('document','',im)
            ok=(key.lower() in r['text'].lower() if key and key!='not_seen' else r['status']==('not_seen' if key else 'partial'))
            out['documents'].append({'case':name,'status':r['status'],'text':r['text'],'correct':ok});save()
        for name,task,im,expected in [('baseline','remember',room('#b62424',False),'described'),
                 ('unchanged','changes',room('#b62424',False),'same_in_view'),
                 ('blue mug and book','changes',room('#1e537c',True),'changed')]:
            r=inspect(task,'fixture table',im)
            out['places'].append({'case':name,'status':r['status'],'text':r['text'],'correct':r['status']==expected});save()
        for name in ('Ziggy','Nova'):
            api('companion/preferences',{**default,'name':name})
            for phrase,expected in [
                (f'Hi {name}, what time is it?','question'),(f'Hey {name}, find my glasses.','question'),
                (f'Hello {name}.','greeting'),(f'Hi {name}, can you read this letter?','question'),
                ('What time is it?','question'),('I think we should go outside.','question'),
                (f'She said hi {name} yesterday.','ignored'),(f'{name} needs a battery.','ignored'),
                ('Thanks for watching.','ignored'),
                ('I need help picking a movie.','question')]:
                for v in ('Samantha','Daniel'):
                    result=recognized(phrase,v)
                    out['voice'].append({'name':name,'phrase':phrase,'voice':v,'expected':expected,'result':result.get('kind'),'correct':result.get('kind')==expected});save()
        api('companion/preferences',{**default,'name':'Ziggy'})
        for phrase,lang in [('Hola Ziggy, busca mis gafas.','es'),('Necesito un café.','es'),('नमस्ते ज़िगी, मेरी चाबी खोजो।','hi'),('आज मौसम कैसा है?','hi')]:
            result=recognized(phrase,'Mónica' if lang=='es' else 'Lekha',language=lang)
            expected='question'
            out['voice'].append({'name':'Ziggy','phrase':phrase,'language':lang,'expected':expected,'result':result.get('kind'),'correct':result.get('kind')==expected});save()
        # Additional voice, name and wording kept apart from the initial Ziggy/Nova screen.
        api('companion/preferences',{**default,'name':'Milo'})
        for phrase,expected in [('Hello Milo, what day is it?','question'),('Hey Milo, read the page.','question'),
                ('Hi Milo, look for the blue bottle.','question'),('How was practice today?','question'),
                ('She calls her dog Milo.','ignored'),('Check the table.','question'),
                ('Milo loves his red hat.','ignored'),('Read the time.','question')]:
            for voice in ('Alex','Samantha'):
                r=recognized(phrase,voice)
                out['voice'].append({'name':'Milo','phrase':phrase,'voice':voice,'expected':expected,
                                     'result':r.get('kind'),'correct':r.get('kind')==expected});save()
    finally:
        api('companion/preferences',default);save()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--coco',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--isolated-test-data',action='store_true',required=True,help='Confirm server was launched with a separate ZIGGY_DATA_DIR.')
    main(parser.parse_args())
