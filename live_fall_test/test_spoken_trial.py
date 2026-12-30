import unittest
from spoken_trial import reply_due,loop_results
class SpokenTrial(unittest.TestCase):
    def test_wait_for_exact_announcement_once(self):
        inc=dict(id='a',state='checking',awaiting_response=True,announcement_id='first')
        receipt=dict(event='checkin_delivered',id='a',announcement_id='first')
        self.assertFalse(reply_due(inc,[],{}))
        self.assertFalse(reply_due(inc,[dict(receipt,announcement_id='other')],{}))
        self.assertTrue(reply_due(inc,[receipt],{}))
        self.assertFalse(reply_due(inc,[receipt],{'a':1}))
    def test_resolution_requires_spoken_transcript_and_same_resolved_incident(self):
        events=[dict(event='incident',id='a'),dict(event='response',id='a',source='spoken',outcome='okay',transcript="Yes, I'm okay.",at=5)]
        def passed(events,resolved):return loop_results(events,{'a':3},resolved)[0]['passed']
        self.assertTrue(passed(events,{'a'}))
        self.assertFalse(passed(events,{'b'}))
        for changes in [dict(source='button'),dict(transcript='Help me'),dict(at=2),dict(id='b')]:
            self.assertFalse(passed([events[0],dict(events[1],**changes)],{'a'}))
if __name__=='__main__':unittest.main()
