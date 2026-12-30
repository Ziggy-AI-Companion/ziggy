"""Local Reachy media, bounded motion, sensors and audio output for Ziggy."""
import asyncio
from array import array
import json
import logging
import math
import re
import os
import socket
import statistics
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid
import wave
from pathlib import Path
from typing import Literal

import anyio
from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from reachy_posture import AntennaPositionUnconfirmed, MonitoringHead, SpeakerYawDrift, gravity, tilt_degrees

HOST = os.environ.get('ZIGGY_REACHY_HOST', '')
BASE = f'http://{HOST}:8000'
LOCAL_IP = os.environ.get('ZIGGY_ETHERNET_IP', '10.77.0.1')


async def wired_candidate(candidate):
    fields = candidate.split()
    if len(fields) < 8 or fields[7] != 'host':
        return None
    address = fields[4]
    if address.endswith('.local'):
        try:
            entries = await asyncio.wait_for(asyncio.to_thread(socket.getaddrinfo, address, None, socket.AF_INET), 3)
            if LOCAL_IP not in {entry[4][0] for entry in entries}:
                return None
        except (OSError, asyncio.TimeoutError):
            return None
        fields[4] = LOCAL_IP
    elif address != LOCAL_IP:
        return None
    return ' '.join(fields)


def request(path, body=None, method=None, headers=None, *, timeout=5):
    if not HOST:
        raise RuntimeError('Reachy is not configured')
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    h = {'Content-Type': 'application/json'} if isinstance(body, dict) else {}
    h.update(headers or {})
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def mac_speaker_id():
    devices = subprocess.check_output(['/usr/bin/say','-a','?'], text=True, timeout=4)
    found = re.search(r'^\s*(\d+)\s+Mac Studio Speakers\s*$', devices, re.M)
    if not found:
        raise ValueError('The built-in Mac Studio speaker is unavailable.')
    return found[1]


class OutputLevel(BaseModel):
    volume: int = Field(strict=True, ge=0, le=100)


from native_voice.volume import ReplyVolume


def _current_level():
    level = request('/api/volume/current', timeout=.22)['volume']
    if type(level) not in (float, int) or not 0 <= level <= 100:
        raise ValueError('Invalid speaker level')
    return round(level)


reply_volume = ReplyVolume(_current_level, lambda level: request('/api/volume/set', {'volume':level}, timeout=.25))


def output_volume(output, percent=None):
    if output == 'mac':
        from mac_volume import volume
        return volume(mac_speaker_id(), percent)
    if percent is not None:
        request('/api/volume/set', {'volume':percent})
    value = request('/api/volume/current')['volume']
    if isinstance(value, bool) or not isinstance(value, (int,float)) or not 0 <= value <= 100:
        raise ValueError('Reachy returned an invalid speaker level.')
    return round(value)


def heard_bearing(samples):
    angles = [r['angle'] for r in samples if r and r.get('speech_detected') and
              isinstance(r.get('angle'), (int,float)) and 0 <= r['angle'] <= math.pi]
    if len(angles)<2:return None
    mid=statistics.median(angles)
    stable=[a for a in angles if abs(a-mid)<=math.radians(15)]
    if len(stable)<2:return None
    return round(90-math.degrees(statistics.median(stable)),1)


def heard_direction(samples):
    angle=heard_bearing(samples)
    return None if angle is None else 'left' if angle>18 else 'right' if angle< -18 else 'front'


