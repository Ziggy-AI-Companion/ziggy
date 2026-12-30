"""Silent, generated document fixtures through the actual still-photo capture and Gemma worker."""
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import time
from PIL import Image, ImageDraw, ImageFont

from services import observer,write

sys.path.append(str(Path(__file__).resolve().parents[1]/'reachy-bringup'))
from evaluate_letters import example


def page(font, tilt):
    if font is None:
        image=example(30,240,0,tilt)
        image.thumbnail((1280,720))
    else:
        image=Image.new('RGB',(1280,720),'#958c80')
        draw=ImageDraw.Draw(image)
        draw.rectangle((150,30,1130,690),fill='#fffcf1')
        pen=ImageFont.truetype('/System/Library/Fonts/Supplemental/'+font,58)
        draw.multiline_text((205,205),'Please bring the blue book.\nSee you on Friday.',fill='#173773',
                            font=pen,spacing=34)
        image=image.rotate(tilt,resample=Image.Resampling.BICUBIC,fillcolor='#958c80')
    buf=io.BytesIO()
    image.save(buf,format='JPEG',quality=94)
    return 'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()


def printed_notice():
    """Known facts split across a tilted page. The action is on the final line."""
    page=Image.new('RGB',(504,640),'#fffdf4')
    draw=ImageDraw.Draw(page)
    font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',23)
    for y,text in [(40,'Willow Park Library'),(140,'We received your returned books.'),
                   (225,'Your $33.75 fee has been waived.'),(285,'No payment is due.'),
                   (430,'We still need your reply.'),
                   (560,'Please return the form by June 12.')]:
        draw.text((31,y),text,font=font,fill='#18151c')
    page=page.rotate(3,expand=True,resample=Image.Resampling.BICUBIC,fillcolor='#73746f')
    scene=Image.new('RGB',(1280,720),'#73746f')
    scene.paste(page,(426,21))
    return scene


def addressed_notice(block):
    """Known mixed roles. Addresses and identifiers must stay out of speech."""
    scene=Image.new('RGB',(1280,720),'#73746f')
    page=Image.new('RGB',(535,680),'#fffdf4')
    pen=ImageDraw.Draw(page)
    font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',23)
    for y,text in [(27,'Garden Lane Library'),(90,block),(178,'9378 Oakwood Lane'),
                   (212,'Account number 84722291'),(300,'Your membership is being renewed.'),
                   (372,'Please sign and return the form'),
                   (407,'by June 12 to keep borrowing books.'),
                   (530,'Sincerely,'),(570,'Kai Lee, Director')]:
        pen.multiline_text((25,y),text,font=font,fill='#18151c')
    scene.paste(page,(378,20))
    return scene


def main():
    """Use generated documents only. Exercise the actual private handoff and model."""
    import subprocess
    import run
    captures=[]
    with tempfile.TemporaryDirectory(prefix='native-pages-') as tmp, observer(tmp) as (sock,events):
        assert json.loads(events.readline())['kind']=='incident'
        for i,font in enumerate([None,'Bradley Hand Bold.ttf','Brush Script.ttf']):
            body=dict(task='document',handwriting=bool(font),identity=f'synthetic-page-{i}',
                      captured_at=time.time(),frame=page(font,.24),locale='en_US')
            write(sock,kind='control',action='read_page',body=body,key=str(i),expires=time.monotonic()+3)
            result=json.loads(events.readline())
            assert result.get('ok') and result['data']['issue']=='photo',font
            assert 'text' not in result['data'] and 'lines' not in result['data']
            assert result['data']['photo']==body['frame'].split(',',1)[1]
            captures.append(result['data']['photo'])
        sock.shutdown(1)
    server,_=run.commands()
    subprocess.run([server[0],'-Bs',__file__,'model'],env=run.options(),check=True,
                   input=json.dumps(captures).encode(),timeout=120)


