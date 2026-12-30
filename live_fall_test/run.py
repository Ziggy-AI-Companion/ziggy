"""Black-box camera replay. No application imports or test hooks."""
import argparse, base64, contextlib, hashlib, json, os, shutil, signal, socket, subprocess, sys
import tarfile, tempfile, time, urllib.request
from pathlib import Path
import cv2
import numpy as np
from websockets.sync.client import connect
import continuous
from replay_report import publish
from spoken_trial import reply_wav, reply_due, loop_results

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
APP=ROOT/'vlm'
NAME='vlm-cosmos-qwen-pre-retrieval-2026-11-08'
ARCHIVE=ROOT/'checkpoints'/(NAME+'.tar.gz')
HASH='d2811310378c965c1aa56a782de99acf4c026ee0930c3298f1e663abd0866753'
CHROME=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
POLICY_SOURCE=None
SAMPLER='uniform'
CLIPS=json.loads((HERE/'clips.json').read_text())[:5]
def watch(clip,stage,**data):
    target=HERE/'watch-state.js'
    tmp=target.with_suffix('.tmp')
    tmp.write_text('window.liveFallWatch='+json.dumps(dict(clip=clip,stage=stage,time=time.time(),**data))+';')
    tmp.replace(target)
VIEW="""(() => {
 const v=document.querySelector('#video'),c=document.createElement('canvas');
 c.width=480;c.height=Math.round(480*v.videoHeight/v.videoWidth);
 let image=null;if(v.videoWidth && v.readyState>=2){c.getContext('2d').drawImage(v,0,0,c.width,c.height);image=c.toDataURL('image/jpeg',.72)}
 return {image,badge:document.querySelector('#safetyStatus').textContent,detail:document.querySelector('#safetyDetail').textContent}
})()"""
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,obj): p.write_text(json.dumps(obj,indent=2)+'\n')
def camera_file(row,file):
    source=APP/'safety_benchmark'/row['path']
    if digest(source)!=row['sha256']: raise ValueError('Source checksum changed')
    cap=cv2.VideoCapture(str(source)); w,h=(int(cap.get(k))//2*2 for k in [3,4])
    if not w or not h:raise ValueError('unreadable source')
    # Chromium's fake camera commonly negotiates 30fps. Convert the time base,
    # keeping source duration and aspect ratio; never accelerate for inference.
    fps=30; n=round(row['seconds']*fps)
    def mono(luma):return bytes([luma])*(w*h)+bytes([128])*(w*h//2)
    def put(f,frame):f.write(b'FRAME\n');f.write(frame)
    with file.open('xb') as f:
        f.write(f'YUV4MPEG2 W{w} H{h} F30:1 Ip A1:1 C420\n'.encode())
        for _ in range(60):put(f,mono(32))
        prev=-1
        for j in range(n):
            idx=min(row['frames']-1,int(j*row['fps']/fps))
            while prev<idx:
                ok,img=cap.read()
                if not ok:raise ValueError('unexpected end of clip')
                prev+=1
            put(f,cv2.cvtColor(np.ascontiguousarray(img[:h,:w]),cv2.COLOR_BGR2YUV_I420).tobytes())
        end=mono(200)
        for _ in range(90*fps):put(f,end)
    cap.release()
    return n/fps

def get(url): 
    with urllib.request.urlopen(url,timeout=3) as resp:return json.load(resp)
def until(fn,seconds,label):
    end=time.monotonic()+seconds; last=None
    while time.monotonic()<end:
        try:
            val=fn()
            if val:return val
        except (OSError,ValueError) as exc:last=exc
        time.sleep(.15)
    raise TimeoutError(f'{label}: {last or "timeout"}')
@contextlib.contextmanager
def process(cmd,log,**kwargs):
    with log.open('wb') as f:
        p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,**kwargs)
        try:yield p
        finally:
            if p.poll() is None:
                os.killpg(p.pid,signal.SIGTERM)
                try:p.wait(5)
                except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
def freeport():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
class Tab:
    def __init__(self,ws):self.ws=ws;self.seq=0
    def call(self,method,params):
        self.seq+=1
        self.ws.send(json.dumps(dict(id=self.seq,method=method,params=params)))
        while True:
            r=json.loads(self.ws.recv(timeout=15))
            if r.get('id')==self.seq:
                if 'error' in r:raise RuntimeError(r['error'])
                return r['result']
    def js(self,exp,await_promise=False):
        r=self.call('Runtime.evaluate',{'expression':exp,'returnByValue':True,'userGesture':True,'awaitPromise':await_promise})
        if 'exceptionDetails' in r:raise RuntimeError(str(r['exceptionDetails'])[:500])
        return r['result'].get('value')
# Read-only instrumentation of *rendered* preview pixels and badge text.
# No API interception, injection of frames, model calls or scheduler changes.
WATCH="""(() => {
const v=document.querySelector('#video'), b=document.querySelector('#safetyStatus'),
 c=document.createElement('canvas');c.width=16;c.height=12;
 const ctx=c.getContext('2d',{willReadFrequently:true});
 const o=window.replayMeasurements={frames:0,lead:null,first:null,end:null,repeat:false,badges:[]};
 let last='',lastFrame=null;o.source_frames=0;o.max_source_gap=0;
 new MutationObserver(()=>{const t=b.textContent;if(t!==last){o.badges.push([Date.now()/1000,t]);last=t}}).observe(b,{childList:true,subtree:true,characterData:true});
 function read(){ctx.drawImage(v,0,0,16,12);const d=ctx.getImageData(0,0,16,12).data;
 let lo=255,hi=0,avg=0; for(let i=0;i<d.length;i+=4){lo=Math.min(lo,d[i]);hi=Math.max(hi,d[i]);avg+=d[i]/192}
 const t=Date.now()/1000;o.frames++;
 if(hi-lo<=5 && avg<45){if(o.end)o.repeat=true; if(!o.lead)o.lead=t;}
 else if(hi-lo<=5 && avg>185 && avg<235 && o.first){if(!o.end)o.end=t;}
 else if(hi-lo>5 && !o.end){if(!o.first)o.first=t;o.source_frames++;if(lastFrame!==null)o.max_source_gap=Math.max(o.max_source_gap,t-lastFrame);lastFrame=t;}
 v.requestVideoFrameCallback(read);}
 v.requestVideoFrameCallback(read); return true;})()"""
START_STATE="""(() => {const q=id=>document.getElementById(id),v=q('video');return {
 status:q('monitorStatus').textContent,message:q('message').textContent,
 enabled:!q('videoToggle').disabled,stop:q('videoToggle').textContent.startsWith('Stop'),
 width:v.videoWidth,ready:v.readyState,frames:window.replayMeasurements?.frames||0,
 visible:document.visibilityState,overlayHidden:q('empty').hidden};})()"""
def wait_camera(tab,before,timeout=25):
    # The production click handler awaits /api/status BEFORE disabling the button.
    # The initial Off label is therefore not a rejection or completion signal.
    deadline=time.monotonic()+timeout
    while True:
        s=tab.js(START_STATE)
        if s['stop'] and s['width'] and s['ready']>=2 and s['frames'] and s['overlayHidden'] and s['visible']=='visible':return s
        if s['enabled'] and not s['stop'] and s['status']!=before['status'] and s['status'].startswith(('Finish or stop','Load a VLM','Camera access is required')):
            raise RuntimeError('App rejected monitoring: '+str(s))
        if time.monotonic()>=deadline:raise TimeoutError('No visible playing app preview: '+str(s))
        time.sleep(.1)
def readrows(p):return [json.loads(s) for s in p.read_text().splitlines()] if p.exists() else []
def score(row,o,app,duration):
    first,end=o['first'],o['end']; metrics=readrows(app/'logs/metrics.jsonl')
    path=app/'data/safety-incidents.json';events=json.loads(path.read_text()) if path.exists() else []
    incidents=[i for i in events if i.get('event')=='incident']
    valid=[i for i in incidents if i['end']>=first and i['start']<=end]
    i=valid[0] if valid else None
    coverage=[m for m in metrics if m['kind']=='safety_coverage' and m['last_frame_at']>=first and m['first_frame_at']<=end]
    # Badge must postdate the same incident. Each trial starts with empty history.
    red=bool(i and any(t>=i['at']-.1 and v.startswith('RED') for t,v in o['badges']))
    amber=bool(i and any(t>=i['at']-.1 and v.startswith('AMBER') for t,v in o['badges']))
    clean=(o['lead'] and not o['repeat'] and abs(end-first-duration)<=max(.6,.12*duration) and o.get('source_frames',0)>=max(2,duration*6) and o.get('max_source_gap',0)<.75)
    contaminated=len(incidents)!=len(valid)
    return dict(id=row['id'],status='ok' if clean and not contaminated else 'inconclusive',
        preview=o,clip_seconds=duration,overlapping_reviews=len(coverage),safety_errors=sum(m['kind']=='safety_error' for m in metrics),
        check_in_shown=amber,red_shown=red,initial_action=i['state'] if i else None,
        delivery_completed=bool(i and any(e.get('event')=='checkin_delivered' and e.get('id')==i['id'] for e in events)),
        red_after_timeout=bool(red and i and i['state']=='checking' and any(e.get('event')=='timeout' and e.get('id')==i['id'] and e.get('state')=='alert' for e in events)),
        seconds_to_first_incident=round(i['at']-first,2) if i else None,
        seconds_to_visible_signal=next((round(t-first,2) for t,v in o['badges'] if i and t>=i['at']-.1 and v.startswith(('RED','AMBER'))),None),incident_events=events)
def runclip(row,out,camera_only=False,sequence=None,progress=None,frozen=False,vision_profile=None,conversation_profile='balanced',monitor_reply_audio=True):
    with tempfile.TemporaryDirectory(prefix='vlm-replay-') as tmp:
        watch(row['id'],'Preparing camera file and opening the isolated app…')
        print(f"Preparing {row['id']} ({row['seconds']:.1f} seconds of footage)...",flush=True)
        tmp=Path(tmp); camera=tmp/'camera.y4m'; duration=continuous.make_feed(sequence,APP/'safety_benchmark',camera) if sequence else camera_file(row,camera)
        with tarfile.open(ARCHIVE) as tar:tar.extractall(tmp,filter='data')
        app=tmp/'vlm'
        if not frozen and POLICY_SOURCE is not None:(app/'safety.py').write_bytes(POLICY_SOURCE)
        for tracer_file in (() if frozen else ('app.py','replay_trace.py')):
            shutil.copyfile(APP/tracer_file,app/tracer_file)
        if SAMPLER=='motion':
            with (app/'monitor-core.js').open('a') as js:js.write('\n'+(HERE/'motion-selector.js').read_text())
        link=app/'safety_benchmark/models';link.symlink_to(APP/'safety_benchmark/models',target_is_directory=True)
        port=freeport(); url=f'http://127.0.0.1:{port}'
        env={**os.environ,'VLM_BENCHMARK_REVIEW_DIR':str(out/'evidence'),'VLM_PORT':str(port),'HF_HOME':str(APP/'models/huggingface'),'HF_HUB_OFFLINE':'1','HF_HUB_DISABLE_TELEMETRY':'1','DO_NOT_TRACK':'1'}
        with process([sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port)],out/'server.log',cwd=app,env=env):
            until(lambda:get(url+'/api/status'),45,'isolated server')
            profile=tmp/'chrome'
            print(f'Opening the test Chrome window: {url}',flush=True)
            cmd=[str(CHROME),'--new-window','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--disable-component-update','--autoplay-policy=no-user-gesture-required','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--use-file-for-fake-video-capture='+str(camera),'--remote-debugging-port=0','--user-data-dir='+str(profile),url]
            if os.environ.get('VLM_REPLAY_HEADLESS')=='1':
                cmd[1:1]=['--headless=new','--window-size=1280,900','--disable-renderer-backgrounding','--disable-background-timer-throttling']
            with process(cmd,out/'chrome.log') as browser:
                def target():
                    if browser.poll() is not None:raise RuntimeError('Chrome exited before camera setup; inspect chrome.log')
                    p=int((profile/'DevToolsActivePort').read_text().splitlines()[0])
                    return next((t['webSocketDebuggerUrl'] for t in get(f'http://127.0.0.1:{p}/json/list') if t.get('type')=='page' and t.get('url','').rstrip('/')==url),None)
                target_url=until(target,45,'visible Chrome app tab')
                with connect(target_url,proxy=None,max_size=8_000_000) as ws:
                    tab=Tab(ws);tab.call("Page.bringToFront",{})
                    until(lambda:tab.js("document.querySelector('#visionModel')?.value==='cosmos' && document.querySelector('#conversationModel')?.value==='balanced' && document.querySelector('#modelMode')?.value==='split'"),30,'model controls')
                    if camera_only:
                        tab.js(WATCH);tab.js("document.querySelector('#startCamera').click()")
                        def played():
                            o=tab.js('window.replayMeasurements')
                            return o if o and o['end'] else None
                        o=until(played,duration+25,'real app camera preview')
                        if not o['lead'] or o['repeat'] or abs(o['end']-o['first']-duration)>max(.6,.12*duration):
                            raise ValueError('Native camera preview timing mismatch: '+str(o))
                        return {'id':row['id'],'status':'camera_only','preview':o}
                    print("Loading the models; the preview starts after the page shows Ready.",flush=True)
                    if vision_profile is not None:
                        for selector, key in [('visionModel',vision_profile),('conversationModel',conversation_profile)]:
                            choice=json.dumps(key)
                            if not tab.js(f"(() => {{const el=document.getElementById('{selector}'); el.value={choice}; el.dispatchEvent(new Event('change')); return el.value==={choice};}})()"):
                                raise ValueError('Model unavailable in the app selector: '+key)
                    tab.js("document.querySelector('#load').click()")
                    def ready():
                        s=get(url+'/api/status')
                        if s['phase']=='error':raise RuntimeError(s['error'])
                        return s['phase']=='ready' and s['model']
                    until(ready,240,'load models')
                    if vision_profile is not None:
                        specs=json.loads((app/'models.json').read_text())
                        expected={'vision':specs[vision_profile]['repo'],'conversation':specs[conversation_profile]['repo']}
                        loaded=get(url+'/api/status')
                        if loaded.get('models')!=expected or loaded.get('mode')!='split':
                            raise RuntimeError('Loaded model roles differ from the requested replay')
                        dump(out/'model-roles.json',expected)
                    if not tab.js("document.querySelector('#safetyEnabled').checked && !document.querySelector('#datasetRag').checked && document.querySelector('#monitorMode').value==='video'"):raise RuntimeError('unexpected page defaults')
                    # The server can become ready before the page's next status poll.
                    ready_ui="document.querySelector('#phase').textContent.trim()==='ready' && !document.querySelector('#load').disabled && !document.querySelector('#videoToggle').disabled"
                    until(lambda:tab.js(ready_ui),30,'page to finish model loading')
                    encoded=reply_wav(tmp)
                    mic_source=(HERE/'reply_mic.js').read_text()
                    if not monitor_reply_audio:
                        mic_source=mic_source.replace('voice.connect(audio.destination);','')
                    tab.js(mic_source+'('+json.dumps(encoded)+')',await_promise=True)
                    tab.js("document.querySelector('#talk').click()")
                    until(lambda:tab.js("window.replayMic.opened() && document.querySelector('#talk').textContent.startsWith('Stop audio conversation') && !document.querySelector('#talk').disabled"),20,'app audio conversation listening')
                    print("Audio conversation started. Waiting for a spoken safety check-in.",flush=True)
                    tab.call('Page.bringToFront',{})
                    tab.js("document.querySelector('#videoToggle').scrollIntoView({block:'start'})")
                    print('Watch the video preview now. The clip starts after a two-second gray lead-in.',flush=True)
                    tab.js(continuous.WATCH if sequence else WATCH)
                    before=tab.js(START_STATE)
                    tab.js("document.querySelector('#videoToggle').click()")
                    try:wait_camera(tab,before)
                    except Exception:
                        dump(out/'camera-start.json',tab.js(START_STATE))
                        raise
                    print('Confirmed: video monitoring is on and the preview is receiving camera frames.',flush=True)
                    if sequence:return continuous.observe(sequence,app,tab,url,out,duration,get,VIEW,watch,progress=progress)
                    deadline=time.monotonic()+duration+86
                    sent={};resolved=set();next_view=0
                    while time.monotonic()<deadline:
                        incident=get(url+'/api/safety').get('incident')
                        events_file=app/'data/safety-incidents.json'
                        events=json.loads(events_file.read_text()) if events_file.exists() else []
                        if reply_due(incident,events,sent):
                            ident=incident['id'];when=time.time()
                            if not tab.js("replayMic.reply("+json.dumps(ident)+")"):raise RuntimeError('Test microphone failed to play its reply')
                            sent[ident]=when
                            print("Check-in playback completed. Test participant: Yes, I'm okay.",flush=True)
                        if incident and incident['state']=='resolved':resolved.add(incident['id'])
                        if time.monotonic()>=next_view:
                            view=tab.js(VIEW)
                            watch(row['id'],'Live · actual app camera preview',**view)
                            obs=tab.js('window.replayMeasurements')
                            if obs['source_frames']>=3 and not obs['end'] and view['image'] and not (out/'actual-preview.jpg').exists():
                                (out/'actual-preview.jpg').write_bytes(base64.b64decode(view['image'].split(',',1)[1]))
                            next_view=time.monotonic()+.4
                        o=tab.js('window.replayMeasurements');end=o['end']
                        if end:
                            badge=tab.js("document.querySelector('#safetyStatus').textContent")
                            if time.time()-end>78:break
                            if resolved and not get(url+'/api/status')['speaking'] and time.time()-end>12:break
                            if badge.startswith('RED'):
                                inc=get(url+'/api/safety').get('incident') or {}
                                if inc and not inc.get('awaiting_response') and not inc.get('announcement') and not get(url+'/api/status')['speaking']:break
                            # Once no window can include source frames, allow outstanding inference to finish.
                            if time.time()-end>25 and not any(v.startswith(('RED','AMBER')) for t,v in o['badges']) and get(url+'/api/status')['phase'] in {'ready','error'}:break
                        time.sleep(.3)
                    if not (o['first'] and o['end']):raise RuntimeError('Source footage not verified in the live preview')
                    result=score(row,o,app,duration)
                    result['spoken_check_ins']=loop_results(result['incident_events'],sent,resolved)
                    result['safety_voice_playbacks']=[r for r in get(url+'/api/status')['speech_records'] if r.get('purpose')=='safety']
                    result['safety_audio_status']=tab.js("document.querySelector('#safetyAudio').textContent")
                    if (app/'logs/metrics.jsonl').exists():shutil.copy(app/'logs/metrics.jsonl',out/'metrics.jsonl')
                    return result
