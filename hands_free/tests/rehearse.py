"""Offline only. Run using a *staged* copy and a temporary, private output directory."""
import asyncio
import json
import os
from pathlib import Path
import socket
import sys
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
SCRATCH = Path(sys.argv[1]).resolve()
KIT = Path(sys.prefix).parents[1]
assert (KIT / 'hands_free/start.py').exists()
assert not (KIT / 'vlm/data/care-profile.json').exists()
sys.path.insert(0, str(KIT / 'hands_free'))
import start

# No inherited credentials. Refuse outbound sockets in the entire Python process.
def restrict(event, args):
    if event=='socket.connect' and isinstance(args[1],tuple) and args[1][0] not in ('127.0.0.1','::1'):
        raise RuntimeError('External connection blocked in test')
    if event=='subprocess.Popen' and Path(str(args[0])).name in ('say','afplay','osascript'):
        raise RuntimeError('Speaker access blocked in test')
sys.addaudithook(restrict)
start.configure()
listener=socket.socket()
listener.bind(('127.0.0.1',0))
port=listener.getsockname()[1]
os.environ.update(ZIGGY_REACHY_HOST='127.0.0.1', ZIGGY_ETHERNET_IP='127.0.0.1',
                  ZIGGY_DATA_DIR=str(SCRATCH/'testdata'), VLM_PORT=str(port))
import uvicorn
import app
import companion_service as service
from playwright.async_api import async_playwright
from mlx import core as mx
assert app.reachy_device.HOST=='127.0.0.1' and app.DATA.is_relative_to(SCRATCH)
assert mx.metal.is_available() and mx.sum(mx.array([1,2])).item()==3
assert app.default_roles()['vision']==app.default_roles()['conversation']=='gemma12'
assert not app.cloud.status()['enabled']
print('PASS  isolated data, offline Gemma default, Metal tensor',flush=True)

# Exercise real readiness, routing and speech accounting, with no device output.
greetings=[]
class SilentSpeaker:
    def __init__(self, text, voice):
        assert text==app.READY_GREETING and voice=='Samantha'
        assert app.state['asr_ready'] and app.state['models']['vision'] and app.state['models']['conversation']
        assert app.safety.snapshot()['health']=='active'
        greetings.append(text)
        self.thread=SimpleNamespace(join=lambda:None)
        self.play_started=time.monotonic()

    def poll(self):
        return 0

app.voices=lambda:[dict(name='Samantha',locale='en_US')]
app.reachy_device.ReachySpeech=SilentSpeaker


class Fixture(service.Supervisor):
    async def launch(self,pw):
        browser=await pw.chromium.launch(channel='chrome',headless=True,chromium_sandbox=True,
            args=[*service.CHROME_ARGS,'--use-fake-device-for-media-stream','--mute-audio'])
        make_page=browser.new_page
        async def page(**kw):
            p=await make_page(**kw)
            if self.cycles==0:
                await p.add_init_script('window.latePower=true;')
            await p.add_init_script(path=HERE/'room.js')
            p.on('pageerror',lambda e:print('JS error',str(e)[:200],flush=True))
            async def intercept(route):
                req=route.request
                if not req.url.startswith(self.base+'/'):
                    return await route.abort()
                path=urlsplit(req.url).path
                if path=='/api/voices':return await route.fulfill(json=[])
                if path.startswith(('/api/companion/volume/','/api/companion/person-targets')):
                    return await route.fulfill(json={'volume':0,'targets':[]})
                if path.startswith('/api/reachy/') and path not in ('/api/reachy/config','/api/reachy/ready'):
                    return await route.fulfill(json=None,body='null',content_type='application/json')
                if path in ('/api/speak','/api/stop-speech'):
                    return await route.fulfill(json={'speech_id':'fixture','voice':'muted'})
                return await route.continue_()
            await p.route('**/*',intercept)
            return p
        browser.new_page=page
        return browser


