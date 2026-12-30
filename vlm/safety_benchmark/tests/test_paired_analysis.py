import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from paired_analysis import compare

class PairedTests(unittest.TestCase):
    def test_missing_is_not_a_model_win(self):
        s=[dict(id='a',source='x',target='fall',positive=True)]
        r=compare(s,[dict(id='a',status='ok',prediction={'fall':'present'})],[])
        self.assertEqual(r['counts']['not_paired'],1)
        self.assertEqual(r['counts']['7b_only_correct'],0)
        self.assertFalse(r['comparison_complete'])
    def test_both_directions_and_format_error(self):
        s=[dict(id=str(i),source='x',target='fall',positive=True) for i in range(3)]
        def row(i,value):return dict(id=str(i),status='ok',prediction={'fall':value})
        r=compare(s,[row(0,'present'),row(1,'absent'),dict(id='2',status='error')],[row(0,'absent'),row(1,'present'),row(2,'present')])
        self.assertEqual(r['counts']['7b_only_correct'],1)
        self.assertEqual(r['counts']['32b_only_correct'],2)
        self.assertTrue(r['comparison_complete'])
    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):compare([], [{'id':'a'},{'id':'a'}], [])
