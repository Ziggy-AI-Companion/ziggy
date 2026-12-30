import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'vlm'))
import record_server
from take_store import TakeStore

class Timing(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.original=record_server.store
        record_server.store=TakeStore(self.tmp.name)
        self.key=record_server.store.start('video/webm','fixture')['key']
    def tearDown(self):
        record_server.store=self.original;self.tmp.cleanup()
    def rows(self):
        return [json.loads(x) for x in next(Path(self.tmp.name).glob('*/timings.jsonl')).read_text().splitlines()]
    def test_model_observer_preserves_arguments_outputs_and_exception(self):
        called=[];a,b=object(),object()
        def original(*args):
            called.append(args);yield a;yield b;raise ValueError('model failure')
        wrapped=record_server.timed(original,'fixture')
        selected={'repo':'local'};messages=[{'role':'user','content':'input'}];images=[];processors=[]
        gen=wrapped(selected,messages,images,5,processors)
        self.assertIs(next(gen),a);self.assertIs(next(gen),b)
        with self.assertRaisesRegex(ValueError,'model failure'):next(gen)
        self.assertEqual(called,[(selected,messages,images,5,processors)])
        rows=self.rows();end=next(x for x in rows if x['kind']=='model_end')
        self.assertEqual(end['error_type'],'ValueError')
    def test_middleware_passes_request_and_response_unchanged(self):
        payload=json.dumps({'frames':[{'captured_at':1000,'frame':'PRIVATE_PIXELS'}]}).encode()
        request={'type':'http.request','body':payload,'more_body':False}
        responses=[{'type':'http.response.start','status':200,'headers':[]},
                   {'type':'http.response.body','body':b'{"job":"abc"}','more_body':False}]
        sent=[]
        async def receive():return request
        async def send(message):sent.append(message)
        async def app(scope,recv,output):
            self.assertEqual(await recv(),request)
            for message in responses:await output(message)
        middleware=record_server.TimingMiddleware(app)
        asyncio.run(middleware({'type':'http','path':'/api/safety/review'},receive,send))
        self.assertEqual(sent,responses)
        rows=self.rows();self.assertNotIn('PRIVATE_PIXELS',json.dumps(rows))
        self.assertEqual(next(x for x in rows if x['kind']=='request_received')['captured_at'],[1000])
        self.assertEqual(next(x for x in rows if x['kind']=='request_end')['job'],'abc')

if __name__=='__main__':unittest.main()
