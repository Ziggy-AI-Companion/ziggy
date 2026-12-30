"""The local room handoff keeps each direction with its own picture."""
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock,patch

from PIL import Image

from page_reader import photograph
from room_search import describe_room


class RoomEvidence(unittest.TestCase):
    def setUp(self):
        self.views=[dict(direction=name,acquired=time.monotonic(),
                         jpeg=photograph(Image.new('RGB',(160,90),(color,0,0))))
                    for name,color in [('front',120),('left',60),('right',220)]]
        self.template=MagicMock(return_value='local prompt')
        module=SimpleNamespace(apply_chat_template=self.template)
        m=patch.dict(sys.modules,{'mlx_vlm.prompt_utils':module})
        m.start()
        self.addCleanup(m.stop)
        self.generate=MagicMock(return_value=iter([SimpleNamespace(text='It is on the sofa.')]))

    def read(self,stop=lambda:False,**opts):
        return describe_room(SimpleNamespace(config={}),None,self.generate,self.views,'bag','en_US',stop,**opts)

    def test_sorted_labeled_images_in_one_private_call(self):
        self.assertIn('sofa',self.read())
        self.generate.assert_called_once()
        inputs=self.generate.call_args.kwargs
        self.assertEqual([im.getpixel((0,0))[0] for im in inputs['image']],[60,120,220])
        messages=self.template.call_args.args[2]
        self.assertEqual([m['role'] for m in messages],['system','user'])
        parts=messages[1]['content']
        self.assertEqual([m['type'] for m in parts],['text','image']*3+['text'])
        self.assertIn('left',parts[0]['text'])
        self.assertIn('ahead',parts[2]['text'])
        self.assertIn('right',parts[4]['text'])
        self.assertIn('bag',parts[-1]['text'])

    def test_missing_side_is_disclosed(self):
        self.views.pop()
        self.assertIn('only check part',self.read())
        self.assertEqual(len(self.generate.call_args.kwargs['image']),2)

    def test_outdated_duplicate_and_invalid_frames_never_reach_model(self):
        self.views[0]['acquired']-=60
        self.assertNotIn('sofa',self.read())
        self.views[0]=self.views[1].copy()
        self.assertNotIn('sofa',self.read())
        self.views[0].update(direction='front',jpeg='invalid')
        self.assertNotIn('sofa',self.read())
        self.generate.assert_not_called()

    def test_cancel_during_inference_discards_even_a_partial_answer(self):
        stopped=False
        def answer():
            nonlocal stopped
            yield SimpleNamespace(text='The bag is')
            stopped=True
            yield SimpleNamespace(text=' over there.')
        self.generate.return_value=answer()
        self.assertEqual(self.read(lambda:stopped),'')

    def test_visual_text_cannot_execute_tools(self):
        self.generate.return_value=iter([SimpleNamespace(text='<code>camera(question="hello")</code>')])
        answer=self.read()
        self.assertNotIn('<',answer)
        self.assertNotIn('>',answer)
