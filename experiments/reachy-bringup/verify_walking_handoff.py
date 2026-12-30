"""Exercise the physical Reachy using fixture inputs in an isolated app with muted output."""
import argparse
import base64
import io
import json
import math
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright


def fetch(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    with urlopen(Request(url,data=data,headers={'Content-Type':'application/json'}),timeout=15) as response:
        return json.load(response)


def fictional_letter():
    page=Image.new('RGB',(1050,800),'white')
    pen=ImageDraw.Draw(page)
    font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',42)
    for line,text in enumerate(['IRS Notice','Sample letter for testing','Respond by June 15.']):
        pen.text((140,180+line*90),text,fill='black',font=font)
    data=io.BytesIO();page.save(data,format='JPEG')
    return 'data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()


def run(url, output):
    if urlsplit(url).hostname not in ('127.0.0.1','localhost'):
        raise ValueError('Use an isolated loopback companion.')
    def api(path,body=None):return fetch(url+'/api/'+path,body)
    config=api('reachy/config')
    if not config['enabled'] or not config['isolated_data'] or api('safety')['enabled']:
        raise ValueError('An idle test instance with separate data is required.')
    def motors():return fetch('http://'+config['host']+':8000/api/state/full')
    def active_incident():return api('safety').get('incident') or {}
    if motors().get('control_mode')=='enabled':
        raise RuntimeError('The robot is already in use.')
    prefs=api('companion/preferences')
    levels={name:api('companion/volume/'+name)['volume'] for name in ('mac','reachy')}
    trial=dict(prefs,walk_follow=True,gestures=True,face_speaker=True,floor_followup=True,
               listen_with_video=False,camera_fallback=True,speaker='reachy')
    result={}
    def store(key,value):
        result[key]=value;output.write_text(json.dumps(result,indent=2)+'\n')
        print(key,value,flush=True)
    try:
        api('companion/preferences',trial)
        for name in levels:api('companion/volume/'+name,{'volume':0})
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--autoplay-policy=no-user-gesture-required','--disable-background-timer-throttling'])
            page=browser.new_page()
            events=[];sent=[]
            def watch(ws):
                if '/api/reachy/monitor-head' not in ws.url:return
                ws.on('framesent',lambda msg:sent.append((time.monotonic(),msg)))
                ws.on('framereceived',lambda msg:events.append((time.monotonic(),json.loads(msg))))
            page.on('websocket',watch)
            letter=fictional_letter()
            def replace_room_view(route):
                data=route.request.post_data_json
                if data['task']=='floor':
                    route.fulfill(json={'status':'uncertain','text':'Controlled floor-view fixture.'})
                else:
                    data['frame']=letter
                    route.continue_(post_data=json.dumps(data))
            page.route('**/api/companion/inspect',replace_room_view)
            try:
                page.goto(url+'/record-room')
                page.wait_for_function("()=>phase==='ready'&&typeof $('roomRun')?.onclick==='function'&&$('robotWalk').checked")
                page.evaluate("""()=>{
                    $('chatSpeak').checked=false;
                    const wake=ReachyDevice.raiseForMonitoring, camera=startCamera;
                    window.sequence=[];
                    ReachyDevice.raiseForMonitoring=async(...a)=>{sequence.push('wake');const v=await wake(...a);sequence.push('upright');return v;};
                    startCamera=async(...a)=>{sequence.push('open camera');await camera(...a);sequence.push(stream?.active?'live camera':'no camera');};
                    $('roomKind').value='document';
                }""")
                page.locator('#roomRun').click()
                page.wait_for_timeout(400)
                print('Standalone started',page.evaluate("()=>({order:sequence,busy:Companion.busy,status:$('roomTaskStatus').textContent})"),flush=True)
                page.wait_for_function("()=>sequence.includes('live camera')&&!Companion.busy",timeout=90000)
                standalone=page.evaluate("()=>({order:sequence,readDeadline:$('roomTaskStatus').textContent.includes('June 15'),referred:$('roomTaskStatus').textContent.includes('tax accountant')})")
                assert standalone['order']==['wake','upright','open camera','live camera'],standalone
                assert standalone['readDeadline'] and standalone['referred'],standalone
                standalone['rested']=motors()['control_mode']!='enabled';assert standalone['rested']
                store('standalone_letter',standalone)
                page.evaluate("""async()=>{
                    $('monitorMode').value='video';$('safetyEnabled').checked=true;
                    // Keep the independent model benchmark separate from this simulated incident.
                    monitor.reviewQueue.next=()=>[];
                    const canvas=document.createElement('canvas'),c=canvas.getContext('2d');
                    canvas.width=640;canvas.height=480;c.fillStyle='#ccc';c.fillRect(0,0,640,480);
                    window.fixtureStream=canvas.captureStream(12);
                    window.paint=setInterval(()=>{c.fillStyle='#ccc';c.fillRect(0,0,640,480);},80);
                    const real=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
                    navigator.mediaDevices.getUserMedia=constraints=>constraints.video?.deviceId?.exact==='fixture-wide'?Promise.resolve(fixtureStream):real(constraints);
                    $('fixedCamera').add(new Option('Test wide camera','fixture-wide'));$('fixedCamera').value='fixture-wide';
                    const orig=api,k=await orig('reachy/calibration');
                    api=async(path,...a)=>path==='companion/person-targets'?{people:[{
                      x:k.cx-Math.tan((15-ReachyDevice.headAngles.yaw)*Math.PI/180)*k.fx,y:k.cy,body:1
                    }]}:orig(path,...a);
                }""")
                page.locator('#videoToggle').click()
                page.wait_for_function("()=>monitor.enabled&&Companion.fixedVideo&&ReachyDevice.headAngles.yaw>8",timeout=60000)
                store('silent_follow_yaw_deg',round(math.degrees(motors()['head_pose']['yaw']),2))
                page.locator('#safetySimulate').evaluate("button=>{for(let el=button;el;el=el.parentElement){if(el.tagName==='DETAILS')el.open=true;}}")
                page.locator('#safetySimulate').click()
                page.wait_for_function("()=>!!safetyUI.data?.incident?.deadline",timeout=30000)
                before=active_incident()
                page.evaluate("()=>{const t=fixtureStream.getVideoTracks()[0];t.stop();t.dispatchEvent(new Event('ended'));}")
                page.wait_for_function("()=>monitor.enabled&&!Companion.fixedVideo&&ReachyDevice.frameAge<1000&&$('viewWarning').textContent.includes('using Reachy')",timeout=18000)
                page.wait_for_function("()=>monitor.frames.items.at(-1)?.camera_view!=='fixed'")
                after=active_incident()
                comparison={key:before[key]==after[key] for key in ('id','attempt','deadline')}
                comparison['monitor_armed']=api('safety')['enabled']
                comparison['recent_frame_age_ms']=round(page.evaluate('()=>ReachyDevice.frameAge'))
                store('camera_handoff',comparison)
                assert all(comparison[k] for k in ('id','attempt','deadline','monitor_armed')),comparison
                def wait_for_floor(first_event):
                    deadline=time.monotonic()+16
                    while time.monotonic()<deadline:
                        page.wait_for_timeout(120)
                        floor=next((m for _,m in events[first_event:] if m.get('event')=='at_view' and m.get('view')=='floor'),None)
                        if floor:return floor
                    raise AssertionError(('No confirmed floor view',[cmd for _,cmd in sent[-8:]]))
                floor=wait_for_floor(0)
                store('fixed_camera_centered_floor',floor)
                assert abs(floor['yaw'])<5 and 9<floor['pitch']<17,floor
                page.locator('#safetyAcknowledge').click()
                page.wait_for_function("()=>safetyUI.data?.incident?.state==='resolved'&&!Companion.busy",timeout=16000)
                page.evaluate("()=>{$('robotSave').closest('details').open=true;$('robotWalk').checked=false;$('robotSave').click();}")
                page.wait_for_timeout(1100)
                for route in ('reachy','mac'):
                    page.select_option('#robotSpeaker',route)
                    page.locator('#robotSave').click()
                    page.wait_for_timeout(650)
                    assert api('companion/preferences')['speaker']==route
                    speech=api('speak',{'text':'Hello there. I am glad you asked. We can sit for a moment and talk about the day, and then I can read the letter with you. Let us take our time.','purpose':'conversation','locale':'en_US'})
                    identity=speech['speech_id'];samples=[];deadline=time.monotonic()+22
                    while time.monotonic()<deadline:
                        page.wait_for_timeout(95);s=api('status')
                        samples.append(motors().get('antennas_position',[]))
                        voice=next((r for r in s['speech_records'] if r['id']==identity),{})
                        if voice and voice['state']!='playing':break
                    page.wait_for_timeout(850)
                    sides=[cmd.rsplit('/',1)[-1] for _,cmd in sent if isinstance(cmd,str) and cmd.startswith('speech_beat/'+identity+'/')]
                    peaks=[round(max(abs(angles[i]) for angles in samples if len(angles)==2),3) for i in (0,1)]
                    rest=motors()['antennas_position']
                    store('speech_'+route,dict(sides=sides,peak_abs_rad=peaks,awake_after_rad=rest,status=voice.get('state')))
                    assert set(sides)=={'left','right'} and min(peaks)>.38 and max(abs(a) for a in rest)<.36
                page.select_option('#robotSpeaker','reachy')
                page.evaluate("()=>{$('robotWalk').checked=true;$('robotSave').click();}")
                page.wait_for_function("()=>monitor.enabled&&!Companion.fixedVideo&&ReachyDevice.headAngles.yaw>8",timeout=20000)
                # This is a second independent incident after the prior check-in was cleared.
                remaining=active_incident()['resolved_at']+20.5-time.time()
                if remaining>0:page.wait_for_timeout(round(remaining*1000))
                first_event=len(events)
                page.locator('#safetySimulate').click()
                page.wait_for_function("id=>safetyUI.data?.incident?.id!==id&&!!safetyUI.data?.incident?.deadline",arg=before['id'],timeout=30000)
                floor=wait_for_floor(first_event)
                store('robot_camera_targeted_floor',floor)
                assert 8<floor['yaw']<23 and 9<floor['pitch']<17,floor
                page.locator('#safetyAcknowledge').click()
                page.wait_for_function("()=>safetyUI.data?.incident?.state==='resolved'&&!Companion.busy",timeout=16000)
                page.evaluate('()=>stopMonitoring()')
                store('final_motor_mode',motors()['control_mode'])
                assert result['final_motor_mode']!='enabled'
            except Exception:
                print('Probe failure',page.evaluate("""()=>({order:window.sequence,task:$('roomTaskStatus')?.textContent,head:$('reachyHeadStatus')?.textContent,warning:$('viewWarning')?.textContent,monitor:$('monitorStatus')?.textContent,tracking:ReachyDevice.headAngles,incident:safetyUI.data?.incident?.state})"""),flush=True)
                raise
            finally:
                try:
                    if page.evaluate("()=>typeof monitor!=='undefined'&&monitor.enabled"):page.evaluate('()=>stopMonitoring()')
                finally:
                    browser.close()
    finally:
        i=active_incident()
        if i.get('id') and i.get('state')!='resolved':api('safety/action',{'incident_id':i['id'],'action':'acknowledge'})
        api('stop-speech',{})
        api('companion/preferences',prefs)
        for name,level in levels.items():api('companion/volume/'+name,{'volume':level})


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--url',required=True)
    cli.add_argument('--output',type=Path,required=True)
    a=cli.parse_args();run(a.url,a.output)
