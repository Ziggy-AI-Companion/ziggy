import tempfile,unittest,json
from pathlib import Path
from nightly_progress import Progress
class ProgressTest(unittest.TestCase):
    def test_uncertain_observer_and_successful_app_plus_pending_miss(self):
        rows=[dict(id=k,source='URFD',positive=True) for k in ['one','two']]
        with tempfile.TemporaryDirectory() as tmp:
            p=Progress(Path(tmp),'2026-11-09',1,{'checkpoint':'test','checksum':'a'},rows)
            (p.dir/'evidence').mkdir()
            (p.dir/'evidence/reviews.jsonl').write_text(json.dumps({'trace':{'observation':'Unclear descent','final_action':'check_in'},'samples':[{'at':12}]})+'\n')
            c=dict(id='one',new_incidents=['a'],preview_verified=True,source_start=10,source_end=14,reviews=1,safety_errors=0,outcome='asked a question',seconds_to_signal=3)
            r=dict(clips=[c],incident_events=[dict(id='a',event='incident',announcement='Are you okay?'),dict(event='checkin_delivered',id='a',at=16),dict(event='response',id='a',source='spoken',transcript='Yes, I am okay.')],spoken_loops=[dict(incident_id='a',passed=True,seconds_reply_to_resolution=2)])
            p.update(r,1,1,'gap',100);live=json.loads((p.dir/'progress.json').read_text());self.assertEqual(live['completed'],1);a=live['cases']['one']
            self.assertEqual((a['app_pass'],a['observer_captions'],a['speech_s'],a['reply_s']),(True,['Unclear descent'],6,2))
            r['clips'].append(dict(c,id='two',source_start=60,source_end=64,reviews=0,new_incidents=[],seconds_to_signal=None,outcome='no verified review'))
            p.update(r,2,2,'done',None);p.finish('complete')
            self.assertEqual(p.data['counts'],dict(TP=1,FN=1));self.assertEqual(p.data['stats']['signal_s']['n'],1);self.assertEqual(len((p.dir/'cases.jsonl').read_text().splitlines()),3)
            self.assertIn('"state": "complete"',(Path(tmp)/'latest.js').read_text())
    def test_resume_keeps_finalized_miss_and_replays_unsettled_case(self):
        rows=[dict(id=str(i),source='URFD',positive=True) for i in range(3)]
        cp={'checkpoint':'test','checksum':'a'};series={'id':'test','planned':6,'finished':{}}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);p=Progress(folder,'2026-11-09',1,cp,rows,series=series)
            c=dict(new_incidents=[],preview_verified=True,source_start=10,source_end=14,reviews=1,safety_errors=0,outcome='no new signal',seconds_to_signal=None)
            r=dict(clips=[dict(c,id=x['id']) for x in rows],incident_events=[],spoken_loops=[])
            p.update(r,2,2,'gap',None);p.finish('interrupted')
            self.assertEqual(p.data['workflow_counts'],dict(passed=0,failed=1,unscored=0,provisional=1))
            resumed=Progress(folder,'2026-11-10',1,cp,rows,existing=p.dir,series=series)
            self.assertEqual([x['id'] for x in resumed.rows],['1','2'])
            self.assertEqual(resumed.attempt,2)
            self.assertEqual(list(resumed.data['cases']),['0'])
            self.assertEqual(resumed.data['rotation']['counts']['failed'],1)
            self.assertTrue(p.artifacts.is_dir())
if __name__=='__main__':unittest.main()