def register(app, safety_active=lambda:False, preferences=lambda:None, on_monitor_close=None, speech_active=lambda _:False):
    app.state.reachy_monitor_id = None
    volume_locks = {output:threading.Lock() for output in ('mac','reachy')}

    def device_volume(output, percent=None):
        try:
            with volume_locks[output]:
                if output == 'reachy':
                    return {'volume': reply_volume.slider(percent, lambda p: output_volume(output, p))}
                return {'volume':output_volume(output, percent)}
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            raise HTTPException(503, f'Cannot access the {"Reachy" if output=="reachy" else "Mac Studio"} speaker volume.') from exc

    @app.get('/api/companion/volume/{output}')
    def get_volume(output: Literal['reachy','mac']):
        return device_volume(output)

    @app.post('/api/companion/volume/{output}')
    def set_volume(output: Literal['reachy','mac'], body: OutputLevel):
        return device_volume(output, body.volume)
    @app.get('/reachy.js')
    def script():
        return FileResponse(Path(__file__).with_name('reachy.js'), media_type='application/javascript')

    @app.get('/api/reachy/config')
    def config():
        data = os.environ.get('ZIGGY_DATA_DIR')
        return {'enabled': bool(HOST), 'host': HOST, 'transport': 'local Ethernet',
                'isolated_data': bool(data and Path(data).resolve() != Path(__file__).with_name('data').resolve())}

    @app.get('/api/reachy/calibration')
    def camera_calibration():
        if not HOST:
            return None
        try:
            spec = request('/api/camera/specs')
            # Pollen's camera-utility calibration uses the full 3840 x 2592 sensor.
            width, height = 3840, 2592
            zoom = float(spec['default_resolution'].get('crop_factor', 1))
            matrix = spec['K']
            if len(matrix) == 9:
                matrix = [matrix[i:i+3] for i in (0, 3, 6)]
            values = dict(fx=matrix[0][0]*zoom/width, fy=matrix[1][1]*zoom/height,
                          cx=matrix[0][2]/width, cy=matrix[1][2]/height)
            if all(math.isfinite(x) and x > 0 for x in values.values()) and max(values['cx'],values['cy']) < 1:
                return values
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
        return None

    @app.get('/api/reachy/status')
    def status():
        try:
            return request('/api/daemon/status')
        except Exception as exc:
            raise HTTPException(503, 'Reachy is unavailable; check power and Ethernet') from exc

    def local_origin(ws):
        port = os.environ.get('VLM_PORT', '8767')
        return HOST and ws.headers.get('origin') in (f'http://127.0.0.1:{port}', f'http://localhost:{port}')

    @app.get('/api/reachy/direction')
    async def direction():
        if not HOST:return {'view':None}
        samples=[]
        try:
            for n in range(4):
                if n:await asyncio.sleep(.08)
                samples.append(await asyncio.to_thread(request,'/api/state/doa'))
        except (OSError, ValueError):
            return {'view':None}
        return {'view':heard_direction(samples), 'offset':heard_bearing(samples), 'at':time.time()}

    head = MonitoringHead(request)
    head_lock = asyncio.Lock()
    recovery = None

    async def move_head(method, *args):
        # A browser can disconnect while the worker is still moving a motor.
        # Keep the head lock until that move, and the subsequent rest, have finished.
        with anyio.CancelScope(shield=True):
            return await anyio.to_thread.run_sync(method, *args)

    async def rest_when_reconnected():
        # The web tab may already be gone when the Ethernet link comes back.
        while head.owns_motors:
            await asyncio.sleep(5)
            async with head_lock:
                try:
                    await move_head(head.rest)
                    return
                except OSError:
                    continue
                except RuntimeError as exc:
                    logging.getLogger(__name__).warning('Head rest needs attention: %s', exc)
                    return

    @app.websocket('/api/reachy/monitor-head')
    async def monitor_head(ws: WebSocket):
        nonlocal recovery
        if not local_origin(ws):
            await ws.close(code=1008)
            return
        await ws.accept()
        if head_lock.locked():
            await ws.send_json({'error': 'Another monitoring session is controlling the head.'})
            await ws.close()
            return
        async with head_lock:
            monitor_id = ws.query_params.get('monitor_id')
            owns_monitor = False
            error = None
            connected = True
            try:
                # Recover a previous session whose Ethernet link failed during shutdown.
                if head.owns_motors:
                    await move_head(head.rest)
                await move_head(head.raise_head)
                if monitor_id:
                    app.state.reachy_monitor_id = monitor_id
                    owns_monitor = True
                async def imu_vector():
                    try:return gravity(await asyncio.to_thread(request, '/api/state/imu'))
                    except (OSError, ValueError):return None

                baseline = await imu_vector()
                tilt_samples = 0
                warned = False
                follow_deadline = front_due = front_hold = page_until = 0
                gestures_paused = False
                async def return_to_front():
                    nonlocal front_hold, front_due
                    await ws.send_json({'event':'follow_centering'})
                    await move_head(head.center_after_follow)
                    front_hold = time.monotonic() + 1.2
                    front_due = 0
                    await ws.send_json({'event':'follow_centered'})

                await ws.send_json({'state': 'upright', 'imu':baseline is not None})
                while True:
                    now=time.monotonic()
                    # During a short document capture, keep the actual pose. The browser
                    # also pauses tracking, but the independent recenter timer runs here.
                    if safety_active():
                        page_until = 0
                    if head.follow_yaw is not None and (safety_active() or
                            (now >= page_until and now >= min(follow_deadline,front_due))):
                        await return_to_front()
                    try:
                        command = await asyncio.wait_for(ws.receive_text(), timeout=.45 if head.follow_yaw is not None else 4)
                    except asyncio.TimeoutError:
                        try:
                            await asyncio.to_thread(head.check)
                        except SpeakerYawDrift:
                            await return_to_front()
                        delta = tilt_degrees(baseline, await imu_vector())
                        tilt_samples = tilt_samples+1 if delta is not None and delta>10 else 0
                        if tilt_samples>=2 and not warned:
                            warned=True
                            await ws.send_json({'event':'setup_changed', 'tilt':round(delta,1)})
                        continue
                    if command == 'stop':
                        break
                    if command == 'seen':
                        continue
                    if command in ('page_hold','page_release'):
                        if command == 'page_hold' and safety_active():
                            page_until = 0
                            await ws.send_json({'event':'declined','detail':'Safety check-in in progress.'})
                            continue
                        # Expiry covers lost tabs. A new hold is requested for each burst.
                        page_until = time.monotonic() + 5 if command == 'page_hold' else 0
                        await ws.send_json({'event':'done'})
                        continue
                    if time.monotonic() < page_until and not safety_active() and command != 'stop':
                        await ws.send_json({'event':'declined','detail':'Holding still to read.'})
                        continue
                    follow=re.fullmatch(r'follow/(-?\d{1,2})(?:/(-?\d{1,2}))?/(room|fixed)',command)
                    if follow or command=='follow_center':
                        if command=='follow_center':
                            if head.follow_yaw is not None:await move_head(head.center_after_follow)
                            front_due=0
                            await ws.send_json({'event':'done','view':'front'})
                            continue
                        prefs=preferences()
                        if not prefs or not (prefs.face_speaker or getattr(prefs,'walk_follow',False)) or safety_active() or time.monotonic()<front_hold:
                            await ws.send_json({'event':'declined','detail':'Speaker following paused.'})
                            continue
                        fixed=follow[3]=='fixed'
                        try:
                            yaw=await move_head(head.follow,int(follow[1]),27 if fixed else 18,int(follow[2] or 0))
                        except SpeakerYawDrift:
                            await return_to_front()
                            await ws.send_json({'event':'declined','detail':'Speaker following paused.','view':'front'})
                            continue
                        except ValueError:
                            await move_head(head.center_after_follow)
                            await ws.send_json({'event':'declined','detail':'Returning to the room view.','view':'front'})
                            front_due=0
                            continue
                        now=time.monotonic()
                        follow_deadline=now+3
                        if not front_due:front_due=now+(12 if fixed else 4)
                        pitch=round(math.degrees(head.follow_pitch),2)
                        view='left' if yaw>4 else 'right' if yaw< -4 else 'speaker' if abs(pitch)>3 else 'front'
                        await ws.send_json({'event':'done','view':view,'yaw':yaw,'pitch':pitch})
                        continue
                    beat = re.fullmatch(r'speech_beat/([0-9a-f]{24})/(left|right)',command)
                    if beat:
                        prefs=preferences()
                        if gestures_paused or safety_active() or not prefs or not prefs.gestures or not speech_active(beat[1]):
                            await ws.send_json({'event':'declined','detail':'Speech has paused.'})
                            continue
                        try:
                            await move_head(head.antenna_cue,beat[2])
                            await ws.send_json({'event':'done'})
                        except (AntennaPositionUnconfirmed,SpeakerYawDrift) as exc:
                            await ws.send_json({'event':'declined','detail':str(exc)})
                        continue
                    if command in ('listen_cue','reply_cue','happy_cue'):
                        prefs = preferences()
                        if gestures_paused or not prefs or not prefs.gestures or safety_active():
                            await ws.send_json({'event':'declined','detail':'Gesture deferred.'})
                            continue
                        try:
                            await move_head(head.expression, command=='listen_cue', command=='happy_cue', safety_active)
                            await ws.send_json({'event':'done'})
                        except SpeakerYawDrift:
                            await return_to_front()
                            gestures_paused = True
                            await ws.send_json({'event':'declined','detail':'Head recentered. Gestures paused for this session.',
                                                'view':'front','gestures_paused':True})
                        except ValueError:
                            await ws.send_json({'event':'declined','detail':'Gesture deferred.'})
                        continue
                    if head.follow_yaw is not None and command!='cue':
                        await move_head(head.center_after_follow)
                        front_due=0
                    if command == 'recheck':
                        try:
                            await asyncio.to_thread(head.check)
                        except SpeakerYawDrift:
                            await return_to_front()
                        baseline = await imu_vector()
                        warned=False
                        tilt_samples=0
                        await ws.send_json({'event':'done', 'imu':baseline is not None})
                        continue
                    floor_target = re.fullmatch(r'floor/(-?\d{1,2})',command)
                    floor_yaw = None
                    if floor_target:
                        floor_yaw = int(floor_target[1])
                        if abs(floor_yaw)>22 or not safety_active():
                            await ws.send_json({'event':'declined','detail':'No active fall view.'})
                            continue
                        command = 'floor'
                    if command not in ('left','right','table','floor','cue','nod','speaker_left','speaker_right','place_left','place_right'):
                        raise ValueError('Unknown monitoring posture command.')
                    prefs = preferences()
                    allowed = (prefs is not None and
                               ((command in ('left','right','table') and prefs.scan) or command in ('floor','place_left','place_right') or
                                (command in ('cue','nod') and prefs.gestures) or
                                (command.startswith('speaker_') and prefs.face_speaker)))
                    if not allowed or (safety_active() and command!='floor'):
                        await ws.send_json({'event':'declined','detail':'Movement deferred.'})
                        continue
                    if command=='cue':
                        try:
                            await move_head(head.antenna_cue)
                        except AntennaPositionUnconfirmed as exc:
                            try:
                                await asyncio.to_thread(head.check)
                            except SpeakerYawDrift:
                                await return_to_front()
                            await ws.send_json({'event':'declined','detail':str(exc)})
                        else:
                            await ws.send_json({'event':'done'})
                        continue
                    error_note=None
                    stopping=False
                    try:
                        view='floor' if command=='table' else command.removeprefix('speaker_').removeprefix('place_')
                        interrupt = (lambda: not safety_active()) if floor_yaw is not None else (lambda: command!='floor' and safety_active())
                        angles=await move_head(head.glance,view,interrupt,*(() if floor_yaw is None else (floor_yaw,)))
                        if not safety_active() or command=='floor':
                            await ws.send_json({'event':'at_view','view':view,**angles})
                            # A lost capture client can hold the off-center view for at most one second.
                            try:
                                stopping=(await asyncio.wait_for(ws.receive_text(),1.0))=='stop'
                            except asyncio.TimeoutError:pass
                        else:error_note='Safety check-in took priority.'
                    except (ValueError, InterruptedError) as exc:
                        error_note=str(exc)
                    if stopping:break
                    await move_head(head.center)
                    await ws.send_json({'event':'declined','detail':error_note} if error_note else {'event':'done'})
            except WebSocketDisconnect:
                connected = False
            except Exception as exc:
                error = str(exc)
            finally:
                if owns_monitor:
                    app.state.reachy_monitor_id = None
                    if on_monitor_close:
                        on_monitor_close()
                try:
                    await move_head(head.rest)
                except Exception as exc:
                    error = f'Reachy could not confirm rest: {exc}'
                    logging.getLogger(__name__).warning('%s', error)
                    if isinstance(exc, OSError) and head.owns_motors and (recovery is None or recovery.done()):
                        recovery = asyncio.create_task(rest_when_reconnected())
                if connected:
                    try:
                        await ws.send_json({'error': error} if error else {'state': 'resting'})
                        await ws.close()
                    except (RuntimeError, OSError, WebSocketDisconnect):
                        pass

    @app.websocket('/api/reachy/signaling')
    async def signaling(ws: WebSocket):
        if not local_origin(ws):
            await ws.close(code=1008)
            return
        await ws.accept()
        tasks = []
        try:
            from websockets.asyncio.client import connect
            async with connect(f'ws://{HOST}:8443', proxy=None, open_timeout=5, max_size=1024*1024) as remote:
                async def outbound():
                    while True:
                        text = await ws.receive_text()
                        if len(text) > 262144:
                            raise ValueError('Oversize signaling message')
                        message = json.loads(text)
                        if message.get('ice'):
                            candidate = await wired_candidate(message['ice'].get('candidate', ''))
                            if candidate is None:
                                continue
                            message['ice']['candidate'] = candidate
                        if message.get('sdp'):
                            lines = []
                            for line in message['sdp']['sdp'].split('\r\n'):
                                if line.startswith('a=candidate:'):
                                    candidate = await wired_candidate(line[2:])
                                    if candidate is None:
                                        continue
                                    line = 'a=' + candidate
                                lines.append(line)
                            message['sdp']['sdp'] = '\r\n'.join(lines)
                        text = json.dumps(message)
                        await remote.send(text)
                async def inbound():
                    async for text in remote:
                        await ws.send_text(text)
                tasks = [asyncio.create_task(outbound()), asyncio.create_task(inbound())]
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
        except Exception:
            pass
        finally:
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            try:
                await ws.close()
            except Exception:
                pass


