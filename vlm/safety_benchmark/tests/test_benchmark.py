import sys,unittest,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from benchmark import parse_answer,score,should_stop

class BenchmarkTests(unittest.TestCase):
    def test_format_failures_do_not_stop_model(self):
        self.assertFalse(should_stop([dict(status='error',error_kind='format')]*3))
        self.assertFalse(should_stop([dict(status='error',error_kind='runtime')]*2))
        self.assertTrue(should_stop([dict(status='error',error_kind='runtime')]*3))
    def test_descriptions_are_not_reinterpreted_as_labels(self):
        obj=dict(fall='person lying down',fire='absent',smoke='absent',aggression='absent',evidence='Person on floor.')
        with self.assertRaises(ValueError):parse_answer(json.dumps(obj))
    def test_malformed_and_unfinished_reasoning_fail(self):
        for text in ['yes','<think>some analysis','{"fall":"yes"}']:
            with self.assertRaises(ValueError):parse_answer(text)
    def test_private_reasoning_not_scored(self):
        obj=dict(fall='present',fire='absent',smoke='absent',aggression='uncertain',evidence='Person falls.')
        self.assertEqual(parse_answer('<think>private</think>'+json.dumps(obj)),obj)
    def test_errors_and_unknowns_are_not_dropped(self):
        base=dict(model='test',source='test',target='fall',label_scope='whole_clip')
        rows=[dict(base,positive=True,status='ok',prediction={'fall':'present'},inference_ms=100),dict(base,positive=True,status='error'),dict(base,positive=True,status='ok',prediction={'fall':'uncertain'},inference_ms=200),dict(base,positive=False,status='ok',prediction={'fall':'present'},inference_ms=300),dict(base,positive=False,status='ok',prediction={'fall':'absent'},inference_ms=400)]
        r=score(rows)[0]
        self.assertEqual((r['tp'],r['fn'],r['fp'],r['tn']),(1,2,1,1))
        self.assertEqual(r['strict_accuracy'],.4)
        self.assertEqual(r['recall'],1/3)
        self.assertEqual(r['median_inference_ms'],250)
        self.assertEqual(r['p95_inference_ms'],400)
    def test_no_positive_events_not_perfect_recall(self):
        r=score([dict(model='t',source='t',target='fire',positive=False,status='ok',prediction={'fire':'absent'})])[0]
        self.assertIsNone(r['recall'])

if __name__=='__main__':unittest.main()
