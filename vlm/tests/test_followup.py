import json
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from unittest.mock import Mock
from zoneinfo import ZoneInfo
from care_profile import CareStore, Profile
from cosmos_safety import Observation, parse
from gemini_fallback import GeminiFallback, eligible


class Followup(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.now=datetime(2026,11,13,8,0,5,tzinfo=ZoneInfo('America/Los_Angeles')).timestamp()
        self.care=CareStore(self.root/'care.json',lambda:self.now)

    def profile(self, **changes):
        return Profile(name='Sam',wake='07:00',sleep='22:00',reminders=[{'label':'Morning medication','at':'08:00'}],**changes).model_dump()

    def test_save_read_delete_and_permissions(self):
        self.care.save(self.profile())
        self.assertEqual(self.care.path.stat().st_mode & 0o777,0o600)
        self.assertEqual(CareStore(self.care.path).profile.name,'Sam')
        self.care.delete();self.assertFalse(self.care.path.exists());self.assertEqual(self.care.profile.name,'')

    def test_reject_invalid_times_zone_and_extra_fields(self):
        for field,value in [('wake','25:00'),('sleep','8 PM'),('time_zone','imaginary'),('bad','yes')]:
            with self.assertRaises((ValueError,KeyError)):
                Profile.model_validate({field:value})

    def test_interview_does_not_save_until_exact_confirmation(self):
        identity=self.care.start('America/Los_Angeles')['session']
        for text,value in [('Call me Sam','Sam'),('Portland, Maine','Portland, Maine'),
                           ('Seven AM','07:00'),('Ten PM','22:00'),('None',[])]:
            result=self.care.advance(identity,text,{'value':value,'skip':False})
        self.assertEqual(result['step'],'confirm');self.assertFalse(self.care.path.exists())
        self.care.advance(identity,'Is that time right?');self.assertFalse(self.care.path.exists())
        self.care.advance(identity,'Yes, save it.');self.assertEqual(self.care.profile.name,'Sam')
        self.assertEqual(CareStore(self.care.path).profile.location,'Portland, Maine')

    def test_qwen_field_alias_is_limited_to_the_requested_field(self):
        identity=self.care.start('UTC')['session']
        self.care.advance(identity,'Sam',{'value':'Sam'})
        self.assertIsNone(self.care.decode(identity,'{"wake":"07:00"}'))
        self.care.advance(identity,'skip',{'skip':True})
        self.assertEqual(self.care.decode(identity,'{"wake":"07:00","skip":false}')['value'],'07:00')
        self.assertIsNone(self.care.decode(identity,'{"sleep":"22:00","skip":false}'))
        self.assertIsNone(self.care.decode(identity,'{"wake":"07:00","name":"someone else"}'))

    def test_ambiguous_time_and_cancel_preserve_profile(self):
        self.care.save(self.profile());identity=self.care.start('UTC')['session']
        self.care.advance(identity,'Pat',{'value':'Pat','skip':False})
        self.care.advance(identity,'skip',{'skip':True})
        self.care.advance(identity,'at eight',{'value':None,'skip':False})
        self.assertEqual(self.care.session(identity)['step'],'wake')
        self.care.advance(identity,'cancel');self.assertEqual(self.care.profile.name,'Sam')

    def test_reminder_survives_restart_without_duplicate(self):
        self.care.save(self.profile());rows=self.care.due();self.assertEqual(len(rows),1)
        self.assertEqual(self.care.due(),[])
        restarted=CareStore(self.care.path,lambda:self.now);self.assertEqual(restarted.due(),[])
        restarted.acknowledge(rows[0]['id'])
        self.assertEqual(restarted.deliveries[rows[0]['id']]['state'],'dismissed')
        self.assertNotIn('taken',restarted.deliveries[rows[0]['id']])

    def test_safety_defers_reminders_and_long_absence_does_not_catch_up(self):
        self.care.save(self.profile());self.assertEqual(self.care.due(paused=True),[])
        self.now+=10;self.assertEqual(len(self.care.due()),1)
        self.now+=86400+600;self.assertEqual(self.care.due(),[])

    def test_sleep_schedule_never_changes_safety(self):
        self.care.save(self.profile())
        for fact in ['person_down','loss_of_support']:
            o=Observation(action='monitor',observation='Person on floor.',**{fact:True})
            self.assertEqual(o.action,'check_in')
            self.assertEqual(o.kind,'fall')

    def test_only_explicit_visible_fact_promotes_and_never_downgrades(self):
        for value in ['false','true',0,1,None,False]:
            self.assertEqual(Observation(action='monitor',observation='Scene.',person_down=value).action,'monitor')
        self.assertEqual(Observation(action='alert',observation='Fire.',person_down=True).action,'alert')
        self.assertTrue(Observation(action='check_in',observation='New descent.',loss_of_support=True,new_event=False).new_event)

    def test_capitalized_boolean_syntax_does_not_strand_a_fall_or_change_evidence(self):
        o=parse('{"person_down":True,"loss_of_support":False,"new_event":False,"observation":"Label reads True and False.","action":"monitor"}')
        self.assertEqual(o.action,'check_in');self.assertFalse(o.new_event)
        self.assertEqual(o.observation,'Label reads True and False.')
        with self.assertRaises(ValueError):parse('{"person_down":True,"observation":"Scene","action":"ignore"}')
        self.assertIsNone(parse('{"person_down":"True","observation":"Scene","action":"monitor"}').person_down)

    def test_private_and_visual_questions_never_export(self):
        for question in ['What medication is my reminder for?', 'What is in this room?', 'email sam@example.com', 'Find 12345678', 'What is my name?']:
            self.assertFalse(eligible(question))
        self.assertFalse(eligible('What is gravity?','history'))
        self.assertTrue(eligible('What is the latest Mars mission?'))

    def test_cloud_off_by_default_and_single_minimal_request(self):
        calls=[]
        def fake(payload,key):
            calls.append(payload)
            return {'candidates':[{'content':{'parts':[{'text':'A public answer.'}]}}]}
        cloud=GeminiFallback(self.root,transport=fake);self.addCleanup(cloud.pool.shutdown)
        self.assertIsNone(cloud.submit('What is gravity?'))
        cloud._save(cloud.config_path,{'api_key':'test-only','enabled':True,'paid_usage_authorized':True})
        identity=cloud.submit('What is gravity?')
        cloud.pool.shutdown(wait=True)
        self.assertEqual(cloud.get(identity)['provider'],'Gemini')
        self.assertEqual(calls[0]['contents'],[{'role':'user','parts':[{'text':'What is gravity?'}]}])
        self.assertNotIn('Sam',json.dumps(calls));self.assertNotIn('test-only',json.dumps(cloud.status()))

    def test_cloud_error_does_not_expose_exception_and_cap_is_persistent(self):
        def fail(*args):raise RuntimeError('secret credential and private payload')
        cloud=GeminiFallback(self.root,transport=fail);self.addCleanup(cloud.pool.shutdown)
        cloud._save(cloud.config_path,{'api_key':'test-only','enabled':True,'paid_usage_authorized':True})
        identity=cloud.submit('What is gravity?');cloud.pool.shutdown(wait=True)
        self.assertNotIn('secret',json.dumps(cloud.get(identity)))
        cloud._save(cloud.usage_path,{'day':time.strftime('%Y-%m-%d',time.gmtime()),'requests':50})
        self.assertIsNone(cloud.submit('What is gravity?'))

    def test_profile_routes_require_confirmation_and_pause_for_safety(self):
        import app
        from fastapi.testclient import TestClient
        from safety import SafetyController, Assessment
        safety=SafetyController(self.root/'safety.json');safety.enable(True)
        with patch.object(app,'care',self.care),patch.object(app,'safety',safety),TestClient(app.app) as client:
            body={'profile':self.profile()}
            self.assertEqual(client.post('/api/care/save',json=body).status_code,400)
            self.assertEqual(client.post('/api/care/save',json={**body,'confirmed':True}).status_code,200)
            safety.assess(Assessment(verdict='possible',evidence='Person on floor.'),time.time()-1,time.time())
            self.assertEqual(client.post('/api/care/start',json={}).status_code,409)
            self.assertEqual(client.post('/api/care/save',json={**body,'confirmed':True}).status_code,409)
            self.assertEqual(client.post('/api/care/reminders',json={}).json()['reminders'],[])
            with patch.object(app,'voices',return_value=[{'name':'Samantha','locale':'en_US'}]),patch.object(app.subprocess,'Popen') as proc:
                self.assertEqual(client.post('/api/speak',json={'text':'Reminder'}).status_code,409)
                proc.assert_not_called()

    def test_interview_cannot_save_after_cancel_or_new_safety_event(self):
        import app
        from types import SimpleNamespace
        from safety import SafetyController, Assessment
        safety=SafetyController(self.root/'safety.json');safety.enable(True)
        identity=self.care.start('UTC')['session']
        def generation(*args):
            safety.assess(Assessment(verdict='possible',evidence='Person down.'),time.time()-1,time.time())
            yield SimpleNamespace(text='{"value":"Pat","skip":false}')
        with patch.object(app,'care',self.care),patch.object(app,'safety',safety),patch.object(app,'stream_tokens',side_effect=generation),patch.object(app,'state',{}):
            app.cancel_event.clear();app.care_worker(app.AnalyzeRequest(interaction=True,care_session=identity,prompt='Pat'))
            self.assertEqual(self.care.session(identity)['step'],'name');self.assertFalse(self.care.path.exists())
            self.assertIn('paused',app.state['result']['text'])

    def test_cloud_handoff_releases_worker_and_never_attaches_history(self):
        import app
        from types import SimpleNamespace
        cloud=Mock();cloud.status.return_value={'enabled':True};cloud.submit.return_value='cloud-job'
        outputs=iter(['[[NEEDS_CLOUD]]','1'])
        def generate(*args,**kwargs):yield SimpleNamespace(text=next(outputs))
        engine={'model':object(),'processor':object(),'repo':'test-qwen'}
        with patch.object(app,'cloud',cloud),patch.object(app,'engine',engine),patch.object(app,'care',self.care),patch.object(app,'state',{'job':'test','model':'test-qwen'}),patch.object(app,'stream_tokens',side_effect=generate),patch.object(app,'ChoiceConstraint'),patch.object(app,'update_gpu'):
            app.cancel_event.clear()
            body=app.AnalyzeRequest(interaction=True,prompt='What is the latest Mars mission?',history=[{'role':'user','content':'Private history'},{'role':'assistant','content':'Private reply'}])
            app.analyze_worker(body,None)
            cloud.submit.assert_called_once_with('What is the latest Mars mission?')
            self.assertEqual(app.state['phase'],'ready')
            self.assertEqual(app.state['result']['cloud_job'],'cloud-job')

    def test_weather_uses_saved_city_with_visual_context_and_only_sends_public_query(self):
        import app
        self.care.save(self.profile(location='Denver, CO'))
        cloud = Mock()
        cloud.status.return_value = {'enabled':True}
        cloud.submit.return_value = 'lookup'
        with (patch.object(app,'care',self.care),patch.object(app,'cloud',cloud),
              patch.object(app,'state',{}),patch.object(app,'stream_tokens') as inference):
            for route, question, city in [('current',"What's the weather?",'Denver, CO'),
                                         ('history','Tell me the weather outside today, please.','Denver, CO'),
                                         ('current','What is the forecast in Boston tomorrow?','Boston')]:
                body = app.AnalyzeRequest(prompt=question,interaction=True,context_route=route,
                    observations=[{'timestamp':0,'kind':'visual','text':'private room description'}],
                    history=[{'role':'user','content':'private household detail'},{'role':'assistant','content':'private reply'}])
                app.analyze_worker(body, object())
                query, = cloud.submit.call_args.args
                self.assertTrue(query.startswith('Weather forecast in '+city+' for '))
                self.assertNotIn('private', query)
                self.assertEqual(app.state['result']['cloud_job'], 'lookup')
            inference.assert_not_called()

    def test_public_lookup_requires_city_and_rejects_questions_about_the_room(self):
        from gemini_fallback import local_public_lookup
        self.assertEqual(local_public_lookup("What's the weather outside?", '', '2026-12-21'), '')
        self.assertIsNone(local_public_lookup("What's the temperature in my bedroom?", 'Denver', '2026-12-21'))


if __name__=='__main__':unittest.main()
