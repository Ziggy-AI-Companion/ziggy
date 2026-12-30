"""Natural conversation, text-only memory, local document reading, and bounded sensor actions."""
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'vlm'))
import companion
import document_reading
from pydantic import ValidationError
from reachy_posture import MonitoringHead, NEUTRAL, gravity, tilt_degrees
from unittest.mock import MagicMock
from reachy_device import heard_bearing, heard_direction


class NaturalConversation(unittest.TestCase):
    def route(self,text,name='Ziggy',incident=None,captured=None,echo='',lang='en'):
        return companion.route_speech(text,name,incident,captured,echo,lang)

    def test_no_greeting_required_at_any_time(self):
        for text in ('What time is it?', 'Find my phone.', 'Can we talk?', 'And how about tomorrow?',
                     'क्या आप हिंदी में बात कर सकते हैं?', '¿Qué tiempo hace?', "I'm feeling lonely.",
                     'I need help picking dinner.', 'Please read this letter.', 'Remind me at seven.'):
            for follow_up in (False, True):
                self.assertEqual(companion.route_speech(text,'Maple',None,None,follow_up=follow_up),
                                 {'kind':'question','transcript':text})
        self.assertEqual(self.route('Hi Ziggy!')['kind'], 'greeting')
        self.assertEqual(self.route('Hello!')['kind'], 'greeting')
        self.assertEqual(self.route('Stop listening.')['kind'], 'sleep')
        self.assertEqual(self.route('Ziggy find my phone')['transcript'], 'find my phone')
        self.assertEqual(self.route('Ziggy I need help')['kind'], 'help')
        self.assertEqual(self.route('Is -5 less than 2?')['transcript'], 'Is -5 less than 2?')
        self.assertEqual(self.route('Hi Ziggy, what is two plus three?')['transcript'], 'what is two plus three?')

    def test_ambient_and_media_speech_is_suppressed(self):
        for text in ('I said hey Ziggy.', 'Ziggy needs a charge.', 'Thank you.', '[Music]',
                     "Today's show starts at eight.", 'Thanks for watching.', 'Coming up next on TV.'):
            self.assertEqual(self.route(text),{'kind':'ignored','transcript':''},text)

    def test_localized_addresses_and_changed_name(self):
        for text,name,language,prompt in [('Hi Rose Marie, find that key','Rose Marie','en','find that key'),
                                     ('Hola Sigi, busca mis llaves','Ziggy','es','busca mis llaves'),
                                     ('नमस्ते ज़िगी, यह पत्र पढ़ो','Ziggy','hi','यह पत्र पढ़ो'),
                                     ('Hinova, what time is it?','Nova','en','what time is it?')]:
            self.assertEqual(self.route(text,name,lang=language),{'kind':'question','transcript':prompt})
        self.assertEqual(self.route('Read the time','Rose Marie')['kind'],'question')

    def test_checkin_belongs_to_incident_at_capture(self):
        i={'id':'new','awaiting_response':True}
        for phrase in ("I'm okay.",'I fell and my arm hurts.','Estoy bien.','मैं ठीक हूँ।'):
            self.assertEqual(self.route(phrase,incident=i,captured='new')['kind'],'safety',phrase)
            self.assertEqual(self.route(phrase,incident=i,captured='old')['kind'],'ignored',phrase)
        self.assertEqual(self.route('I like this movie',incident=i,captured='new')['kind'],'ignored')
        self.assertEqual(self.route('Hi Ziggy, my leg hurts',incident=i,captured='new')['kind'],'safety')
        self.assertEqual(self.route('Please help me!')['kind'],'help')

    def test_echo_does_not_open_or_clear_incident(self):
        for text in ('I need help.', 'Hi Nova, what time is it?'):
            self.assertEqual(self.route(text,'Nova',echo=text)['kind'],'ignored')

    def test_merged_personalized_question_preserves_the_residents_exact_reply(self):
        incident={'id':'active','awaiting_response':True}
        for prompt in ('Jamie, are you okay?', 'I missed that. Are you okay or do you need help?'):
            for reply in ('Yes, I am okay.', 'I need help.', "I am okay but can't get up."):
                decision=self.route(prompt+' '+reply,incident=incident,captured='active',echo=prompt)
                self.assertEqual(decision,dict(kind='safety',incident_id='active',transcript=reply))
            self.assertEqual(self.route(prompt,incident=incident,captured='active',echo=prompt)['kind'],'ignored')
        text='I hurt myself. Yes, I am okay.'
        self.assertEqual(companion.after_playback(text,'Are you okay?'),text)

    def test_partial_speaker_echo_never_raises_a_help_incident(self):
        self.assertEqual(self.route('I need help.',echo='Please say I am okay or I need help.')['kind'],'ignored')
        self.assertEqual(self.route('I need help.',echo='Are you okay?')['kind'],'help')

    def test_invalid_companion_names(self):
        for name in (' ', '!!!','Zero2','One Two Three Four Five'):
            with self.assertRaises(ValidationError):companion.Preferences(name=name)
        self.assertEqual(companion.Preferences(name='  Rosa  María ').name,'Rosa María')

    def test_false_interruption_in_another_language_never_reaches_conversation(self):
        playback = 'हाँ, मैं हिंदी में बात कर सकता हूँ। मैं आपकी कैसे मदद कर सकता हूँ?'
        for phrase in ['Thank you.', 'Thanks!', 'Gracias', 'धन्यवाद', 'Music', 'Ha']:
            check = companion.route_speech(phrase, 'Ziggy', None, None, playback, 'en', follow_up=True)
            self.assertEqual(check, {'kind':'ignored', 'transcript':''}, phrase)
        self.assertEqual(self.route('What time is it?',echo=playback)['kind'],'question')
        self.assertEqual(companion.route_speech('Thank you.', 'Ziggy', None, None, follow_up=True)['kind'], 'question')

    def test_echo_swaps_words_or_matches_playback_audio(self):
        for t,e in [('Two plus two equals four.', 'Two plus two is four.'),
                    ('I am here.', 'I’m here.'), ('I am listening', 'Okay. I’m listening.'),
                    ('What is the weather in the city?', 'What is the weather in your city?')]:
            self.assertEqual(self.route(t,echo=e)['kind'],'ignored')
        self.assertEqual(companion.route_speech('How can I help?', 'Ziggy', None, None, 'Some speech',
                                                acoustic_echo=True)['kind'], 'ignored')
        self.assertEqual(self.route("I am here. What time is it?",echo="I'm here.")['transcript'],'What time is it?')
        self.assertEqual(self.route("I am here, I need help.",echo="I'm here.")['kind'],'help')
        self.assertEqual(self.route('Where are my glasses?',echo='Would you like a story?')['kind'],'question')

    def test_different_voice_direction_is_a_hint_and_never_a_passcode(self):
        def check(s, **kw):
            return companion.route_speech(s,'Ziggy',None,None,source_changed=True,follow_up=True,**kw)['kind']
        self.assertEqual(check('Yesterday evening.'), 'ignored')
        self.assertEqual(check('Where is the library?'), 'question')
        self.assertEqual(check('San Ramon',profile=True), 'question')
        self.assertEqual(check('I need help.',uncertain=True,acoustic_echo=True),'help')

    def test_safety_bypasses_noise_filters_but_stale_reply_cannot_enter_chat(self):
        incident={'id':'live','awaiting_response':True}
        def check(words):
            return companion.route_speech(words,'Ziggy',incident,'live','Are you okay?', uncertain=True,
                                           acoustic_echo=True,source_changed=True)['kind']
        for text in ("I’m okay", 'I need help', 'Estoy bien.', 'मुझे मदद चाहिए'):
            self.assertEqual(check(text), 'safety', text)
        self.assertEqual(check('Thank you.'),'ignored')
        self.assertEqual(self.route("I'm okay",captured='expired')['kind'],'ignored')

    def test_playback_audio_is_local_tolerates_gain_delay_and_preserves_interruption(self):
        import numpy as np
        from playback_filter import spectrum, playback_matches
        rng=np.random.default_rng(234)
        phase=np.arange(320)*2*math.pi/16000
        def voice():
            f=rng.uniform(200,3000,(100,1))
            return np.sin(f*phase).astype(np.float32).ravel()
        original=voice()
        refs=[spectrum(original)]
        echo=np.pad(original * .15, (650, 1000))
        echo+=rng.normal(0,.001,len(echo))
        self.assertTrue(playback_matches(echo,refs))
        self.assertFalse(playback_matches(voice(),refs))
        self.assertFalse(playback_matches(np.zeros(8000),refs))
        self.assertFalse(playback_matches(np.r_[original[:12000],voice()[:18000]],refs))


