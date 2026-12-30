import json
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from take_store import TakeStore

class Takes(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.now=1000.;self.store=TakeStore(Path(self.tmp.name),lambda:self.now)
    def new(self):return self.store.start('video/webm;codecs=vp8','test-camera')['key']
    def test_manual_finish_and_multiple_takes_keep_prior_video(self):
        a=self.new();self.store.chunk(a,0,b'first-video');self.store.finish(a,{'start':1000,'end':1002})
        self.store.finish(a,{'start':1000,'end':1002})
        b=self.new();self.store.chunk(b,0,b'second-video');self.store.finish(b,{'start':1003,'end':1004})
        self.assertNotEqual(a,b)
        self.assertEqual((self.store.get(a)['folder']/'camera.webm').read_bytes(),b'first-video')
        self.assertEqual(len((self.store.root/'catalog.jsonl').read_text().splitlines()),2)
    def test_duplicate_start_and_out_of_order_chunks_rejected(self):
        a=self.new()
        with self.assertRaises(HTTPException):self.new()
        with self.assertRaises(HTTPException):self.store.chunk(a,1,b'wrong')
        self.assertEqual(self.store.get(a)['bytes'],0)
    def test_end_stops_video_but_retains_late_response_timing(self):
        a=self.new();self.store.chunk(a,0,b'video');self.store.finish(a,{'start':1000,'end':1001})
        with self.assertRaises(HTTPException):self.store.chunk(a,1,b'extra')
        self.now+=80;self.assertIn(a,self.store.watching())
        self.store.event('app_state',{'incident':{'state':'resolved'}},[a])
        self.now+=41;self.assertNotIn(a,self.store.watching())
    def test_failed_and_expired_takes_are_not_catalogued_as_success(self):
        a=self.new();self.store.finish(a,{'error':'camera denied'})
        self.assertEqual(self.store.get(a)['status'],'incomplete')
        self.assertFalse((self.store.root/'catalog.jsonl').exists())
        b=self.new();self.now+=196;self.new()
        self.assertEqual(self.store.get(b)['status'],'incomplete')
    def test_camera_event_payload_is_metadata_only(self):
        a=self.new();self.store.client_events(a,[{'kind':'camera_frame','at':1000,'media_time':1.2,'frame':'PRIVATE IMAGE'}])
        text=(self.store.get(a)['folder']/'camera-timestamps.jsonl').read_text()
        self.assertNotIn('PRIVATE',text)
        with self.assertRaises(HTTPException):self.store.client_events(a,[{'kind':'camera_frame','at':float('nan')}])
    def test_diagnostic_write_failure_does_not_raise(self):
        a=self.new();(self.store.get(a)['folder']/'timings.jsonl').unlink();(self.store.get(a)['folder']/'timings.jsonl').mkdir()
        self.store.event('model_start',{'job':'test'},[a]);self.assertTrue(self.store.get(a)['timing_error'])

if __name__=='__main__':unittest.main()
