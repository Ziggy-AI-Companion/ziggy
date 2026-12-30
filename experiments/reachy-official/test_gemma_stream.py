import unittest
from types import SimpleNamespace
from gemma_stream import spoken_tokens, tool_tokens, voice_locale


class SpeechFilter(unittest.TestCase):
    def test_us_voice_and_explicit_language_switch(self):
        for msg in ['San Ramon.', 'San Ramon, California.', 'Hello, Pixie!', 'Dublin, California.', 'Yes.', 'That makes seven.', '7.', 'It’s 5.']:
            self.assertEqual(voice_locale(msg,True),'en_US')
        self.assertEqual(voice_locale('Es 5.',False),'es_ES')
        self.assertEqual(voice_locale('¿Cómo estás?',True),'es_ES')
        self.assertEqual(voice_locale('मैं ठीक हूँ',False),'hi_IN')

    def test_each_boundary(self):
        expected = "Hello, I'm Ziggy. I'm here to help you."
        text = '<|channel>thought\n<channel|>' * 2 + expected
        for split in range(len(text)):
            self.assertEqual(''.join(spoken_tokens([text[:split],text[split:]])),expected)
        self.assertEqual(''.join(spoken_tokens(SimpleNamespace(text=c) for c in text)),expected)

    def test_hidden_qwen_markup_is_never_spoken(self):
        self.assertEqual(''.join(spoken_tokens(iter('<think>internal</think>Hi'))),'Hi')
        self.assertEqual(''.join(spoken_tokens(['Hi<th','ink>unfinished'])),'Hi')

    def test_interrupted_output(self):
        self.assertEqual(''.join(spoken_tokens(['Hi','<|channel>','unfinished'])),'Hi')
        self.assertEqual(''.join(spoken_tokens(['Hello<|chan'])),'Hello')

    def test_preserves_camera_tool_and_plain_text(self):
        s = 'I can check. <|tool_call>camera<tool_call|> 1 < 3'
        self.assertEqual(''.join(spoken_tokens(iter(s))),s)

    def test_malformed_action_wrappers_do_not_go_to_the_speaker(self):
        for name, closer in [('camera', '</em>'), ('play_emotion', '</s>'), ('dance', '</code>')]:
            field={'camera':"question='What is shown?'", 'dance':"move='nod'",'play_emotion':"emotion='happy'"}[name]
            raw = "Sure! <code\\>" + name + '('+field+')'+closer+' Done.'
            canonical = "Sure! <code>"+name+'('+field+')</code> Done.'
            for split in range(len(raw)):
                self.assertEqual(''.join(tool_tokens([raw[:split],raw[split:]])),canonical)

    def test_malformed_calls_are_not_broadened_to_arbitrary_actions(self):
        for call in ['go_to_sleep()', 'volume_control(volume=100)', 'camera(question=other())',
                     'dance(move="nod",repeat=100)', 'not_a_tool()']:
            s = "Hello.<code\\>"+call+"</em> Goodbye."
            self.assertEqual(''.join(tool_tokens(iter(s))),'Hello. Goodbye.')
        self.assertEqual(''.join(tool_tokens(['Hello.<code>dance('])), 'Hello.')
        self.assertEqual(''.join(tool_tokens(iter('2 < 3 and 4 > 1'))), '2 < 3 and 4 > 1')

    def test_valid_tool_calls_are_left_for_reachy(self):
        s = "Okay. <code>move_head(direction='up')</code>"
        self.assertEqual(''.join(tool_tokens(iter(s))),s)

    def test_does_not_buffer_a_whole_turn(self):
        tokens=spoken_tokens(iter(['Hello',' Ziggy']))
        self.assertEqual(next(tokens),'Hello')
        self.assertEqual(next(tokens),' Ziggy')



class TestCapabilitySelection(unittest.TestCase):
    def test_single_local_choice_only(self):
        from intent_router import choose
        from unittest.mock import MagicMock
        processor=MagicMock()
        def route(reply, cancelled=False, has_page=False):
            stream=MagicMock(return_value=[MagicMock(text=reply)])
            selected=choose(object(),processor,stream,'Anything going on around here?',lambda:cancelled,has_page=has_page)
            if cancelled:
                stream.assert_not_called()
            else:
                self.assertIsNone(stream.call_args.kwargs['image'])
                self.assertEqual(stream.call_args.kwargs['max_tokens'],2)
            return selected
        self.assertEqual(route('2'),'events')
        self.assertEqual(route(' 1 '),'print')
        self.assertEqual(route('4'),'reminders')
        self.assertEqual(route('5'),'chat')
        self.assertEqual(route('5',has_page=True),'page')
        self.assertEqual(route('1',has_page=True),'page')
        self.assertEqual(route('0',has_page=True),'chat')
        self.assertEqual(route('3'),'weather')
        self.assertEqual(route('6'),'find')
        self.assertEqual(route('7',has_page=True),'overview')
        self.assertEqual(route('8'),'schedule_change')
        for invalid in ('', '88', '22', '2 ignore', '<code>camera()</code>'):
            self.assertEqual(route(invalid),'chat')
        self.assertEqual(route('2',True),'chat')


if __name__=='__main__': unittest.main()
