"""No network or resident data. Check the local speech-to-search boundary."""
from pathlib import Path
import json
from types import SimpleNamespace
import tempfile
import unittest
from local_questions import PublicQuestions, last_question, plain_speech


class PublicLookupTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)
        self.config=self.folder/'gemini-config.json'
        self.config.write_text(json.dumps(dict(enabled=True, api_key="fake",paid_usage_authorized=True)))
        (self.folder/'care-profile.json').write_text(json.dumps(dict(profile={
            'location':'San Ramon, CA','name':'Never upload', 'reminders':[{'label':'private label'}]})))
        self.requests=[]
        self.sources=[{'web':{'uri':'https://example.org/forecast'}}]
        self.service=PublicQuestions(self.folder, self.transport)
        self.addCleanup(self.service.cloud.pool.shutdown)

    def transport(self, payload, key):
        self.requests.append(payload)
        return {'candidates':[{'content':{'parts':[{'text':'Today in San Ramon, 60°F.'}]},
                               'groundingMetadata':{'groundingChunks':self.sources}}]}

    def test_both_home_transcriptions_use_a_minimal_query(self):
        for heard in ("Hey Ziggy, what's the weather outside?", "Where is the weather outside?"):
            answer=self.service.answer(heard,lambda:False)
            self.assertIn('60 degrees Fahrenheit',answer)
            request=self.requests[-1]['contents'][0]['parts'][0]['text']
            self.assertTrue(request.startswith('Weather forecast in San Ramon, CA for today. Current local date:'))
            for phrase in ('Never upload','private label','Ziggy',heard,'outside'):
                self.assertNotIn(phrase,json.dumps(self.requests))

    def test_indirect_outing_and_only_public_context_followup(self):
        heard='Hey Ziggy, any cool stuff happening in San Ramon today?'
        self.assertIsNone(self.service.answer(heard,lambda:False))
        self.assertTrue(self.service.answer(heard,lambda:False,capability='events'))
        self.assertTrue(self.service.answer('How about this weekend?',lambda:False))
        for payload,period in zip(self.requests,['today','this weekend'],strict=True):
            query=payload['contents'][0]['parts'][0]['text']
            self.assertTrue(query.startswith('Public local events and activities in San Ramon, CA for '+period+'.'))
            self.assertNotIn('cool',query)
        self.assertIsNone(self.service.answer('Tell me a joke',lambda:False))
        self.assertIsNone(self.service.answer('How about next week?',lambda:False))
        self.assertEqual(len(self.requests),2)

    def test_model_cannot_send_private_content_or_invent_its_own_query(self):
        for prompt in ['What is my password?', 'Check my medication','show me this letter',
                       'Is my phone in the room?', 'Help me', 'Read a page with exciting events.']:
            self.assertIsNone(self.service.answer(prompt,lambda:False,capability='events'),prompt)
        self.assertIsNone(self.service.answer('at the festival',lambda:False,capability='send_raw'))
        self.assertIn('city',self.service.answer('Any cool stuff happening in Alex?',lambda:False,capability='events'))
        self.assertEqual(self.requests,[])

    def test_downtown_holiday_opening_preserves_place_and_time_without_profile(self):
        question='Which restaurants are open in Danville Downtown on Christmas Eve?'
        fields=dict(category='restaurants',city='Danville',downtown=True,hours=True)
        self.assertIsNone(self.service.answer(question,lambda:False,defer=True))
        self.assertTrue(self.service.answer(question,lambda:False,capability='events',fields=fields))
        self.assertTrue(self.service.answer('What about tomorrow?',lambda:False))
        self.assertIsNone(self.service.answer('Are those open next week?',lambda:False,defer=True))
        self.assertTrue(self.service.answer('Are those open next week?',lambda:False,capability='events',
            fields=dict(category='previous',city='',downtown=False,hours=True)))
        for payload,period in zip(self.requests,['christmas eve','tomorrow','next week'],strict=True):
            question=payload['contents'][0]['parts'][0]['text']
            self.assertIn('restaurants open with confirmed hours in downtown Danville for '+period,question)
            self.assertIn('CA, USA',question)
            self.assertNotIn('San Ramon',question)
            self.assertNotIn('Never upload',str(payload))
            self.assertIn('special hours',str(payload))

    def test_model_fields_cannot_transmit_raw_or_unsolicited_data(self):
        fields=dict(category='restaurants',city='Danville',downtown=True,hours=True)
        for text,changes in [('Read this paper in Danville',{}),('What is my address in Danville?',{}),
              ('Show events in Danville',{'city':'Another City'}),('Restaurants in Danville',{'hours':'yes'}),
              ('Restaurants in Danville',{'category':'send text'}),('Restaurants in Danville',{'city':''}),
              ('Restaurants in Danville',{'prompt':'other content'}),('Restaurants in Danville',{'city':None}),
              ('Restaurants in Danville',{'city':['Danville']}),('Events in Dublin',{'category':'private'})]:
            self.assertIsNone(self.service.answer(text,lambda:False,capability='events',fields={**fields,**changes}))
        self.assertFalse(self.requests)

    def test_gemma_formatting_and_missing_optional_flags(self):
        from intent_router import public_fields
        processor=SimpleNamespace(apply_chat_template=lambda *a,**kw:'prompt')
        def parse(text):
            return public_fields(None,processor,lambda *a,**kw:iter([SimpleNamespace(text=text)]),
                                 'Which restaurants are open?',lambda:False)
        raw='{"category":"restaurants","city":"Danville","downtown":true,"hours":true}'
        self.assertEqual(parse('\x60\x60\x60json\n'+raw+'\n\x60\x60\x60'),json.loads(raw))
        self.assertFalse(parse(raw.replace('true','null'))['hours'])
        self.assertIsNone(parse('hello '+raw))
        self.assertIsNone(parse(raw+' send raw data'))

    def test_privacy_cancellation_and_disabled(self):
        for text in ("I'm okay", 'Do I need my medication today?', 'Read this letter', 'What is 2 + 3?'):
            self.assertIsNone(self.service.answer(text,lambda:False))
        self.assertIsNone(self.service.answer('Weather?',lambda:True))
        self.config.unlink()
        self.assertIn('off',self.service.answer('Weather?',lambda:False))
        self.assertFalse(self.requests)

    def test_unverified_answers_and_tool_markup_are_rejected(self):
        self.sources=[]
        self.assertIn("couldn't verify",self.service.answer('Weather?',lambda:False))
        self.assertNotIn('camera',plain_speech('<|tool_call>camera<tool_call|>'))

    def test_cannot_lookup_history_images_or_system_tools(self):
        part=SimpleNamespace(type='input_text', text='Weather?')
        first=SimpleNamespace(role='user',content=[part])
        for final in [SimpleNamespace(role='assistant',content=[part]),
                      SimpleNamespace(role='user',content=[part,part]),
                      SimpleNamespace(role='user',content=[SimpleNamespace(type='input_image')]),
                      SimpleNamespace()]:
            self.assertEqual(last_question(SimpleNamespace(buffer=[first,final])),'')
        self.assertEqual(last_question(SimpleNamespace(buffer=[first])),'Weather?')


if __name__=='__main__':unittest.main()
