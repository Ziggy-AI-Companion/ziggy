"""Optional recording controls; inference and monitoring behavior remain unchanged."""
import json
import os
import threading
import time
import uuid
from pathlib import Path
from fastapi import Request
from fastapi.responses import HTMLResponse, FileResponse
import app as application
from app import app, ROOT, safety
from take_store import TakeStore

HERE = Path(__file__).resolve().parent
store = TakeStore(os.environ.get('VLM_TEST_RECORDINGS_DIR', str(HERE/'recordings')))

@app.get('/record-room')
def page():
    return HTMLResponse((ROOT/'index.html').read_text().replace('</head>', '<script defer src="/room-capture.js"></script></head>'))

@app.get('/room-capture.js')
def script():
    return FileResponse(HERE/'room-capture.js', media_type='application/javascript')

@app.post('/room-take')
def start(body: dict):
    return store.start(str(body.get('mime', '')), str(body.get('device', ''))[:150])

@app.post('/room-take/{key}/chunk/{index}')
async def chunk(key: str, index: int, request: Request):
    return store.chunk(key, index, await request.body())

@app.post('/room-take/{key}/events')
def client_events(key: str, body: dict):
    return store.client_events(key, body.get('events', []))

@app.post('/room-take/{key}/finish')
def finish(key: str, body: dict):
    return store.finish(key, body)

@app.get('/room-take/{key}/status')
def take_status(key: str):
    return store.status(key)

@app.get('/room-take/{key}/video')
def video(key: str):
    from fastapi import HTTPException
    take = store.get(key)
    if take['status'] != 'saved':
        raise HTTPException(409, 'Video incomplete')
    return FileResponse(take['folder']/take['filename'], media_type=take['mime'].split(';')[0])


def timed(original, role):
    def stream(selected, messages, images, tokens, logits_processors=None):
        ids = store.watching()
        common = dict(call_id=uuid.uuid4().hex, job=application.state.get('job'), role=role,
                      model=selected.get('repo'), image_count=len(images), max_tokens=tokens)
        store.event('model_start', common, ids)
        error = None
        try:
            yield from original(selected, messages, images, tokens, logits_processors)
        except BaseException as exc:
            error = type(exc).__name__
            raise
        finally:
            store.event('model_end', {**common, 'error_type': error}, ids)
    return stream

application.stream_tokens = timed(application.stream_tokens, 'observer_or_conversation')
# Direct physical-image review imports this function separately.
import physical_review
physical_review.stream_tokens = timed(physical_review.stream_tokens, 'physical_reasoner')

class TimingMiddleware:
    """Observe request metadata without intercepting or writing image/audio payloads."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        watched = {'/api/safety/review', '/api/safety/reply', '/api/safety/action',
                   '/api/transcribe', '/api/speak', '/api/stop-speech'}
        ids = store.watching()
        if scope['type'] != 'http' or scope.get('path') not in watched or not ids:
            return await self.app(scope, receive, send)
        common = dict(request_id=uuid.uuid4().hex, path=scope['path'])
        store.event('request_start', common, ids)
        body, response = bytearray(), bytearray()
        response_status = None

        async def observed_receive():
            message = await receive()
            if message['type'] == 'http.request':
                data = message.get('body', b'')
                if len(body)+len(data) <= 16*1024*1024:
                    body.extend(data)
                if not message.get('more_body'):
                    try:
                        parsed = json.loads(body)
                        fields = {k: parsed[k] for k in ['incident_id', 'action', 'announcement_id',
                                  'text', 'source', 'purpose', 'background', 'language'] if k in parsed}
                        if 'frames' in parsed:
                            fields['captured_at'] = [f.get('captured_at') for f in parsed['frames']]
                        store.event('request_received', {**common, **fields}, ids)
                    except (ValueError, TypeError, KeyError):
                        store.event('request_metadata_unavailable', common, ids)
            return message

        async def observed_send(message):
            nonlocal response_status
            if message['type'] == 'http.response.start':
                response_status = message['status']
            if message['type'] == 'http.response.body' and len(response) < 65536:
                response.extend(message.get('body', b''))
            await send(message)

        try:
            await self.app(scope, observed_receive, observed_send)
        finally:
            try:
                parsed = json.loads(response)
                fields = {k: parsed[k] for k in ['job', 'speech_id', 'voice', 'completed'] if k in parsed}
            except (ValueError, TypeError):
                fields = {}
            store.event('request_end', {**common, 'http_status': response_status, **fields}, ids)

app.add_middleware(TimingMiddleware)

def observe():
    previous = {}
    while True:
        ids = store.watching()
        if ids:
            with application.mu:
                state = {k: application.state.get(k) for k in ['phase', 'job', 'error']}
                state['transcript'] = (application.state.get('result') or {}).get('transcript')
            with application.speech_mu:
                state['speech_records'] = [dict(s) for s in application.speech_records]
            with safety.lock:
                state['incident'] = dict(safety.incident) if safety.incident else None
                events = [dict(e) for e in safety.events]
                state['last_review'] = safety.last_review
            for key in ids:
                if previous.get(key) != state:
                    store.event('app_state', state, [key])
                    previous[key] = state
                store.incidents(key, events)
        time.sleep(.25)

threading.Thread(target=observe, name='local-test-timings', daemon=True).start()