async def main():
    agent=Fixture(app,SCRATCH,port)
    app.app.state.reachy_monitor_id='fixture'
    s=uvicorn.Server(uvicorn.Config(service.attach(app,agent),host='127.0.0.1',port=port,
                     access_log=False,log_level='warning',timeout_graceful_shutdown=3))
    server=asyncio.create_task(s.serve(sockets=[listener]))
    async def wait(name, condition, seconds=65):
        t=time.monotonic()
        while time.monotonic()-t < seconds:
            if condition():
                print('PASS ',name,round(time.monotonic()-t,1),'seconds',flush=True)
                return
            if server.done():await server
            await asyncio.sleep(.4)
        print(agent.snapshot(),str(app.state.get('error'))[:200],flush=True)
        if agent.page:
            print(await agent.page.evaluate('''() => [$('monitorStatus')?.innerText,$('chatStatus')?.innerText,$('message')?.innerText]'''),flush=True)
        raise TimeoutError(name)
    try:
        await wait('local server',lambda:s.started)
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(channel='chrome',headless=True,chromium_sandbox=True,
                args=['--mute-audio','--use-fake-device-for-media-stream','--disable-background-networking'])
            p=await browser.new_page()
            await p.goto(agent.base+'/')
            assert p.url.endswith('/record-room')
            assert (await p.request.get(agent.base+'/hands-free/session')).status==403
            assert (await p.request.post(agent.base+'/api/hands-free/resume')).status==403
            print('PASS  panel, worker isolation, missing origin rejected',flush=True)
            await wait('real Gemma review of generated frames and silent microphone',
                lambda:agent.device.get('audio') and agent.device.get('video') and app.safety.last_review is not None,110)
            await wait('ready status after a current review',lambda:agent.snapshot()['state']=='ready',30)
            await wait('one greeting after model load and live media',lambda:len(greetings)==1,15)
            await p.locator('#state.good').wait_for(timeout=12000)
            assert agent.cycles==2
            print('PASS  late power recovered without a second controller',flush=True)
            checklist=await browser.new_page()
            await checklist.goto(agent.base+'/hands-free/guide.html')
            assert await checklist.locator('.step select').count()==10
            await checklist.locator('#step-0').select_option('pass')
            await checklist.reload()
            assert await checklist.locator('#step-0').input_value()=='pass'
            await checklist.locator('#letter').click()
            assert await checklist.locator('#notice').is_visible()
            await checklist.close()
            print('PASS  ten checks, saved result and sample letter',flush=True)
            await p.locator('#schedule summary').click()
            await p.locator('#reminders').fill('Test chime | 00:01')
            await p.locator('#save').click()
            await p.locator('#saved').get_by_text('Saved on this Mac.').wait_for(timeout=9000)
            assert app.care.profile.reminders[0].label=='Test chime'
            print('PASS  test schedule saved to isolated profile',flush=True)
            await p.locator('#schedule summary').click()
            await p.set_viewport_size({'width': 810,'height': 870})
            await p.screenshot(path=SCRATCH/'panel.png',full_page=True)
            await p.set_viewport_size({'width': 375,'height': 812})
            assert await p.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            print('PASS  mobile layout',flush=True)
            await agent.page.evaluate("window.audioFixture=false")
            await wait('missing audio detected',lambda:agent.state=='microphone',13)
            await agent.page.evaluate("window.audioFixture=true")
            await wait('incoming audio recovered',lambda:agent.device.get('audio'),12)
            assert len(greetings)==1
            await agent.page.evaluate("stream.getVideoTracks()[0].dispatchEvent(new Event('ended'))")
            await wait('dropped video restarts monitoring',lambda:agent.cycles==3 and agent.device.get('video'))
            await agent.page.context.browser.close()
            await wait('closed browser restarts',lambda:agent.cycles==4 and agent.device.get('audio'))
            await wait('fresh review after reconnect',lambda:agent.snapshot()['state']=='ready',45)
            # Evaluate directly. The worker page disallows string evaluation
            # inside a polling script under its normal security policy.
            for _ in range(60):
                if await agent.page.evaluate('() => monitor.wake===null'):
                    break
                await asyncio.sleep(.25)
            else:
                raise TimeoutError('No readiness decision on reconnect')
            assert len(greetings)==1
            print('PASS  no repeat greeting after audio or browser recovery',flush=True)
            await p.get_by_role('button',name='Pause Ziggy').click()
            await wait('user pause releases camera',lambda:agent.state=='paused' and agent.page is None)
            assert service.Supervisor(app,SCRATCH,port).paused
            print('PASS  pause persists for next startup',flush=True)
            await p.get_by_role('button',name='Resume Ziggy').click()
            await wait('resume after pause',lambda:agent.cycles==5 and agent.device.get('video'))
            await wait('new greeting after intentional resume',lambda:len(greetings)==2,45)
            assert not agent.pause_file.exists()
            await browser.close()
    finally:
        s.should_exit=True
        await asyncio.wait_for(server,45)
        listener.close()
    print('PASS  clean shutdown',flush=True)

asyncio.run(main())
