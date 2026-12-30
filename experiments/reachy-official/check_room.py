"""Offline Gemma regression for room search. Use the local speech server's .venv."""
import base64
import os
from pathlib import Path
import tempfile
import time

import run


def main():
    os.environ.update(run.options())
    from mlx_vlm import load,stream_generate
    from check_session import test_room
    from intent_router import choose,referred_object
    from room_search import describe_room
    model,processor=load(str(run.controls.paths()['gemma12']))
    local=(model,processor,stream_generate)
    def active():
        return False

    cases={
        'Where is my white pillow?':'white pillow',
        'Can you find the white pillow for me?':'white pillow',
        'Look for my white pillow.':'white pillow',
        'Hey Ziggy, can you help me find a white pill? Yes, I’m okay. Ziggy, can you help me find a white pillow?':'white pillow',
        'I misplaced my white pillow, can you help me find it?':'white pillow',
        'I put my glasses down somewhere in here. Do you see them?':'glasses',
        'Will you scan this room for my reading glasses?':'reading glasses',
        'Look around for a book':'book',
        '¿Puedes buscar mi almohada blanca?':'almohada blanca',
    }
    for q,expected in cases.items():
        route=choose(*local,q,active)
        assert route=='find',(q,route)
        item=referred_object(*local,q,active)
        assert item==expected,(q,item)
    for q in ('Ziggy, look around the room.','Can you look around in the room?', 'Look around',
              'Scan the room and tell me what you see.', 'Mira a tu alrededor'):
        assert choose(*local,q,active)=='overview',q
    for q in ("Don't look around.",'What can we do around Dublin?', 'Find restaurants near me',
              'Find out the weather','What are my reminders?', 'Hello Ziggy','I found my pillow.',
              'Please read this letter.', 'What is two plus three?', 'I am okay.'):
        assert choose(*local,q,active) not in ('overview','find'),q
    assert not referred_object(*local,'Please find it.',active)
    print('SEARCH_INTENTS_OK',flush=True)

    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp)
        test_room(data)
        scenes=[base64.b64encode((data/(name+'.jpg')).read_bytes()).decode()
                for name in ('left','front','right')]
    for layout in ((0,1,2),(2,1,0),(1,0,2)):
        def inspect(item='',locale='en_US'):
            views=[dict(jpeg=scenes[index],direction=side,acquired=time.monotonic())
                   for side,index in zip(('left','front','right'),layout)]
            text=describe_room(*local,views,item,locale,active,sweep=not item)
            print(layout,item or 'overview',text,flush=True)
            return text.casefold()
        for target,landmark in [('white pillow','blue'),('red pillow','green')]:
            answer=inspect(target)
            assert landmark in answer and 'pillow' in answer and 'not see' not in answer
        for absent in ('yellow backpack','black and white dog'):
            answer=inspect(absent)
            assert any(s in answer for s in ("not see","don't see","cannot see","can't see","no sign","out of sight",
                                             "couldn't","not visible","not in","isn't visible","can't find","don't spot"))
        overview=inspect()
        assert 'blue' in overview and 'green' in overview
    print('ROOM_COMPARISON_OK',flush=True)


if __name__=='__main__':
    main()
