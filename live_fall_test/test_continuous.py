import unittest
import continuous
from continuous import summarize
class Rearm(unittest.TestCase):
    def test_old_badge_is_not_a_new_detection(self):
        rows=[dict(id=str(n),seconds=3) for n in range(3)]
        segments=[dict(first=t,end=t+3,count=90,gap=.04) for t in (100,103+continuous.GAP,106+2*continuous.GAP)]
        preview=dict(segments=segments,lead=98,repeat=False,badges=[(105,'AMBER'),(112+2*continuous.GAP,'RED')])
        events=[dict(event='incident',id='a',at=104,start=99,end=103),dict(event='response',id='a',at=111,outcome='okay',source='spoken',transcript="Yes, I'm okay."),dict(event='incident',id='b',at=111+2*continuous.GAP,start=104+2*continuous.GAP,end=109+2*continuous.GAP)]
        r=summarize(rows,preview,events,[],{'a':108},{'a'})
        self.assertEqual(r['verified_repeat_pairs'],[['0','2']])
        self.assertEqual(r['clips'][1]['new_incidents'],[])
        self.assertEqual(r['clips'][1]['measured_gap_seconds'],continuous.GAP)
        self.assertEqual(r['clips'][1]['seconds_since_prior_spoken_ok_at_clip_start'],continuous.GAP-8)
        self.assertEqual(summarize(rows,preview,events,[],{'a':108},set())['verified_repeat_pairs'],[])
if __name__=='__main__':unittest.main()
