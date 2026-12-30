import base64,hashlib,json,os,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from io import BytesIO
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'vlm'))
from replay_trace import save_review
from replay_report import publish
class TraceTest(unittest.TestCase):
    def test_trace_matches_pixels_and_keeps_misses_in_denominator(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp)/'trial';run.mkdir()
            buf=BytesIO();Image.new('RGB',(3,3),'red').save(buf,format='JPEG');data=buf.getvalue()
            frames=[SimpleNamespace(frame='data:image/jpeg;base64,'+base64.b64encode(data).decode(),captured_at=t) for t in [10,12]]
            trace={'status':'ok','observation':'person bends','raw_decision':'monitor','disposition':'no_incident_requested','vision_ms':2500}
            with patch.dict(os.environ,{'VLM_BENCHMARK_REVIEW_DIR':str(run/'evidence')}):save_review(frames,trace)
            saved=json.loads((run/'evidence/reviews.jsonl').read_text());img=run/'evidence'/saved['samples'][0]['jpeg']
            self.assertEqual(img.read_bytes(),data);self.assertEqual(saved['samples'][1]['sha256'],hashlib.sha256(data).hexdigest())
            clips=[dict(id='seen',preview_verified=True,new_incidents=['i'],source_start=9,source_end=11,seconds_to_signal=4),dict(id='miss',preview_verified=True,new_incidents=[],source_start=99,source_end=102),dict(id='broken',preview_verified=False,new_incidents=[])]
            r=dict(suite='falls',clips=clips,incident_events=[]);publish(run,r);s=r['scorecard']
            self.assertEqual((s['fall_recall'],s['counts']['unscored'],s['clip_start_to_visible_signal']['n']),(.5,1,1))
            self.assertIn('1/2 sampled frames inside clip',(run/'review-gallery.html').read_text())
if __name__=='__main__':unittest.main()