class Views(unittest.TestCase):
    def test_liquid_questions_use_the_current_object_and_exclude_unrelated_amounts(self):
        for text in ('Can you tell me how much water do I have left in my glass?', 'How full is my cup?',
                     '¿Cuánta agua queda en mi vaso?', 'Combien d’eau reste dans mon verre ?', 'मेरे गिलास में कितना पानी है?'):
            self.assertEqual(companion.intent(text)['task'],'liquid',text)
        self.assertEqual(companion.intent('And how full is it?', 'Find my glass')['task'],'liquid')
        for text,prior in [('How full is it?','Find my pillow'),('How much water should I drink?','Find my cup'),
                           ('How much does my glass cost?',''),('How much is my rent?','Find my glass'),
                           ('How much does my bottle weigh?',''), ('How much medication is left in the bottle?','')]:
            self.assertEqual(companion.intent(text,prior)['task'],'chat')

    def test_liquid_reading_requires_a_located_vessel_and_a_visible_ordered_waterline(self):
        from PIL import Image
        from types import SimpleNamespace
        from liquid_level import inspect
        body=SimpleNamespace(subject='How much water is in my glass?',locale='en_US',view='front',captured_at=1.)
        def read(*responses):
            import json
            answers=iter(responses)
            return inspect(body,Image.new('RGB',(400,300)),lambda messages,image:json.dumps(next(answers)))
        vessel={'vessel':'one','box':[100,200,800,650]}
        for start,status in [({'vessel':'none'},'not_seen'),({'vessel':'multiple'},'multiple'),
                             ({'vessel':'one','box':[130,100,131,101]},'uncertain')]:
            self.assertEqual(read(start)['status'],status)
        for measured in [{'visibility':'unclear'}, {'visibility':'surface','appearance':'clear','y':[100,980,900]},
                         {'visibility':'surface','appearance':'colored','y':[100,450,850]}]:
            self.assertEqual(read(vessel,measured)['status'],'uncertain')
        self.assertIn('halfway',read(vessel,{'visibility':'surface','appearance':'clear','y':[100,500,900]})['text'])

    def test_queries_route_without_cloud_and_cannot_select_arbitrary_motor_targets(self):
        for q,kind in [('Find my glasses','find'),('What changed near the entryway?','changes'),
                       ('Remember this view as my side table.','remember'),('Read this letter.','document'),
                       ('Please check the floor.','floor'),('मेरा चश्मा खोजो।','find'),
                       ('Drive the motor 120 degrees','chat')]:
            self.assertEqual(companion.intent(q)['task'],kind,q)

    def test_voice_can_select_a_repeatable_place_view(self):
        self.assertEqual(companion.intent('Save the view on the right as my entryway.'),
                         {'task':'remember','subject':'entryway','view':'right'})

    def test_persistent_profile_and_latest_confirmed_observation(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'preferences.json';store=companion.CompanionStore(p)
            store.configure(companion.Preferences(name='Leo',speaker='mac'))
            store.remember('object','glasses','On the desk',80,'left')
            store.remember('object','glasses','On the shelf',70,'right')
            restored=companion.CompanionStore(p)
            self.assertEqual(restored.preferences.name,'Leo')
            self.assertEqual(restored.recall('object','GLASSES')['view'],'left')
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            self.assertNotIn('frame',json.loads(p.read_text())['notes']['object/glasses'])
            restored.clear();self.assertIsNone(companion.CompanionStore(p).recall('object','glasses'))
            self.assertEqual(companion.CompanionStore(p).preferences.name,'Leo')

    def test_document_quotes_only_locally_read_complete_lines(self):
        rows=[dict(text='Date May 16',x=.1,y=.4,right=.8,top=.6),
              dict(text='99',x=.01,y=.2,right=.8,top=.4)]
        status,text=document_reading.response('readable',rows,'en_US')
        self.assertEqual(status,'partial');self.assertIn('whole page',text);self.assertNotIn('99',text)
        self.assertIn('May 16',document_reading.response('readable',rows[:1],'en_US')[1])
        self.assertEqual(document_reading.response('readable',None,'es_ES')[0],'partial')

    def test_antenna_cue_keeps_ownership_of_the_monitoring_pose(self):
        head=MonitoringHead(MagicMock())
        head.owns_motors=True;head.target=dict(NEUTRAL,yaw=.015)
        head.move=MagicMock(side_effect=lambda pose,antennas,duration:{'antennas_position':antennas})
        head.antenna_cue()
        self.assertEqual(head.move.call_count,2)
        self.assertTrue(all(call.args[0]==head.target for call in head.move.call_args_list))

    def test_camera_registration_needs_matching_background_across_the_view(self):
        from PIL import Image, ImageDraw
        rng=random.Random(42);room=Image.new('RGB',(640,360),'white');draw=ImageDraw.Draw(room)
        for j in range(650):
            x,y=rng.randrange(640),rng.randrange(360);size=rng.randrange(2,12)
            draw.ellipse((x,y,x+size,y+size),fill=tuple(rng.randrange(256) for _ in range(3)))
        self.assertEqual(companion.alignment(room,room)['status'],'aligned')
        moved=Image.new('RGB',room.size,'gray');moved.paste(room,(35,0))
        self.assertEqual(companion.alignment(room,moved)['status'],'shifted')
        self.assertEqual(companion.alignment(room,Image.new('RGB',room.size))['status'],'uncertain')

    def test_sensor_requires_a_consistent_spoken_direction_and_valid_gravity(self):
        for angle,expected in [(30,'left'),(90,'front'),(135,'right')]:
            s={'angle':math.radians(angle),'speech_detected':True}
            self.assertEqual(heard_direction([s,s]),expected)
            self.assertEqual(heard_bearing([s,s]),90-angle)
            self.assertIsNone(heard_direction([s,dict(s,speech_detected=False)]))
        self.assertIsNone(heard_direction([{'angle':0,'speech_detected':True},{'angle':3,'speech_detected':True}]))
        self.assertIsNone(gravity({'accelerometer':[0,0,0]}))
        self.assertIsNone(tilt_degrees(None,None))
        self.assertAlmostEqual(tilt_degrees(gravity({'accelerometer':[0,0,9.8]}),gravity({'accelerometer':[0,9.8,0]})),90)


if __name__=='__main__':unittest.main()