class ReachySpeech:
    """Popen-compatible local synthesis and robot playback with cancellation.

    Completion is estimated from WAV duration; the robot API provides no
    physical speaker-completion acknowledgement. Errors never report success.
    Temporary audio is deleted on both devices after playback/interruption.
    """
    def __init__(self, text, voice, *, expressive=None):
        self.expressive=expressive
        self.rendered_voice=None
        self._cancel = threading.Event()
        self._code = None
        self._process = None
        self._lock = threading.Lock()
        self._name = 'ziggy-' + uuid.uuid4().hex + '.wav'
        self._uploaded = False
        self.quiet_since = None
        self.play_started = None
        self.voiced_bins = []
        self.playback_features = []
        # Local reference to Ziggy's own speech. Never holds microphone audio.
        self.playback_pcm = []
        self.error = None
        self.thread = threading.Thread(target=self._run, args=(text, voice), daemon=True)
        self.thread.start()

    def _run(self, text, voice):
        try:
            with tempfile.TemporaryDirectory(prefix='ziggy-speech-') as directory:
                file = Path(directory) / self._name
                rendered = False
                if self.expressive:
                    from native_voice.speech import dialogue
                    language = 'spanish' if self.expressive == 'es_ES' else 'english'
                    rendered = dialogue.synthesize(text, language, file, self._cancel)
                    if self._cancel.is_set():
                        return
                if not rendered:
                    with self._lock:
                        if self._cancel.is_set():
                            return
                        self._process = subprocess.Popen(['/usr/bin/say', '-v', voice, '-o', str(file),
                            '--data-format=LEI16@16000'], stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    self._process.communicate(text.encode(), timeout=90)
                    if self._process.returncode:
                        raise RuntimeError('Speech synthesis failed')
                self.rendered_voice = 'Qwen3-TTS · Serena' if rendered else voice
                with wave.open(str(file), 'rb') as audio:
                    duration = audio.getnframes() / audio.getframerate()
                    while block := audio.readframes(max(1,round(audio.getframerate()*.15))):
                        samples = array('h', block)
                        self.voiced_bins.append(sum(map(abs,samples))/max(1,len(samples)) >= 120)
                    pcm = None
                    if audio.getframerate() == 16000 and audio.getnchannels() == 1 and audio.getsampwidth() == 2:
                        import numpy as np
                        from playback_filter import spectrum
                        audio.rewind()
                        data = np.frombuffer(audio.readframes(16000*60), dtype='<i2')
                        pcm = data.astype(np.float32) / 32768
                        self.playback_features.append(spectrum(pcm))
                boundary = uuid.uuid4().hex
                data = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{self._name}"\r\n'
                        'Content-Type: audio/wav\r\n\r\n').encode() + file.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
                with self._lock:
                    if self._cancel.is_set():
                        return
                    request('/api/media/sounds/upload', data, headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
                    self._uploaded = True
                    if self._cancel.is_set():
                        return
                    request('/api/media/play_sound', {'file': self._name})
                    self.play_started = time.monotonic()
                    if pcm is not None:
                        self.playback_pcm.append(pcm)
                self._cancel.wait(duration + .4)
                self._code = -15 if self._cancel.is_set() else 0
        except Exception as exc:
            self.error = str(exc)
            self._code = -15 if self._cancel.is_set() else 1
        finally:
            reply_volume.restore(self)
            if self._uploaded:
                try:
                    request('/api/media/sounds/' + self._name, method='DELETE')
                except Exception:
                    pass
            if self._code is None:
                self._code = -15

    def articulating(self):
        if self.play_started is None or self._cancel.is_set():
            return False
        i = int((time.monotonic()-self.play_started)/.15)
        return 0 <= i < len(self.voiced_bins) and self.voiced_bins[i]

    def poll(self):
        return self._code

    def terminate(self):
        self._cancel.set()
        with self._lock:
            if self._process and self._process.poll() is None:
                self._process.terminate()
            if self._uploaded:
                # Do not start a replacement utterance until the old one stops.
                request('/api/media/stop_sound', {})
                if self.playback_pcm:
                    end = int((time.monotonic() - self.play_started + .08) * 16000)
                    self.playback_pcm[0] = self.playback_pcm[0][:end]
                    self.playback_features[0] = self.playback_features[0][:end//320]
        reply_volume.restore(self)
        self.thread.join(timeout=6)
        if self.thread.is_alive():
            raise RuntimeError('Reachy speech did not stop')
        self._code = -15
