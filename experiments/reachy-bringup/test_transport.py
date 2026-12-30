"""Local transport checks; never connect to hardware, models, or cloud APIs."""
import asyncio
import io
import sys
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'vlm'))
import reachy_device as device


class WiredRouteTests(unittest.TestCase):
    def test_only_wired_host_candidates_are_forwarded(self):
        for address, kind in [('192.168.0.169', 'host'), ('10.77.0.1', 'relay'), ('104.30.1.1', 'srflx')]:
            value = asyncio.run(device.wired_candidate(f'candidate:1 1 udp 100 {address} 5000 typ {kind}'))
            self.assertIsNone(value)
        good = 'candidate:1 1 udp 100 10.77.0.1 5000 typ host'
        self.assertEqual(asyncio.run(device.wired_candidate(good)), good)

    def test_mdns_must_resolve_to_the_wired_address(self):
        candidate = 'candidate:1 1 udp 100 robot-browser.local 5000 typ host'
        with patch.object(device.socket, 'getaddrinfo', return_value=[(None, None, None, None, ('10.77.0.1', 0))]):
            self.assertIn('10.77.0.1', asyncio.run(device.wired_candidate(candidate)))
        with patch.object(device.socket, 'getaddrinfo', return_value=[(None, None, None, None, ('192.168.0.169', 0))]):
            self.assertIsNone(asyncio.run(device.wired_candidate(candidate)))


class SpeakerVolumeTests(unittest.TestCase):
    def test_settings_are_device_scoped_and_invalid_levels_never_reach_hardware(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        device.register(app)
        client = TestClient(app)
        levels = {'mac': 45, 'reachy': 75}
        def output(target, volume=None):
            if volume is not None:
                levels[target] = volume
            return levels[target]
        with patch.object(device, 'output_volume', side_effect=output) as change:
            prefix = '/api/companion/volume/'
            self.assertEqual(client.post(prefix+'reachy', json={'volume':0}).json()['volume'], 0)
            self.assertEqual(client.get(prefix+'mac').json()['volume'], 45)
            for invalid in (-1, 101, True, '50'):
                self.assertEqual(client.post(prefix+'mac', json={'volume':invalid}).status_code, 422)
            self.assertEqual(change.call_count, 2)
            change.side_effect = OSError()
            self.assertEqual(client.get(prefix+'mac').status_code, 503)


class FakeSynthesis:
    returncode = None
    def __init__(self, args, **kwargs):
        self.file = args[args.index('-o') + 1]
    def communicate(self, text, timeout):
        with wave.open(self.file, 'wb') as audio:
            audio.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            audio.writeframes(b'\0\0' * 160)
        self.returncode = 0
    def poll(self):
        return self.returncode
    def terminate(self):
        self.returncode = -15


class SpeechTests(unittest.TestCase):
    def test_robot_playback_failure_is_reported_and_temp_sound_deleted(self):
        calls = []
        def remote(path, *args, **kwargs):
            calls.append((path, kwargs.get('method')))
            if path.endswith('/play_sound'):
                raise OSError('robot disconnected')
            return {}
        with patch.object(device.subprocess, 'Popen', FakeSynthesis), patch.object(device, 'request', remote):
            speech = device.ReachySpeech('hello', 'test')
            speech.thread.join(3)
            self.assertEqual(speech.poll(), 1)
            self.assertTrue(any(method == 'DELETE' for path, method in calls))

    def test_antenna_activity_follows_voiced_intervals_and_cancellation(self):
        speech = object.__new__(device.ReachySpeech)
        speech._cancel = threading.Event()
        speech.play_started = None
        speech.voiced_bins = [True, False, True]
        self.assertFalse(speech.articulating())
        speech.play_started = 20.0
        with patch.object(device.time, 'monotonic', side_effect=[20.07, 20.21, 20.38, 20.55]):
            self.assertEqual([speech.articulating() for _ in range(4)], [True, False, True, False])
        speech._cancel.set()
        with patch.object(device.time, 'monotonic', return_value=20.07):
            self.assertFalse(speech.articulating())

    def test_interruption_stops_robot_before_returning(self):
        playing = threading.Event()
        calls = []
        def remote(path, *args, **kwargs):
            calls.append(path)
            if path.endswith('/play_sound'):
                playing.set()
            return {}
        with patch.object(device.subprocess, 'Popen', FakeSynthesis), patch.object(device, 'request', remote):
            speech = device.ReachySpeech('hello', 'test')
            self.assertTrue(playing.wait(3))
            speech.terminate()
            self.assertEqual(speech.poll(), -15)
            self.assertIn('/api/media/stop_sound', calls)
            self.assertFalse(speech.thread.is_alive())


if __name__ == '__main__':
    unittest.main()
