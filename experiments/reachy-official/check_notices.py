"""Exercise playback and microphone forwarding in the installed official app, without hardware."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
import numpy as np
from reachy_mini_conversation_app.huggingface_realtime import HuggingFaceRealtimeHandler
from reachy_mini_conversation_app.tools.core_tools import ToolDependencies
from reachy_mini_conversation_app.prompts import get_session_greeting_prompt, get_session_instructions
from services import announce, wait_for_audio
from client import configure, GREETING


class Notices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        folder=self.work.name
        configure(folder,Path(sys.argv[1]))
        self.h=HuggingFaceRealtimeHandler(ToolDependencies(reachy_mini=MagicMock(),
             movement_manager=MagicMock(), instance_path=folder),instance_path=folder)
        self.h.connection=MagicMock()
        self.send=AsyncMock()
        self.h.connection.input_audio_buffer.append=self.send
        self.frame=(16000,np.zeros((1,512),dtype=np.int16))

    async def test_replies_during_and_after_each_notice(self):
        for i in range(4):
            event={'reminder':True} if i%2 else {'incident':'current'}
            current=lambda: event.get('incident')
            task=asyncio.create_task(announce(self.h,event,bytes(1024),current))
            _,data=await asyncio.wait_for(self.h.output_queue.get(),1)
            await self.h.receive(self.frame)
            self.h.playback_pending_frames-=1
            self.h.playback_frame_epochs.pop(id(data))
            self.assertTrue(await asyncio.wait_for(task,1))
            await self.h.receive(self.frame)
            self.assertEqual(self.send.await_count,(i+1)*2)
            self.assertFalse(self.h._finishing_speech)

    async def test_safety_preempts_a_reminder(self):
        incident=[None]
        reminder=asyncio.create_task(announce(self.h,{'reminder':True},bytes(1024),lambda:incident[0]))
        await asyncio.wait_for(self.h.output_queue.get(),1)
        incident[0]='urgent'
        self.assertFalse(await asyncio.wait_for(reminder,.3))
        await self.h.receive(self.frame)
        self.send.assert_awaited_once()

    async def test_greeting(self):
        self.assertIn(GREETING,get_session_greeting_prompt())
        prompt = get_session_instructions(self.work.name)
        self.assertIn('Ziggy',prompt)
        self.assertNotIn('Ask the user which language',prompt)
        self.assertIn('Only teach a language if asked',prompt)
        self.assertIn('everyday English',prompt)

    async def test_timeout_keeps_microphone_open(self):
        self.h.playback_pending_frames=1
        self.assertFalse(await wait_for_audio(self.h,.01))
        await self.h.receive(self.frame)
        self.send.assert_awaited_once()

    async def test_superseded_notice_cannot_play(self):
        self.assertFalse(await announce(self.h,{'incident':'old'},bytes(640),lambda:'new'))
        self.assertFalse(await announce(self.h,{'reminder':True},bytes(640),lambda:'new'))
        self.assertTrue(self.h.output_queue.empty())


if __name__=='__main__':
    unittest.main(argv=[sys.argv[0]])
