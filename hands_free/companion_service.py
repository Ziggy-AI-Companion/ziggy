"""One supervised, on-device Chromium session for the existing Reachy UI."""
import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path
import secrets
import time

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
START = (HERE / 'worker.js').read_text()
CHROME_ARGS = ['--autoplay-policy=no-user-gesture-required',
               '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
               '--disable-backgrounding-occluded-windows', '--disable-background-networking']


def running_state(device, safety, now):
    """Require actual analysis of current frames before reporting readiness."""
    if not device['monitoring'] or not device['head'] or not device['video']:
        return 'camera'
    if device['delivery']:
        return 'speaker'
    if device['listen'] and not device['audio']:
        return 'microphone'
    if device['fault'] or not safety['enabled'] or safety['health'] != 'active':
        return 'review'
    if not safety['last_review'] or now - safety['last_review'] > 15:
        return 'review'
    return 'ready'


class Supervisor:
    def __init__(self, application, state_dir, port):
        self.core = application
        self.base = f'http://127.0.0.1:{port}'
        self.pause_file = Path(state_dir) / 'paused'
        self.paused = self.pause_file.exists()
        self.changed = asyncio.Event()
        self.token = secrets.token_urlsafe()
        self.state = 'starting'
        self.device = {}
        self.failures = 0
        self.cycles = 0
        self.page = None

    def set_pause(self, value):
        if self.paused == value:
            return
        if value:
            self.pause_file.touch(mode=0o600)
        else:
            self.pause_file.unlink(missing_ok=True)
        self.paused = value
        self.changed.set()

    def snapshot(self):
        s = self.core.safety.snapshot()
        incident = s.get('incident') or {}
        with self.core.mu:
            model = bool(self.core.state.get('model'))
            speech_ready = self.core.state.get('asr_ready', False)
        state = self.state
        if state in ('ready', 'review') and self.device:
            state = running_state(self.device, s, time.time())
        if state == 'ready' and self.device['listen'] and not speech_ready:
            state = 'speech'
        with self.core.care.lock:
            last = max(self.core.care.deliveries.values(), key=lambda r: r['at'], default={})
            reminder = last.get('state')
        return dict(state=state, paused=self.paused, model=model, cycles=self.cycles,
                    reminder=reminder,
                    device=self.device, review=s['health'], alert=incident.get('state'),
                    age=round(max(0, time.time()-s['last_review'])) if s['last_review'] else None)

    async def launch(self, pw):
        return await pw.chromium.launch(channel='chrome', headless=True,
                                        chromium_sandbox=True, args=CHROME_ARGS)

    async def session(self):
        async with async_playwright() as pw:
            browser = await self.launch(pw)
            try:
                page = self.page = await browser.new_page(
                    extra_http_headers={'X-Ziggy-Worker': self.token})
                self.cycles += 1
                await page.goto(self.base + '/hands-free/session', timeout=15000)
                await page.wait_for_function(
                    """() => typeof Companion !== 'undefined' && ['ready','error'].includes(phase) &&
                       typeof $('roomRun')?.onclick === 'function'""", timeout=45000)
                self.state = 'connecting'
                await asyncio.wait_for(page.evaluate(START), timeout=110)
                stable_since = None
                fault_since = {}
                while True:
                    self.device = await asyncio.wait_for(page.evaluate('ziggyHealth()'), timeout=8)
                    s = self.core.safety.snapshot()
                    self.state = running_state(self.device, s, time.time())
                    now = time.monotonic()
                    if self.state == 'ready':
                        stable_since = stable_since or now
                        if now - stable_since >= 20:
                            self.failures = 0
                    else:
                        stable_since = None
                    incident = s.get('incident') or {}
                    in_checkin = incident.get('state') in ('checking', 'alert')
                    # Preserve a working video path during a check-in or brief voice dropout.
                    faults = {
                        'camera': (not self.device['video'] or not self.device['head'], 6),
                        'mic': (self.device['listen'] and not self.device['audio'] and not in_checkin, 20),
                        'review': ((self.device['fault'] or not s['enabled'] or
                                    s['health'] in ('review overdue', 'assessment failed')) and not in_checkin, 60)
                    }
                    if not self.device['monitoring']:
                        raise ConnectionError('Camera or head disconnected')
                    for key, (failed, limit) in faults.items():
                        if not failed:
                            fault_since.pop(key, None)
                        elif now - fault_since.setdefault(key, now) >= limit:
                            raise ConnectionError(key)
                    await asyncio.sleep(1)
            finally:
                self.state = 'stopping'
                if self.page:
                    with suppress(Exception):
                        await asyncio.wait_for(self.page.evaluate(
                            """async () => { if (typeof stopMonitoring === 'function')
                              await stopMonitoring(); }"""), 32)
                self.page = None
                self.device = {}
                with suppress(Exception):
                    await asyncio.wait_for(browser.close(), 10)

    async def run(self):
        while True:
            self.changed.clear()
            if self.paused:
                self.state = 'paused'
                await self.changed.wait()
                continue
            with self.core.mu:
                model, phase = self.core.state.get('model'), self.core.state['phase']
            if not model:
                self.state = 'loading' if phase == 'loading' else 'model_error'
                if phase == 'error':
                    try:
                        await asyncio.wait_for(self.changed.wait(), 30)
                    except TimeoutError:
                        with suppress(HTTPException):
                            self.core.load_model(self.core.LoadRequest(**self.core.default_roles()))
                else:
                    await asyncio.sleep(1)
                continue
            self.state = 'starting'
            runner = asyncio.create_task(self.session())
            control = asyncio.create_task(self.changed.wait())
            try:
                await asyncio.wait([runner, control], return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in (runner, control):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(runner, control, return_exceptions=True)
            if self.changed.is_set():
                continue
            self.state = 'retry'
            self.failures += 1
            # Log only the failure class. Browser exceptions can contain personal information.
            reason = type(runner.exception()).__name__ if not runner.cancelled() else 'Stopped'
            print('Automatic session interrupted:', reason, flush=True)
            with suppress(TimeoutError):
                await asyncio.wait_for(self.changed.wait(), min(60, 3 * 2**min(5, self.failures-1)))


def attach(core, worker):
    app = core.app
    app.state.hands_free = True
    app.state.hands_free_wake = secrets.token_hex(12)
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        async with original(app):
            task = asyncio.create_task(worker.run())
            try:
                yield
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app.router.lifespan_context = lifespan

    @app.get('/record-room')
    def panel():
        return FileResponse(HERE / 'panel.html')

    @app.get('/hands-free/panel.js')
    def controls():
        return FileResponse(HERE / 'panel.js', media_type='application/javascript')

    @app.get('/hands-free/guide.html')
    def guide():
        return FileResponse(HERE / 'guide.html')

    @app.get('/hands-free/checklist.js')
    def checklist():
        return FileResponse(HERE / 'checklist.js', media_type='application/javascript')

    @app.get('/hands-free/session')
    def session(request: Request):
        if not secrets.compare_digest(request.headers.get('x-ziggy-worker', ''), worker.token):
            raise HTTPException(403, 'Reserved for the automatic session')
        return FileResponse(core.ROOT / 'index.html')

    @app.get('/api/hands-free')
    def status():
        return worker.snapshot()

    @app.post('/api/hands-free/{command}')
    async def control(command: str, request: Request):
        if request.headers.get('origin') != str(request.base_url).rstrip('/') or request.headers.get('x-ziggy-control') != 'local':
            raise HTTPException(403, 'Use the local control panel')
        if command not in ('pause', 'resume'):
            raise HTTPException(400, 'Unknown command')
        if command == 'resume' and worker.paused:
            app.state.hands_free_wake = secrets.token_hex(12)
        worker.set_pause(command == 'pause')
        return worker.snapshot()

    return app
