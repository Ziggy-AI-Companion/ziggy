import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from benchmark import completed_rows
from prepare_expanded import safe_path

class ExpandedTests(unittest.TestCase):
    def test_resume_requires_exact_protocol(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'r.jsonl';p.write_text(json.dumps(dict(id='a',model='x',prompt_sha256='old'))+'\n')
            with self.assertRaises(ValueError):completed_rows(p,[dict(id='a')],dict(model='x',prompt_sha256='new'))
            rows,seen=completed_rows(p,[dict(id='a')],dict(model='x',prompt_sha256='old'))
            self.assertEqual(seen,{'a'})
    def test_resume_rejects_duplicate_and_partial_output(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'r.jsonl';p.write_text('{"id":"a"}\n{"id":"a"}\n')
            with self.assertRaises(ValueError):completed_rows(p,[dict(id='a')],{})
            p.write_text('{"id":')
            with self.assertRaises(ValueError):completed_rows(p,[dict(id='a')],{})
    def test_extraction_stays_inside_benchmark(self):
        for name in ['../outside','/tmp/outside','safe/../../outside']:
            with self.assertRaises(ValueError):safe_path(Path('/tmp/bench'),name)
        self.assertEqual(safe_path(Path('/tmp/bench'),'a/b.mp4'),Path('/tmp/bench/a/b.mp4'))
