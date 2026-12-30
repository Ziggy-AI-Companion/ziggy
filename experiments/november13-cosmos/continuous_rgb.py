"""One uninterrupted virtual camera; no controller resets or simulated incidents."""
import cv2, numpy as np, hashlib, json, time
from spoken_trial import reply_due,loop_results
GAP=60
TAIL=90
def make_feed(rows,base,path):
    w,h,fps=640,480,30
    with path.open('xb') as f:
        f.write(f'YUV4MPEG2 W{w} H{h} F30:1 Ip A1:1 C420\n'.encode())
        def slate(seconds,luma):
            frame=b'FRAME\n'+bytes([luma])*(w*h)+bytes([128])*(w*h//2)
            for _ in range(seconds*fps):f.write(frame)
        slate(2,32)
        for j,r in enumerate(rows):
            if len(rows)>10 and (j==0 or j%10==0 or j==len(rows)-1):print(f'Preparing camera feed: clip {j+1}/{len(rows)} ({r["id"]})',flush=True)
            source=base/r['path']
            if hashlib.sha256(source.read_bytes()).hexdigest()!=r['sha256']:raise ValueError('source hash mismatch')
            cap=cv2.VideoCapture(str(source));prev=-1
            try:
                for n in range(round(r['seconds']*fps)):
                    idx=min(r['frames']-1,int(n*r['fps']/fps))
                    while prev<idx:
                        ok,img=cap.read()
                        if not ok:raise ValueError('early EOF: '+r['id'])
                        prev+=1
                    display=img[:,img.shape[1]//2:] if r.get('source')=='URFD' else img
                    ih,iw=display.shape[:2];scale=min(w/iw,h/ih)
                    nw,nh=round(iw*scale),round(ih*scale)
                    canvas=np.zeros((h,w,3),np.uint8);x=(w-nw)//2;y=(h-nh)//2
                    canvas[y:y+nh,x:x+nw]=cv2.resize(display,(nw,nh))
                    f.write(b'FRAME\n');f.write(cv2.cvtColor(canvas,cv2.COLOR_BGR2YUV_I420).tobytes())
            finally:cap.release()
            slate(TAIL if j==len(rows)-1 else GAP,200)
    return 2+sum(round(r['seconds']*fps)/fps for r in rows)+(len(rows)-1)*GAP+TAIL
WATCH="""(() => {
const v=document.querySelector('#video'),c=document.createElement('canvas');c.width=16;c.height=12;
const ctx=c.getContext('2d',{willReadFrequently:true}),o=window.replayMeasurements={frames:0,lead:null,repeat:false,segments:[],badges:[]};
const b=document.querySelector('#safetyStatus');let last='',seg=null;
new MutationObserver(()=>{let s=b.textContent;if(s!==last){o.badges.push([Date.now()/1000,s]);last=s}}).observe(b,{childList:true,subtree:true,characterData:true});
function step(){ctx.drawImage(v,0,0,16,12);let d=ctx.getImageData(0,0,16,12).data,lo=255,hi=0,avg=0;
for(let i=0;i<d.length;i+=4){lo=Math.min(lo,d[i]);hi=Math.max(hi,d[i]);avg+=d[i]/192}
let t=Date.now()/1000;o.frames++;
if(hi-lo<=5 && avg<45){if(o.segments.length)o.repeat=true;else if(!o.lead)o.lead=t}
else if(hi-lo<=5 && avg>185 && avg<235){if(seg){seg.end=t;seg=null}}
else if(hi-lo>5){if(!seg){seg={first:t,end:null,last:t,count:0,gap:0};o.segments.push(seg)}
seg.count++;seg.gap=Math.max(seg.gap,t-seg.last);seg.last=t}
v.requestVideoFrameCallback(step)}v.requestVideoFrameCallback(step);return true})()"""
def summarize(rows,o,events,metrics,sent,resolved):
    incs=[e for e in events if e['event']=='incident']
    loops={e['incident_id']:e for e in loop_results(events,sent,resolved)}
    out=[];offset=0;prior=None;repeat_pairs=[]
    for j,r in enumerate(rows):
        seg=o['segments'][j] if j<len(o['segments']) else {}
        a,b=seg.get('first'),seg.get('end')
        ok=bool(o['lead'] and not o['repeat'] and a and b and abs(a-o['segments'][0]['first']-offset)<1 and abs(b-a-r['seconds'])<max(.6,.12*r['seconds']) and seg['count']>=6*r['seconds'] and seg['gap']<.75)
        offset+=round(r['seconds']*30)/30+GAP
        matching=[e for e in incs if ok and e['start']<=b and e['end']>=a]
        reviews=[m for m in metrics if ok and m['kind']=='safety_coverage' and m['first_frame_at']<=b and m['last_frame_at']>=a]
        signaled=[]
        for e in matching:
            next_inc=min((x['at'] for x in incs if x['at']>e['at']),default=float('inf'))
            badges=[(t,s) for t,s in o['badges'] if e['at']-.1<=t<next_inc and s.startswith(('RED','AMBER'))]
            if badges:signaled.append((e,badges))
        item=dict(id=r['id'],preview_verified=ok,reviews=len(reviews),new_incidents=[e['id'] for e,_ in signaled],source_start=a,source_end=b)
        item['outcome']='inconclusive' if not ok else ('red alert' if any(s.startswith('RED') for _,bs in signaled for _,s in bs) else 'asked a question' if signaled else 'no new signal')
        item['safety_errors']=sum(m['kind']=='safety_error' and any(a<=t<=b for t in m.get('frame_times',[])) for m in metrics) if ok else 0
        item['incident_without_signal']=bool(matching and not signaled)
        if ok and not signaled and (not reviews or item['safety_errors'] or matching):item['outcome']='no verified review'
        prior_ok=[e['at'] for e in events if ok and e['event']=='response' and e.get('outcome')=='okay' and e.get('source')=='spoken' and e['at']<=a]
        item['seconds_since_prior_spoken_ok_at_clip_start']=round(a-max(prior_ok),2) if prior_ok else None
        item['measured_gap_seconds']=round(a-out[-1]['source_end'],2) if ok and out and out[-1]['preview_verified'] else None
        item['seconds_to_signal']=round(signaled[0][1][0][0]-a,2) if signaled else None
        if signaled:
            e=signaled[0][0]
            if prior and e['id']!=prior['id'] and prior['resolved'] and prior['resolved']<=a:
                repeat_pairs.append([prior['clip'],r['id']])
            completed=loops.get(e['id'],{}).get('passed')
            prior=dict(id=e['id'],clip=r['id'],resolved=next((x['at'] for x in events if completed and x['event']=='response' and x['id']==e['id'] and x.get('outcome')=='okay'),None))
        out.append(item)
    attributed={ident for item in out for ident in item['new_incidents']}
    return dict(clips=out,verified_repeat_pairs=repeat_pairs,incident_events=events,spoken_loops=list(loops.values()),unattributed_incident_ids=[i['id'] for i in incs if i['id'] not in attributed],preview=o)
def observe(rows,app,tab,url,out,duration,api,view,watch,progress=None):
    sent={};resolved=set();start=time.monotonic();shown=None
    archive={};next_update=0;metric_offset=0;collected=[];published=-1;event_count=-1
    def metrics_so_far():
        nonlocal metric_offset
        path=app/'logs/metrics.jsonl'
        if path.exists():
            with path.open() as f:
                f.seek(metric_offset)
                while True:
                    line=f.readline()
                    if not line.endswith('\n'):break
                    collected.append(json.loads(line));metric_offset=f.tell()
        return collected
    while time.monotonic()-start<duration-3:
        inc=api(url+'/api/safety').get('incident')
        path=app/'data/safety-incidents.json';events=json.loads(path.read_text()) if path.exists() else []
        for event in events:archive[(event['at'],event['event'],event.get('id'))]=event
        events=list(archive.values())
        if reply_due(inc,events,sent):
            t=time.time();ident=inc['id']
            if tab.js('replayMic.reply('+json.dumps(ident)+')'):sent[ident]=t
        if inc and inc['state']=='resolved':resolved.add(inc['id'])
        o=tab.js('window.replayMeasurements')
        n=len(o['segments']);seg=o['segments'][-1] if n else None
        if n>len(rows) or o['repeat']:raise RuntimeError('Unexpected segment or repeated camera stream')
        label='Starting camera' if not n else rows[n-1]['id'] if not seg['end'] else ('Waiting for next clip' if n<len(rows) else 'Finishing final review')
        if label!=shown:print(label,flush=True);shown=label
        watch(label,'Continuous session · live camera',**tab.js(view))
        if progress and time.monotonic()>=next_update:
            # Cases remain provisional during their response window. Reconcile late replies at every refresh.
            progress.played(r['id'] for r,s in zip(rows,o['segments']) if s.get('end'))
            done=sum(bool(s['end'] and time.time()-s['end']>=30) for s in o['segments'])
            eta=(o['segments'][0]['first']+duration-2) if n else time.time()+duration
            if done!=published or event_count!=len(events):
                progress.update(summarize(rows,o,events,metrics_so_far(),sent,resolved),n,done,label,eta)
                published=done;event_count=len(events)
            else:progress.pulse(label,eta)
            next_update=time.monotonic()+5
        if n==len(rows) and seg['end'] and time.time()-seg['end']>35 and (not inc or inc['state']=='resolved') and not api(url+'/api/status')['speaking']:break
        time.sleep(.35)
    metrics=metrics_so_far()
    report=summarize(rows,o,events,metrics,sent,resolved)
    report.update(mode='continuous',gap_seconds=GAP,policy_file_sha256=hashlib.sha256((app/'safety.py').read_bytes()).hexdigest(),load_events=sum(m['kind']=='load' for m in metrics))
    (out/'metrics.jsonl').write_text('\n'.join(map(json.dumps,metrics))+'\n')
    if progress:
        progress.played(r['id'] for r,s in zip(rows,o['segments']) if s.get('end'))
        progress.update(report,n,len(rows),'Finished playback',None)
    return report
