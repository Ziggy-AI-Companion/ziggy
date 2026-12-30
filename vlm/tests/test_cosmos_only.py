import unittest
import tempfile
import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import patch, Mock
from PIL import Image
from pathlib import Path
from pydantic import ValidationError
from cosmos_safety import Observation, parse, messages
from safety import SafetyController, Assessment


class CosmosOnly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 100.0
        self.controller = SafetyController(Path(self.tmp.name)/'events.json', lambda:self.now)
        self.controller.enable(True)

    def observation(self, action='soft', **extra):
        return Observation(action=action, concern='Descent', observation='Person descends to floor.', **extra)

    def test_soft_and_direct_wording_do_not_invent_sleep_or_injury(self):
        self.assertIn('comfortable', self.observation().assessment().check_in)
        self.assertEqual('Are you okay?', self.observation('check_in',kind='fall').assessment().check_in)
        self.assertNotIn('fallen', self.observation('check_in',kind='environment').assessment().check_in)

    def test_soft_silence_is_not_automatically_severe_danger(self):
        c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
        c.delivered(i['id'],i['announcement_id']);self.now+=11
        i=c.snapshot()['incident'];self.assertEqual(i['attempt'],2)
        self.assertEqual('Are you okay?',i['announcement'])
        c.delivered(i['id'],i['announcement_id']);self.now+=11
        i=c.snapshot()['incident'];self.assertEqual(i['state'],'checking')
        self.assertIsNone(i['deadline']);self.assertIn('not confirmed',i['reason'])

    def test_fresh_direct_evidence_upgrades_soft_checkin(self):
        c=self.controller;c.assess(self.observation().assessment(),98,99)
        self.now+=3;i=c.assess(self.observation('check_in',kind='fall').assessment(),101,102)['incident']
        self.assertEqual(i['check_in_level'],'direct');self.assertEqual('Are you okay?',i['announcement'])

    def test_reassurance_suppresses_same_old_aftermath_not_new_event(self):
        c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
        c.respond(i['id'],'okay',source='spoken',transcript='Yes, I am okay.')
        same=c.assess(self.observation(new_event=False).assessment(),98,99,reviewed_incident=i['id'],relation='same')['incident']
        self.assertEqual(same['state'],'resolved')
        self.now+=2
        new=c.assess(self.observation('check_in').assessment(),101,102,reviewed_incident=i['id'],relation='distinct')['incident']
        self.assertNotEqual(new['id'],i['id']);self.assertEqual(new['state'],'checking')

    def test_invalid_output_is_not_reinterpreted_as_safe(self):
        for raw in ['Everything is fine', '{"action":"call_police"}', '{}']:
            with self.assertRaises(ValidationError):parse(raw)

    def test_bad_incident_link_cannot_drop_or_quiet_a_check_in(self):
        for relation in ('new', 'different', '', None):
            obs=parse(json.dumps(dict(action='monitor',observation='Person on the floor.',
                                      person_down=True,relation=relation,new_event=False)))
            self.assertEqual((obs.action,obs.relation,obs.new_event),('check_in','distinct',True))
        with self.assertRaises(ValidationError):
            parse('{"action":"ignore","observation":"Person on floor.","relation":"new"}')

    def test_descriptive_category_does_not_change_safety_action(self):
        for action in ['monitor','soft','check_in','alert','view_uncertain']:
            o=parse(json.dumps({'observation':'Person on patio.', 'kind':'exercise', 'action':action}))
            self.assertEqual(o.kind,'other');self.assertEqual(o.action,action)
        with self.assertRaises(ValidationError):
            parse('{"observation":"Person on patio.","kind":"exercise","action":"ignore"}')

    def test_memory_contains_object_change_without_safety_incident(self):
        o=Observation(action='monitor',concern='Ordinary activity',observation='Phone moves from table to chair.')
        self.assertIsNone(self.controller.assess(o.assessment(),98,99)['incident'])
        self.assertIn('Phone',o.observation)

    def test_only_acknowledged_incident_context_is_sent(self):
        self.assertIn('"acknowledged_incident": null',messages([1,2],{'state':'checking'})[1]['content'])
        self.assertIn('"captured_at": 2',messages([1,2])[1]['content'])

    def test_old_visual_prose_is_not_reintroduced_as_current_evidence(self):
        payload=messages([101,102],{'id':'a','state':'resolved','evidence':'OLD VISUAL PROSE',
                                  'hazard':'fall','resolved_at':100},
                                 {'at':100,'outcome':'okay','transcript':'OLD SPEECH'})[1]['content']
        self.assertNotIn('OLD VISUAL PROSE',payload);self.assertNotIn('OLD SPEECH',payload)
        self.assertIn('"resolved_at": 100',payload)

    def test_acknowledged_continuation_does_not_reopen_on_fresh_frames(self):
        c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
        c.respond(i['id'],'okay');self.now=104
        r=c.assess(self.observation(new_event=False).assessment(),102,103,reviewed_incident=i['id'],relation='same')
        self.assertEqual(r['incident']['state'],'resolved')
        self.assertEqual(c.last_disposition,'acknowledged_continuing_activity')

    def test_return_to_normal_or_lost_view_ends_acknowledgment_scope(self):
        for action in ['monitor','view_uncertain']:
            c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
            c.respond(i['id'],'okay');self.now+=2
            c.assess(Observation(action=action,observation='Current scene.').assessment(),self.now-1,self.now)
            self.assertIsNone(c.acknowledged_context(self.now,self.now+1))
            r=c.assess(self.observation(new_event=False).assessment(),self.now,self.now+1,
                       reviewed_incident=i['id'],relation='same')
            self.assertNotEqual(r['incident']['id'],i['id'])
            self.assertEqual(r['incident']['state'],'checking')

    def test_capture_gap_ends_acknowledgment_scope_but_processing_delay_does_not(self):
        c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
        c.respond(i['id'],'okay');self.now=200
        self.assertIsNotNone(c.acknowledged_context(99,101))
        self.assertIsNone(c.acknowledged_context(150,151))
        r=c.assess(self.observation(new_event=False).assessment(),150,151,
                   reviewed_incident=i['id'],relation='same')
        self.assertNotEqual(r['incident']['id'],i['id'])

    def test_overlap_frame_cannot_hide_an_interruption_inside_the_next_batch(self):
        c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
        c.respond(i['id'],'okay');self.now=150
        self.assertIsNone(c.acknowledged_context(99,150,[99,149,149.5,150]))
        r=c.assess(self.observation(new_event=False).assessment(),99,150,
                   reviewed_incident=i['id'],relation='same')
        self.assertNotEqual(r['incident']['id'],i['id'])

    def test_new_fall_bypasses_acknowledgment_even_if_relation_is_same(self):
        c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
        c.respond(i['id'],'okay');self.now=102
        r=c.assess(self.observation('check_in',new_event=True,kind='fall').assessment(),100.5,101,
                   reviewed_incident=i['id'],relation='same')
        self.assertEqual(r['incident']['state'],'checking');self.assertNotEqual(r['incident']['id'],i['id'])

    def test_uncertain_or_different_event_is_never_suppressed_as_continuation(self):
        for relation in ['unknown','distinct']:
            c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident']
            c.respond(i['id'],'okay')
            r=c.assess(self.observation('check_in',new_event=False).assessment(),98,99,
                       reviewed_incident=i['id'],relation=relation)
            self.assertEqual(r['incident']['state'],'checking');self.assertNotEqual(r['incident']['id'],i['id'])

    def test_severe_danger_is_not_suppressed_by_continuation_metadata(self):
        c=self.controller;i=c.assess(self.observation().assessment(),98,99)['incident'];c.respond(i['id'],'okay')
        r=c.assess(self.observation('alert',new_event=False).assessment(),98,99,reviewed_incident=i['id'],relation='same')
        self.assertEqual(r['incident']['state'],'alert');self.assertNotEqual(r['incident']['id'],i['id'])

    def test_only_explicit_false_can_label_a_continuing_event(self):
        for value in [None,'false','unknown',0,True]:
            self.assertTrue(self.observation(new_event=value).new_event)
        self.assertFalse(self.observation(new_event=False).new_event)

    def test_recent_processing_of_stale_frames_reports_delayed_video(self):
        self.controller.assess(Observation(action='monitor',observation='Room.').assessment(),80,90)
        self.assertEqual(self.controller.snapshot()['health'],'video review delayed')

    def test_conversation_uses_history_before_requesting_camera(self):
        import app
        history=Mock()
        history.search.return_value={'observations':[{'kind':'visual','timestamp':100,'text':'Phone on chair.'}]}
        request=app.AnalyzeRequest(interaction=True,prompt='Where is my phone?',camera_allowed=True)
        with patch.object(app,'visual_history',history),patch.object(app,'request_camera_context') as camera:
            result,image,notice=app.fulfill_model_context(request,app.RouteDecision(action='history',query='phone'))
            camera.assert_not_called();self.assertEqual(result.context_route,'history')
            self.assertEqual(result.observations[0].text,'Phone on chair.')

    def test_missing_object_history_can_request_fresh_view_but_past_events_cannot(self):
        import app
        history=Mock();history.search.return_value={'observations':[]}
        fresh=Image.new('RGB',(4,4))
        with patch.object(app,'visual_history',history),patch.object(app,'request_camera_context',return_value=(fresh,'')) as camera:
            result,image,notice=app.fulfill_model_context(app.AnalyzeRequest(interaction=True,prompt='Where is my phone?',camera_allowed=True),app.RouteDecision(action='history',query='phone'))
            self.assertIs(image,fresh);self.assertEqual(result.context_route,'compare')
            camera.reset_mock()
            app.fulfill_model_context(app.AnalyzeRequest(interaction=True,prompt='When was the phone on the table?',camera_allowed=True),app.RouteDecision(action='history',query='phone'))
            camera.assert_not_called()

    def test_real_worker_uses_only_vision_for_safety_and_preserves_memory(self):
        import app
        im=Image.new('RGB',(16,16));im.putpixel((3,3),(255,255,255))
        data=io.BytesIO();im.save(data,format='JPEG')
        frame='data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()
        frames=[SimpleNamespace(frame=frame,captured_at=t) for t in (98,99)]
        vision={'repo':'test-cosmos'};conversation={'repo':'test-qwen'}
        output=self.observation('check_in',kind='fall').model_dump_json()
        history=Mock();history.add.return_value=1
        with patch.object(app,'engine',{'roles':{'vision':vision,'conversation':conversation}}), \
             patch.object(app,'safety',self.controller),patch.object(app,'visual_history',history), \
             patch.object(app,'metrics'),patch.object(app,'update_gpu'), \
             patch.object(app,'state',{'phase':'running','job':'test'}), \
             patch.object(app,'stream_tokens',return_value=iter([SimpleNamespace(text=output,generation_tokens=40)])) as generate:
            app.cancel_event.clear();app.safety_worker(frames)
            self.assertEqual(app.state['phase'],'ready')
            generate.assert_called_once();self.assertIs(generate.call_args.args[0],vision)
            self.assertEqual(app.state['result']['safety_trace']['safety_owner'],'vision')
            self.assertEqual(self.controller.incident['state'],'checking')
            self.assertEqual(history.add.call_args.args[1],'Person descends to floor.')

    def test_reply_during_inference_cannot_hide_an_unassociated_new_concern(self):
        import app
        c=self.controller
        original=c.assess(Observation(action='check_in',observation='Person down.').assessment(),97,98)['incident']
        im=Image.new('RGB',(16,16));im.putpixel((3,3),(255,255,255))
        data=io.BytesIO();im.save(data,format='JPEG')
        frame='data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()
        frames=[SimpleNamespace(frame=frame,captured_at=t) for t in (98,99)]
        def generate(*args):
            c.respond(original['id'],'okay',source='spoken',transcript='I am okay.')
            yield SimpleNamespace(text=Observation(action='check_in',observation='Another person descends.',relation='unknown').model_dump_json(),generation_tokens=40)
        with patch.object(app,'engine',{'repo':'test-cosmos'}),patch.object(app,'safety',c), \
             patch.object(app,'visual_history',Mock()),patch.object(app,'metrics'),patch.object(app,'update_gpu'), \
             patch.object(app,'state',{'phase':'running','job':'test'}),patch.object(app,'stream_tokens',side_effect=generate):
            app.cancel_event.clear();app.safety_worker(frames)
            self.assertEqual(app.state['phase'],'ready')
            self.assertEqual(c.incident['state'],'checking');self.assertNotEqual(c.incident['id'],original['id'])


if __name__ == '__main__':unittest.main()