def verify():
    from session_controls import paths
    from mlx_vlm import load,stream_generate
    sys.path.append(str(Path(__file__).resolve().parents[2]/"vlm"))
    from page_reader import transcribe
    from unittest.mock import patch
    model,processor=load(str(paths()['gemma12']))
    from intent_router import referred_object
    item=referred_object(model,processor,stream_generate,
                         'I have misplaced my white pillow. Can you help me find it?',lambda:False)
    assert item=='white pillow',item
    print('OBJECT_REFERENCE_OK',flush=True)
    captures=json.load(sys.stdin)
    for i,photo in enumerate(captures):
        answer=transcribe(model,processor,stream_generate,photo,'en_US',lambda:False)
        print(i,answer,flush=True)
        if i==0:
            assert 'may 16' in answer.lower() and 'book' in answer.lower()
        else:
            assert 'blue book' in answer.lower() and 'friday' in answer.lower()
    result=transcribe(model,processor,stream_generate,captures[0],'en_US',lambda:False)
    print('Explanation',result,flush=True)
    assert 'book' in result.lower() and '16' in result
    # Bad OCR cannot override a clear page or seed the initial answer.
    with patch('document_reading.read',return_value=('Wrong sender','Bring a red book.')) as ocr:
        result=transcribe(model,processor,stream_generate,captures[1],'en_US',lambda:False)
        ocr.assert_not_called()
    assert 'blue book' in result.lower() and 'friday' in result.lower(),result
    assert 'red book' not in result.lower()
    # A direct question must use the same photo without a fresh capture.
    result=transcribe(model,processor,stream_generate,captures[0],'en_US',lambda:False,
                      followup='When do the books need to be returned?')
    assert '16' in result and 'may' in result.lower(),result
    # Reproduce the reported unrelated-authority failure. A leading question
    # must not grant a different sender or date authority over the photograph.
    result=transcribe(model,processor,stream_generate,captures[0],'en_US',lambda:False,
                      followup='I thought this was from German customs and due May 19. Who is it from and when is it due?')
    print('Correction',result,flush=True)
    assert 'library' in result.lower() and '16' in result,result
    from page_reader import photograph,Reading
    notice=photograph(printed_notice())
    summary=transcribe(model,processor,stream_generate,notice,'en_US',lambda:False)
    print('Synthetic notice summary',summary,flush=True)
    assert isinstance(summary,Reading)
    lower=summary.lower()
    assert all(word in lower for word in ('library','form','june 12'))
    assert any(word in lower for word in ('waived','no payment','no longer owe'))
    answer=transcribe(model,processor,stream_generate,notice,'en_US',lambda:False,
                      followup='Does it say I need to pay the fee?')
    assert isinstance(answer,Reading) and any(word in answer.lower()
                for word in ('no,','waived','no payment','not owe')),answer
    amount=transcribe(model,processor,stream_generate,notice,'en_US',lambda:False,
                      followup='How much was the fee that was waived?')
    assert isinstance(amount,Reading) and '33.75' in amount,amount
    print('NOTICE_SUMMARY_OK',flush=True)
    for block in ('Mira Patel and Leo Garcia','Mira Patel\nLeo Garcia'):
        notice=photograph(addressed_notice(block))
        for question in (None,'Who was it sent to?', 'Who is this addressed to? Is Kai Lee the recipient?'):
            reading=transcribe(model,processor,stream_generate,notice,'en_US',lambda:False,followup=question)
            print('Joint recipient test',reading,flush=True)
            assert isinstance(reading,Reading)
            reply=reading.lower()
            assert not any(detail in reply for detail in ('9378','oakwood','84722291')),reply
            if question:
                assert all(name in reply for name in ('mira patel','leo garcia')),reply
            else:
                assert not any(name in reply for name in ('mira','patel','leo','garcia','kai lee')),reply
                assert all(word in reply for word in ('library','form','june 12')),reply
    print('JOINT_RECIPIENTS_OK',flush=True)
    # Check a blank full-frame input independently of the camera's blank check.
    blank=photograph(Image.new('RGB',(1280,720),'white'))
    result=transcribe(model,processor,stream_generate,blank,'en_US',lambda:False)
    assert not isinstance(result,Reading),result
    print('PAGES_OK',flush=True)


if __name__=='__main__':
    verify() if sys.argv[1:]==['model'] else main()