def main():
    global CLIPS,POLICY_SOURCE,SAMPLER
    p=argparse.ArgumentParser();p.add_argument('--sampler',choices=('uniform','motion'),default='uniform');p.add_argument('--gap-seconds',type=int,choices=(30,60),default=60);p.add_argument('--isolated',action='store_true',help='Restart the app between clips (previous test design)');p.add_argument('--policy',choices=('current','baseline'),default='current');p.add_argument('--suite',choices=('falls','daily','floor-scenario'),default='falls');p.add_argument('--preflight',action='store_true');p.add_argument('--camera-smoke',action='store_true');a=p.parse_args()
    SAMPLER=a.sampler
    continuous.GAP=a.gap_seconds
    if a.suite=='floor-scenario':CLIPS=json.loads((HERE/'floor-scenario.json').read_text())
    if a.suite=='daily':CLIPS=json.loads((HERE/'daily-activities.json').read_text())
    POLICY_SOURCE=(APP/'safety.py').read_bytes() if a.policy=='current' else None
    if a.suite=='floor-scenario' and a.isolated:p.error('Use the continuous session for floor-scenario')
    if digest(ARCHIVE)!=HASH:raise SystemExit('Checkpoint digest mismatch')
    assert len(CLIPS)==5 and len({r['sha256'] for r in CLIPS})==5
    if a.preflight:
        if not a.isolated:
            with tempfile.TemporaryDirectory() as d:
                file=Path(d)/'sequence.y4m';duration=continuous.make_feed(CLIPS,APP/'safety_benchmark',file)
                cam=cv2.VideoCapture(str(file));offset=2
                for r in CLIPS:
                    for t,active in [(offset+r['seconds']/2,True),(offset+r['seconds']+.5,False)]:
                        cam.set(cv2.CAP_PROP_POS_MSEC,t*1000);ok,image=cam.read()
                        if not ok or (image.std()>5)!=active:raise ValueError('Invalid sequence at '+r['id'])
                    offset+=round(r['seconds']*30)/30+continuous.GAP
                assert abs(cam.get(cv2.CAP_PROP_FRAME_COUNT)/30-duration)<.05
                cam.release();print(f'Verified continuous feed: 5 clips, {continuous.GAP}-second gaps.',flush=True)
            return
        for r in CLIPS:
            with tempfile.TemporaryDirectory() as d:
                path=Path(d)/'cam.y4m';secs=camera_file(r,path)
                c=cv2.VideoCapture(str(path));assert c.isOpened() and abs(c.get(5)-30)<.01
                for t,kind in [(0,'lead'),(2+secs/2,'clip'),(2+secs+.5,'tail')]:
                    c.set(0,t*1000);ok,img=c.read();assert ok
                    assert (img.std()>5) if kind=='clip' else (img.std()<2)
                c.release()
            print('verified',r['id'],flush=True)
        return
    run=HERE/'results'/time.strftime('%Y%m%d-%H%M%S');run.mkdir(parents=True)
    dump(run/'protocol.json',{'sampler':SAMPLER,'motion_candidate_sha256':digest(HERE/'motion-selector.js') if SAMPLER=='motion' else None,'gap_seconds':None if a.isolated or a.camera_smoke else continuous.GAP,'instrumented_app_sha256':digest(APP/'app.py'),'tracer_sha256':digest(APP/'replay_trace.py'),'mode':'isolated' if a.isolated or a.camera_smoke else 'continuous','sequence_driver_sha256':digest(HERE/'continuous.py'),'suite':a.suite,'policy':a.policy,'current_safety_file_sha256':hashlib.sha256(POLICY_SOURCE).hexdigest() if POLICY_SOURCE else None,'checkpoint':HASH,'clips':CLIPS,'audio_scenario':'spoken reassurance after delivered check-in','mic_source_sha256':digest(HERE/'reply_mic.js'),'speech_harness_sha256':digest(HERE/'spoken_trial.py'),'rag':False,'models':['cosmos','balanced'],'camera':'Chrome file-backed Y4M','runner_sha256':digest(Path(__file__))})
    print('RUN_DIRECTORY:',run,flush=True)
    if a.camera_smoke:
        out=run/'camera-smoke';out.mkdir()
        try:result=runclip(CLIPS[0],out,camera_only=True)
        except Exception as exc:
            dump(out/'error.json',{'error':str(exc)});raise
        dump(out/'result.json',result);print(result);return
    watch('Five-clip test','Checking local GPU access…')
    m=subprocess.run([sys.executable,'-c','import mlx.core as mx; assert mx.metal.is_available()'],capture_output=True,text=True)
    if m.returncode:
        watch('Five-clip test','Not running: no Metal GPU available to the launcher.')
        dump(run/'blocker.json',{'completed_trials':0,'reason':m.stderr.strip()});raise SystemExit('No Metal GPU available in this session; no clips scored. '+str(run))
    print('Watch the app window with Video monitoring. No other tab is needed.',flush=True)
    if not a.isolated:
        try:report=runclip(CLIPS[0],run,sequence=CLIPS)
        except Exception as exc:
            dump(run/'error.json',{'error':str(exc)});raise
        report.update(suite=a.suite,policy=a.policy)
        if a.suite=='floor-scenario':
            for clip,case in zip(report['clips'],CLIPS):
                clip['expected']=case['expected']
                clip['activity']=case['activity']
                clip['policy_match']=clip['outcome'] in {'amber':['asked a question'],'quiet':['no new signal'],'amber_or_red':['asked a question','red alert']}[case['expected']] if clip['preview_verified'] and clip['outcome']!='no verified review' else None

        publish(run,report)
        dump(run/'report.json',report)
        for row in report['clips']:print(row['id'],row['outcome'],row['seconds_to_signal'],flush=True)
        print('Fresh detections after prior spoken resolution:',report['verified_repeat_pairs'],'Report:',run/'report.json')
        return int(any(not x['preview_verified'] for x in report['clips']))
    rows=[]
    for r in CLIPS:
        out=run/r['id'];out.mkdir()
        try:result=runclip(r,out)
        except Exception as exc:result={'id':r['id'],'status':'error','error':str(exc)}
        if a.suite=='daily':result['provider_activity']=r['activity']
        rows.append(result);dump(out/'result.json',result)
        valid=[x for x in rows if x['status']=='ok']
        report={'spoken_loops_passed':sum(l['passed'] for x in valid for l in x.get('spoken_check_ins',[])),'incidents_on_valid_clips':sum(len(x.get('spoken_check_ins',[])) for x in valid),'planned':len(CLIPS),'attempted':len(rows),'valid':len(valid),'invalid':len(rows)-len(valid),'check_in_or_red':sum(x['check_in_shown'] or x['red_shown'] for x in valid),'red':sum(x['red_shown'] for x in valid),'red_following_timeout':sum(x['red_after_timeout'] for x in valid),'clips':rows}
        report['suite']=a.suite
        report['policy']=a.policy
        def outcome(x):
            if x['status']!='ok':return 'inconclusive'
            if x['red_shown']:return 'red alert'
            if x['check_in_shown']:return 'asked a question'
            if not x['overlapping_reviews'] or x['safety_errors'] or x['initial_action']:return 'unverified silence'
            return 'stayed quiet'
        report['outcomes']={x['id']:outcome(x) for x in rows}
        if a.suite=='daily':report['nonfall_clips_without_signal']=sum(v=='stayed quiet' for v in report['outcomes'].values())
        dump(run/'report.json',report);print(r['id'],result['status'],result.get('check_in_shown'),result.get('red_shown'),result.get('error',''),flush=True)
        if result['status']=='error':break  # fix a broken camera before opening more windows
        
    watch('Five-clip test finished',f"{len(valid)}/{len(CLIPS)} valid; {report['check_in_or_red']} signaled. Results: {run.name}/report.json")
    publish(run,report);dump(run/'report.json',report)
    print('Report:',run/'report.json',flush=True)
    print(f"Valid {len(valid)}/{len(CLIPS)}; amber or red {report['check_in_or_red']}; red {report['red']}; red following timeout {report['red_following_timeout']}; invalid {report['invalid']}.")
    passed=report['spoken_loops_passed']; cases=report['incidents_on_valid_clips']
    print(f'Spoken reassurance: {passed}/{cases} incidents verified resolved.' if cases else 'No scored incident exercised the spoken reassurance loop.')
    return int(len(valid)!=len(CLIPS) or (not cases and a.suite!='daily') or passed!=cases)
if __name__=='__main__':
    from background import lease
    if '--preflight' in sys.argv[1:]:sys.exit(main())  # source decode only; no GPU or browser
    try:
        with lease('trial'):sys.exit(main())
    except BlockingIOError:
        print('Another replay trial is active; no second GPU job started.',file=sys.stderr);sys.exit(75)

