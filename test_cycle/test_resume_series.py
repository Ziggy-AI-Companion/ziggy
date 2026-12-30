import json,hashlib,tempfile,tarfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import nightly
class ResumeSeries(unittest.TestCase):
    def test_interrupt_resume_skip_finished_cohort_and_preserve_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);dst=root/'nightly-runs';dst.mkdir();(root/'checkpoints').mkdir()
            archive=root/'checkpoints/test.tar.gz'
            with tarfile.open(archive,'w:gz'):pass
            cp={'checkpoint':archive.name,'checksum':hashlib.sha256(archive.read_bytes()).hexdigest()}
            plan={'nights':[[dict(id=k,positive=True,source='test',duration=3,sha256='a'*64) for k in ids] for ids in [('a',),('b','c')]]}
            played=[]
            def fake(row,out,sequence,progress,**kw):
                ids=[r['id'] for r in sequence];played.append(ids);clips=[dict(id=i,new_incidents=[],preview_verified=True,source_start=j*63,source_end=j*63+3,reviews=2,safety_errors=0,outcome='no new signal',seconds_to_signal=None) for j,i in enumerate(ids)]
                report=dict(clips=clips,incident_events=[],spoken_loops=[],load_events=1,unattributed_incident_ids=[])
                if ids==['b','c']:
                    progress.update(report,2,1,'next',None);raise KeyboardInterrupt
                progress.update(report,len(ids),len(ids),'Finished playback',None);return report
            stub=SimpleNamespace(continuous=SimpleNamespace(),runclip=fake,dump=lambda path,r:path.write_text(json.dumps(r)))
            with patch.object(nightly,'ROOT',root),patch.object(nightly,'snap',return_value=cp) as snap,patch.dict('sys.modules',{'run':stub}),patch.object(nightly.subprocess,'run',return_value=SimpleNamespace(returncode=0)),patch.object(nightly.shutil,'disk_usage',return_value=SimpleNamespace(free=200e9)):
                for date,expected in [('2026-11-09',1),('2026-11-10',0)]:
                    path,state=nightly.campaign(dst,'all',[1,2],plan,date,False)
                    self.assertEqual(nightly.execute(dst,path,state,plan),expected)
                self.assertEqual(played,[['a'],['b','c'],['c']]);self.assertEqual(snap.call_count,1)
                last=json.loads((dst/state['runs']['2']/'progress.json').read_text());self.assertEqual(last['rotation']['counts']['failed'],3);self.assertEqual(len(last['sessions']),2)
if __name__=='__main__':unittest.main()
