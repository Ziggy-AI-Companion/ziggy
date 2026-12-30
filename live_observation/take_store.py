"""Local test clips and timestamp evidence, independent of continuous monitoring."""
import json
import math
import secrets
import threading
import time
from pathlib import Path
from fastapi import HTTPException


class TakeStore:
    MAX_SECONDS = 180
    MAX_BYTES = 100 * 1024**2
    RESPONSE_SECONDS = 120

    def __init__(self, root, clock=time.time):
        self.root, self.clock = Path(root), clock
        self.lock = threading.RLock()
        self.takes = {}

    def get(self, key):
        with self.lock:
            if key not in self.takes:
                raise HTTPException(404, 'Unknown test')
            return self.takes[key]

    def persist(self, take):
        path = take['folder'] / 'metadata.json'
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps({k: v for k, v in take.items() if k != 'folder'}, indent=2))
        tmp.replace(path)

    def start(self, mime, device):
        ext = 'webm' if mime.startswith('video/webm') else 'mp4' if mime.startswith('video/mp4') else None
        if not ext:
            raise HTTPException(400, 'Unsupported video format')
        with self.lock:
            for t in self.takes.values():
                if t['status'] == 'recording' and self.clock()-t['started'] > self.MAX_SECONDS+15:
                    t.update(status='incomplete', ended=self.clock(), error='Recording expired or disconnected')
                    self.persist(t)
                if t['status'] == 'recording':
                    raise HTTPException(409, 'End the current test before starting another')
            key = secrets.token_hex(12)
            folder = self.root / (time.strftime('%Y%m%d-%H%M%S')+'-'+key[:6])
            folder.mkdir(parents=True, mode=0o700)
            t = dict(folder=folder, key=key, filename='camera.'+ext, mime=mime,
                     started=self.clock(), device=device, bytes=0, chunks=0, status='recording',
                     timing_until=self.clock()+self.MAX_SECONDS+self.RESPONSE_SECONDS,
                     label='unreviewed controlled simulation', split='development',
                     timing_note='Camera callbacks are browser observation times, not guaranteed sensor exposure times. Speech completion is a software receipt, not proof of acoustic audibility.')
            self.takes[key] = t
            self.persist(t)
            self.event('test_start', {'device': device}, [key])
            return dict(key=key, limit=self.MAX_SECONDS, response_seconds=self.RESPONSE_SECONDS)

    def chunk(self, key, index, data):
        if not data or len(data) > 2_500_000:
            raise HTTPException(413, 'Chunk size')
        with self.lock:
            t = self.get(key)
            if t['status'] != 'recording' or self.clock()-t['started'] > self.MAX_SECONDS+15 or t['bytes']+len(data) > self.MAX_BYTES:
                raise HTTPException(409, 'Test closed or recording limit reached')
            if index != t['chunks']:
                raise HTTPException(409, 'Chunk order mismatch')
            with (t['folder']/t['filename']).open('ab') as f:
                f.write(data)
            t['chunks'] += 1
            t['bytes'] += len(data)
            return {'bytes': t['bytes']}

    def client_events(self, key, events):
        if not isinstance(events, list) or len(events) > 250:
            raise HTTPException(400, 'At most 250 timing events per request')
        allowed = {'camera_frame', 'video_chunk', 'recorder_started', 'recorder_stopped'}
        with self.lock:
            t = self.get(key)
            if self.clock() > t['timing_until']:
                raise HTTPException(409, 'Timing window closed')
            clean = []
            for e in events:
                if not isinstance(e, dict) or e.get('kind') not in allowed:
                    raise HTTPException(400, 'Invalid timing event')
                fields = {k: e[k] for k in ['at', 'media_time', 'presented_frames', 'callback_ms',
                          'capture_ms', 'presentation_ms', 'expected_display_ms', 'index', 'bytes', 'timecode_ms'] if k in e}
                if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in fields.values()):
                    raise HTTPException(400, 'Timing fields must be finite numbers')
                clean.append({'kind': e['kind'], **fields})
            with (t['folder']/'camera-timestamps.jsonl').open('a') as f:
                for e in clean:
                    f.write(json.dumps(e)+'\n')
            return {'saved': len(clean)}

    def finish(self, key, body):
        with self.lock:
            t = self.get(key)
            if t['status'] == 'recording':
                t.update(status='saved' if t['bytes'] and not body.get('error') else 'incomplete',
                         ended=self.clock(), client_start=body.get('start'), client_end=body.get('end'),
                         error=str(body.get('error', ''))[:300], timing_until=self.clock()+self.RESPONSE_SECONDS)
                self.persist(t)
                self.event('test_end', {'client_start': t['client_start'], 'client_end': t['client_end']}, [key])
                if t['status'] == 'saved':
                    with (self.root/'catalog.jsonl').open('a') as f:
                        f.write(json.dumps(dict(id=t['folder'].name, video=t['folder'].name+'/'+t['filename'],
                                               label=t['label'], split='development', started=t['client_start'], ended=t['client_end']))+'\n')
            return dict(status=t['status'], folder=t['folder'].name,
                        video='/room-take/'+key+'/video', response_seconds=self.RESPONSE_SECONDS)

    def watching(self):
        with self.lock:
            return [k for k, t in self.takes.items() if self.clock() <= t['timing_until']]

    def event(self, kind, data, ids=None):
        # Recording failures must not break inference or the safety workflow.
        with self.lock:
            for key in ids if ids is not None else self.watching():
                t = self.takes.get(key)
                if not t:
                    continue
                try:
                    with (t['folder']/'timings.jsonl').open('a') as f:
                        f.write(json.dumps(dict(at=self.clock(), kind=kind, **data))+'\n')
                except (OSError, TypeError, ValueError):
                    t['timing_error'] = True

    def incidents(self, key, events):
        with self.lock:
            t = self.get(key)
            try:
                path = t['folder']/'incidents.json'
                content = json.dumps([e for e in events if e.get('at', 0) >= t['started']], indent=2)
                if not path.exists() or path.read_text() != content:
                    tmp = path.with_suffix('.tmp'); tmp.write_text(content); tmp.replace(path)
            except OSError:
                t['timing_error'] = True

    def status(self, key):
        with self.lock:
            t = self.get(key)
            return dict(status=t['status'], bytes=t['bytes'],
                        timing_seconds_left=max(0, round(t['timing_until']-self.clock())),
                        timing_error=t.get('timing_error', False))
