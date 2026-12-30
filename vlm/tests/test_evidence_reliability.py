"""Regression checks runnable with unittest, without GPU or pytest."""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from visual_history import VisualHistory
from agent_protocol import unsupported_stability_claim
from safety import SafetyController, Assessment, SafetyDecision
import app as lab

class ReliabilityTests(unittest.TestCase):
    def test_null_unused_speech_keeps_model_action(self):
        for action in ['monitor','view_uncertain']:
            decision=SafetyDecision(action=action,concern='ordinary',evidence='Observed evidence',check_in=None)
            self.assertEqual(decision.action,action)
        for action in ['check_in','alert']:
            with self.assertRaises(ValueError):
                SafetyDecision(action=action,concern='concern',evidence='Observed evidence',check_in=None)

    def test_missing_color_is_not_missing_object(self):
        with tempfile.TemporaryDirectory() as d:
            h=VisualHistory(Path(d)/'h.db');now=time.time()
            h.add(now-3,'Man in red hoodie beside the Google pillow on the chair.','test')
            h.add(now-2,'A gray cushion is on the floor.','test')
            h.add(now-1,'The yellow pillow is on the vase.','test')
            rows=h.search('Did anyone move the yellow pillow?',now=now,diverse=True)['observations']
            self.assertEqual(len(rows),2)
            self.assertIn('chair',rows[0]['text']);self.assertIn('vase',rows[1]['text'])

    def test_stability_not_inferred_from_missing_evidence(self):
        self.assertTrue(unsupported_stability_claim('No, I did not see anyone move the pillow; it remained stationary on the couch throughout the observed frames.'))
        self.assertFalse(unsupported_stability_claim("I didn't record that action. It is on the vase in the current image."))

    def test_repeat_incident_diagnostics_and_rearming(self):
        with tempfile.TemporaryDirectory() as d:
            clock=[100.];c=SafetyController(Path(d)/'s.json',lambda:clock[0]);c.enable(True)
            a=Assessment(verdict='possible',evidence='Visible descent')
            c.assess(a,90,99);self.assertEqual(c.last_disposition,'incident_created')
            c.assess(a,91,100);self.assertEqual(c.last_disposition,'existing_active_incident')
            c.respond(c.incident['id'],'okay');c.assess(a,95,100)
            self.assertEqual(c.last_disposition,'acknowledged_overlapping_footage')
            clock[0]=125;c.assess(a,122,124)
            self.assertEqual(c.last_disposition,'incident_created')

    def test_blank_gap_preserves_incident_and_fresh_view_excludes_old_okay(self):
        from PIL import Image
        core=SimpleNamespace(reset_peak_memory=lambda:None,get_peak_memory=lambda:0)
        mlx=ModuleType('mlx');mlx.core=core; now=time.time()
        with tempfile.TemporaryDirectory() as d:
            h=VisualHistory(Path(d)/'h.db'); ctrl=SafetyController(Path(d)/'events.json'); ctrl.enable(True)
            ctrl.assess(Assessment(verdict='possible',evidence='first descent'),now-35,now-30)
            ident=ctrl.incident['id'];h.add(now-30,'Old person was on floor','test')
            gray=Image.new('RGB',(8,8),'gray');detail=gray.copy();detail.putpixel((2,2),(1,2,3))
            calls=[]
            def gen(model,msgs,images,tokens,constraint=None):
                calls.append((msgs,images))
                yield SimpleNamespace(text='Visible change' if images else '{"action":"monitor","concern":"ordinary","evidence":"stable"}',generation_tokens=4)
            def f(label,t):return lab.TimedFrame(frame=label,captured_at=t)
            with patch.dict(sys.modules,{'mlx':mlx,'mlx.core':core}),patch.object(lab,'engine',{'repo':'test'}),patch.object(lab,'safety',ctrl),patch.object(lab,'visual_history',h),patch.object(lab,'stream_tokens',gen),patch.object(lab,'decode_frame',lambda label:gray if label=='blank' else detail),patch.object(lab,'metrics'),patch.object(lab,'update_gpu'):
                lab.begin('running');lab.safety_worker([f('blank',now-25)])
                self.assertEqual(calls,[]);self.assertEqual(h.stats()['count'],1)
                self.assertEqual(ctrl.incident['state'],'checking')
                ctrl.respond(ident,'okay',source='spoken',transcript='Yes, I am okay')
                h.add(now-5,'Newer visible stance','test')
                lab.begin('running');lab.safety_worker([f('blank',now-15),f('valid',now-1)])
                self.assertEqual(calls[0][1],[detail])
                import json
                payload=json.loads(calls[1][0][-1]['content'])
                self.assertEqual(payload['current_frame_times'],[now-1])
                self.assertEqual(payload['recent_responses'],[]);self.assertIsNone(payload['incident'])
                self.assertEqual([r['text'] for r in payload['recent_memory']],['Newer visible stance'])

    def test_replay_visual_vote_uses_frames_not_the_caption_and_only_requests_checkin(self):
        import safety as config
        now=time.time()
        core=SimpleNamespace(reset_peak_memory=lambda:None,get_peak_memory=lambda:0)
        mlx=ModuleType('mlx');mlx.core=core
        for vote,expected in [('1','check_in'),('0','monitor'),('3','monitor')]:
            with self.subTest(vote=vote),tempfile.TemporaryDirectory() as d:
                s=SafetyController(Path(d)/'s.json');s.enable(True);calls=[]
                def gen(sel,msgs,imgs,tokens,constraint=None):
                    calls.append((msgs,imgs))
                    output=vote if tokens==1 else 'Looks like stretching' if imgs else '{"action":"monitor","concern":"ordinary","evidence":"stretching"}'
                    yield SimpleNamespace(text=output,generation_tokens=1)
                with patch.dict(sys.modules,{'mlx':mlx,'mlx.core':core}),patch.object(config,'DIRECT_CHECK_PROMPT','Assess images.',create=True),patch.object(lab,'engine',{'repo':'test','processor':object()}),patch.object(lab,'safety',s),patch.object(lab,'visual_history',VisualHistory(Path(d)/'h.db')),patch.object(lab,'stream_tokens',gen),patch.object(lab,'ChoiceConstraint',lambda *args:None),patch.object(lab,'decode_frame',lambda x:SimpleNamespace(getextrema=lambda:((1,2),)*3)),patch.object(lab,'metrics'),patch.object(lab,'update_gpu'):
                    lab.begin('running');lab.safety_worker([lab.TimedFrame(frame='fixture',captured_at=now+i) for i in (-2,-1)])
                    self.assertEqual(lab.state['result']['safety_trace']['final_action'],expected)
                    self.assertEqual(len(calls[-1][1]),2)
                    self.assertNotIn('stretching',str(calls[-1][0]))
                    self.assertEqual(s.incident is not None,expected=='check_in')

    def worker_case(self, repair):
        with tempfile.TemporaryDirectory() as d:
            h=VisualHistory(Path(d)/'h.db');s=SafetyController(Path(d)/'s.json');s.enable(True)
            core=ModuleType('mlx.core');core.reset_peak_memory=lambda:None;core.get_peak_memory=lambda:0
            mlx=ModuleType('mlx');mlx.core=core
            metrics=[];calls=[]
            outputs=['Pillow moved from chair to vase.', '{"action":"monitor","concern":"ordinary","evidence":"normal","check_in":42}',
                     '{"action":"monitor","concern":"ordinary","evidence":"normal"}' if repair else '{broken']
            def generate(*args):
                calls.append(args)
                yield SimpleNamespace(text=outputs.pop(0),generation_tokens=25)
            with patch.dict(sys.modules,{'mlx':mlx,'mlx.core':core}),patch.object(lab,'engine',{'repo':'test'}),patch.object(lab,'safety',s),patch.object(lab,'visual_history',h),patch.object(lab,'stream_tokens',generate),patch.object(lab,'decode_frame',lambda x:SimpleNamespace(getextrema=lambda:((0,255),)*3)),patch.object(lab,'metrics',metrics.append),patch.object(lab,'update_gpu',lambda x:None):
                lab.begin('running');lab.safety_worker([lab.TimedFrame(frame='placeholder',captured_at=time.time()-1)])
                self.assertEqual(h.stats()['count'],1)
                self.assertEqual(len(calls),3)
                self.assertTrue(lab.state['result']['safety_trace']['history_saved'])
                self.assertEqual(lab.state['phase'],'ready' if repair else 'error')
                self.assertTrue(any(m['kind']=='safety_coverage' for m in metrics))
                self.assertTrue(any(m['kind']=='safety_decision_invalid' for m in metrics))
                if not repair:self.assertIsNone(s.incident)

    def test_format_repair_preserves_evidence(self):self.worker_case(True)
    def test_failed_repair_still_preserves_evidence(self):self.worker_case(False)


