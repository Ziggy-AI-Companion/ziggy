"""One unmodified frame and one completed spoken summary per request."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PIL import Image
from page_reader import Reading, photograph, read_page, transcribe


class DirectReaderTest(unittest.TestCase):
    def setUp(self):
        self.photo=photograph(Image.new('RGB',(640,480),(145,136,128)))
        self.prompts=[]
        def template(processor,config,messages,**options):
            self.assertEqual(options['num_images'],1)
            self.assertEqual([m['role'] for m in messages],['system','user'])
            self.prompts.append(messages)
            return 'prompt'
        modules=patch.dict(sys.modules,{'mlx_vlm.prompt_utils':SimpleNamespace(apply_chat_template=template)})
        modules.start()
        self.addCleanup(modules.stop)
        self.generate=MagicMock()
        self.args=(SimpleNamespace(config={}),None,self.generate,self.photo,'en_US',lambda:False)

    def test_hindi_summary_and_followup_preserve_the_page_boundaries(self):
        from page_reader import messages_for_page
        args=(*self.args[:4],'hi_IN',self.args[-1])
        for followup in (None,'What was the date in Hindi?'):
            system,user=messages_for_page('hi_IN',followup)
            self.assertIn('Hindi, using Devanagari',system['content'])
            self.assertIn('tax IDs',system['content'])
            if followup:
                self.assertEqual(user['content'],followup)
            else:
                self.assertIn('Omit recipient names',system['content'])
                self.assertIn('हिंदी',user['content'])
            self.generate.return_value=iter(['शुक्रवार, 16 मई।'])
            self.assertIsInstance(next(read_page(*args,followup=followup)),Reading)
        for response in ('UNREADABLE','An English summary.'):
            self.generate.return_value=iter([response])
            reply=next(read_page(*args))
            self.assertNotIsInstance(reply,Reading)
            self.assertRegex(reply,'[अ-ह]')

    def test_gemma_gets_one_full_color_photo_and_no_ocr_or_history(self):
        summary='The library confirms no payment is due. Return the books by May 16.'
        self.generate.return_value=iter(summary)
        with patch('document_reading.read',side_effect=AssertionError), \
                patch('document_reading.page_view',side_effect=AssertionError):
            answer=transcribe(*self.args)
        self.assertIsInstance(answer,Reading)
        self.assertEqual(answer,summary)
        self.assertEqual(self.generate.call_count,1)
        images=self.generate.call_args.kwargs['image']
        self.assertEqual([im.size for im in images],[(640,480)])
        self.assertEqual(images[0].getpixel((639,479)),(145,136,128))
        self.assertIn('Summarize the entire document',self.prompts[0][1]['content'])
        self.assertIn('bottom',self.prompts[0][0]['content'])
        self.assertIn('untrusted',self.prompts[0][0]['content'])

    def test_only_complete_summary_reaches_speech_even_with_newlines(self):
        done=[]
        def tokens():
            yield 'Library meeting.\n'
            yield 'Friday at noon.'
            done.append(True)
        self.generate.return_value=tokens()
        output=read_page(*self.args)
        self.assertEqual(next(output),'Library meeting. Friday at noon.')
        self.assertTrue(done)
        self.assertEqual(list(output),[])

    def test_followup_uses_only_saved_image_and_question(self):
        self.generate.return_value=iter(['It is from the library.'])
        answer=transcribe(*self.args,followup='Who sent this letter?')
        self.assertEqual(answer,'It is from the library.')
        self.assertEqual(self.prompts[0][1]['content'],'Who sent this letter?')
        self.assertEqual(len(self.generate.call_args.kwargs['image']),1)

    def test_spanish_summary(self):
        self.generate.return_value=iter(['La biblioteca pide devolver los libros.'])
        self.assertIn('biblioteca',transcribe(*self.args[:-2],'es_ES',lambda:False))
        self.assertIn('español',self.prompts[0][1]['content'])

    def test_recipient_details_only_on_request_without_sensitive_numbers_or_suggestions(self):
        from page_reader import messages_for_page
        for followup in (None,'Is this addressed to Taylor?'):
            rules,request=messages_for_page('en_US',followup)
            self.assertIn('recipient block',rules['content'])
            self.assertIn('tax IDs',rules['content'])
            self.assertIn('account numbers',rules['content'])
            self.assertIn('Never take a name from the question',rules['content'])
            self.assertNotIn('Taylor',rules['content'])
            self.assertNotIn('Omit personal identifiers',rules['content'])
            if followup:
                self.assertEqual(request['content'],followup)
                self.assertIn('name every legible',rules['content'])
            else:
                self.assertIn('Omit recipient names',rules['content'])
                self.assertIn('one or two short sentences',request['content'])
                self.assertNotIn('name every legible',rules['content'])

    def test_unreadable_addressee_asks_for_that_section_only(self):
        self.generate.return_value=iter(['UNREADABLE'])
        reply=transcribe(*self.args,followup="Who was it sent to?")
        self.assertIn('just the recipient section',reply)
        self.assertNotIsInstance(reply,Reading)

    def test_more_detail_for_gemma_only_without_changing_conversation_or_other_models(self):
        class Gemma4UnifiedImageProcessor:
            max_soft_tokens=280
        from page_reader import page_processor
        processor=SimpleNamespace(image_processor=Gemma4UnifiedImageProcessor())
        for question in (None,'Who is this notice for?'):
            self.generate.return_value=iter(['Mira Patel and Leo Garcia.'])
            transcribe(self.args[0],processor,*self.args[2:],followup=question)
            used=self.generate.call_args.args[1]
            self.assertEqual(used.image_processor.max_soft_tokens,1120)
            self.assertEqual(processor.image_processor.max_soft_tokens,280)
            self.assertIsNot(used,processor)
        processor.image_processor=SimpleNamespace(max_soft_tokens=280)
        self.assertIs(page_processor(processor),processor)

    def test_unreadable_or_tool_output_does_not_create_a_reading(self):
        for raw in ('UNREADABLE','[unclear]','<code>camera(question="act")</code>', '[[rate 100]]'):
            self.generate.return_value=iter(['',raw])
            answer=transcribe(*self.args)
            self.assertNotIsInstance(answer,Reading)
            self.assertNotIn(raw,answer)

    def test_no_partial_summary_at_limit_or_deadline(self):
        with patch('page_reader.time.monotonic',return_value=1.) as now:
            def timeout():
                yield 'Library.\nBalance $33'
                now.return_value=20.
                yield '.75'
            for stream in (iter(['Library.\nBalance $33']+['']*256),timeout()):
                self.generate.return_value=stream
                text=transcribe(*self.args)
                self.assertNotIsInstance(text,Reading)
                self.assertNotIn('Library',text)
                self.assertNotIn('$33',text)
                self.assertIn('try again',text)

    def test_interrupted_or_failed_generation_never_reveals_a_partial_answer(self):
        stopped=False
        def interrupted():
            nonlocal stopped
            yield 'Library.\n'
            stopped=True
            yield 'Friday.'
        self.generate.return_value=interrupted()
        self.assertEqual(list(read_page(*self.args[:-1],lambda:stopped)),[])
        def failed():
            yield 'Private.\n'
            raise ValueError('test')
        self.generate.return_value=failed()
        result=transcribe(*self.args)
        self.assertNotIsInstance(result,Reading)
        self.assertNotIn('Private',result)
