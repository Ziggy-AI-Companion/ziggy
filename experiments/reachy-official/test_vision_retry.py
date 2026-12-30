"""Reproduce the input echo observed during a check-in without using a camera."""
import base64
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image
from services import VLM


class VisionRetry(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ,NATIVE_ZIGGY='1',ZIGGY_DATA_DIR=tmp.name))
        sys.path.insert(0,str(VLM))
        self.addCleanup(sys.path.remove,str(VLM))
        import app
        self.app=app
        self.now=100.
        self.safety=app.SafetyController(Path(tmp.name)/'test.json',lambda:self.now)
        self.safety.enable(True)
        self.enterContext(patch.multiple(app,engine={'repo':'test'},safety=self.safety,
            state={'phase':'running','job':'test'},visual_history=Mock(),metrics=Mock(),update_gpu=Mock()))
        im=Image.new('RGB',(320,180),'gray')
        im.paste('red',(16,112,124,142))
        b=io.BytesIO()
        im.save(b,format='JPEG')
        self.frame='data:image/jpeg;base64,'+base64.b64encode(b.getvalue()).decode()
        self.rest=dict(person_down=True,loss_of_support=False,observation='One person remains lying on the floor.',
                       kind='fall',action='check_in',relation='same',new_event=False)
        app.cancel_event.clear()
        self.addCleanup(app.cancel_event.clear)

    def review(self, *outputs):
        frames=[SimpleNamespace(frame=self.frame,captured_at=self.now-t) for t in (1.5,1.,.5,0.)]
        def generate(selected,messages,images,*args):
            output=outputs[generate.calls]
            generate.calls+=1
            if output in ('echo','partial'):
                text=next(line for line in messages[-1]['content'].splitlines() if line.startswith('{"frames"'))
                if output=='partial':
                    text=text.split('},')[0]
                    generate.echo=text
                    yield SimpleNamespace(text=text,generation_tokens=20)
                    self.fail('The first decoding pass should stop at copied timestamps')
                generate.echo=text
            elif output=='repeat':
                text=generate.echo
            else:
                text=json.dumps(output)
            yield SimpleNamespace(text=text,generation_tokens=50)
        generate.calls=0
        with patch.object(self.app,'stream_tokens',side_effect=generate) as stream:
            self.app.safety_worker(frames)
        self.assertEqual(stream.call_count,len(outputs))
        if len(outputs)==2:
            first,second=stream.call_args_list
            self.assertIs(first.args[2],second.args[2])
            self.assertNotEqual(first.args[1],second.args[1])
            self.assertTrue(self.app.state['result']['safety_trace']['input_echo_retry'])
        self.now+=2

    def test_answered_rest_stays_resolved_but_another_fall_still_opens(self):
        fall=dict(self.rest,loss_of_support=True,relation='distinct',new_event=True,
                  observation='One person falls and ends lying on the floor.')
        self.review(fall)
        incident=self.safety.incident['id']
        self.safety.respond(incident,'okay',source='spoken',transcript="I'm okay.")
        self.review('echo',self.rest)
        self.assertEqual(self.app.state['phase'],'ready')
        self.assertEqual(self.safety.incident['id'],incident)
        self.assertEqual(self.safety.incident['state'],'resolved')
        self.review('echo',fall)
        self.assertEqual(self.safety.incident['state'],'checking')
        self.assertNotEqual(self.safety.incident['id'],incident)

    def test_partial_timestamp_echo_has_one_retry_on_the_same_images(self):
        fall=dict(self.rest,loss_of_support=True,new_event=True,relation='distinct')
        self.review('partial',fall)
        self.assertEqual(self.safety.incident['state'],'checking')
        self.assertEqual(self.app.state['phase'],'ready')

    def test_partial_then_invalid_still_reports_degraded_monitoring(self):
        self.review('partial',{'observation':'no validated verdict'})
        self.assertEqual(self.safety.health,'assessment failed')
        self.app.visual_history.add.assert_not_called()

    def test_repeat_failure_remains_explicit(self):
        self.review('echo','repeat')
        self.assertEqual(self.app.state['phase'],'error')
        self.assertEqual(self.safety.health,'assessment failed')
        self.app.visual_history.add.assert_not_called()

    def test_only_input_metadata_qualifies(self):
        self.review(dict(self.rest,frames=[]))
        self.assertEqual(self.app.state['phase'],'error')

    def test_other_releases_keep_single_pass(self):
        os.environ.pop('NATIVE_ZIGGY')
        self.review('echo')
        self.assertEqual(self.app.state['phase'],'error')