class GroundingTests(unittest.TestCase):
    def test_guard_accepts_only_supported_code_and_separates_sources(self):
        import evidence_guard as guard
        import json,threading
        core=ModuleType('mlx.core');mlx=ModuleType('mlx');mlx.core=core
        for code,expected in [('0',True),('1',False),('2',False),('',False)]:
            calls=[]
            def stream(*args):
                calls.append(args)
                yield SimpleNamespace(text=code)
            with patch.dict(sys.modules,{'mlx':mlx,'mlx.core':core}),patch.object(guard,'ChoiceConstraint',lambda *a:object()),patch.object(guard,'stream_tokens',stream):
                result=guard.verify_visual_answer({'processor':object()},'Where is it?','On the chair.',
                    'Object on vase.',[{'timestamp':1,'text':'Object on chair.'}],threading.Event())
            self.assertEqual(result,expected)
            payload=json.loads(calls[0][1][-1]['content'])
            self.assertEqual(payload['current_visual_observation'],'Object on vase.')
            self.assertEqual(payload['historical_observations'][0]['text'],'Object on chair.')
            self.assertEqual(calls[0][3],1)

    def test_contradiction_is_repaired_before_publication(self):
        from PIL import Image
        core=ModuleType('mlx.core');core.reset_peak_memory=lambda:None;core.get_peak_memory=lambda:0
        mlx=ModuleType('mlx');mlx.core=core
        outputs=['The object is on the vase.','It is on the chair.','It is on the vase.'];calls=[];checks=[]
        def stream(*args):
            calls.append(args)
            yield SimpleNamespace(text=outputs.pop(0),generation_tokens=12,generation_tps=100)
        def verify(*args):
            checks.append(args)
            return len(checks)>1
        engine={'mode':'split','repo':'test','processor':object()}
        with patch.dict(sys.modules,{'mlx':mlx,'mlx.core':core}),patch.object(lab,'engine',engine),patch.object(lab,'stream_tokens',stream),patch.object(lab,'verify_visual_answer',verify),patch.object(lab,'metrics',lambda x:None),patch.object(lab,'update_gpu',lambda x:None):
            lab.begin('running')
            body=lab.AnalyzeRequest(interaction=True,context_route='current',prompt='Where is the object?',history=[{'role':'user','content':'Where is it?'},{'role':'assistant','content':'WRONG OLD LOCATION'}])
            lab.analyze_worker(body,Image.new('RGB',(20,20)))
            self.assertEqual(lab.state['phase'],'ready',lab.state.get('error'))
            self.assertEqual(lab.state['result']['text'],'It is on the vase.')
            self.assertNotIn('WRONG OLD LOCATION',str(calls[0][1]))
            self.assertEqual(len(calls),3) # observer cached during answer repair
            self.assertEqual(len(checks),2)

if __name__=='__main__':unittest.main()
