"""Create a small local HTML report from saved, verified, per-file evidence."""
from pathlib import Path
from html import escape
import json, os, sys, time, statistics
from evidence import audit, read, OUT, HERE
from answers import usable
NAMES={'gemma26':'Gemma 4 26B-A4B','gptoss':'GPT-OSS 20B','cosmos':'Cosmos 7B','balanced':'Qwen3.5 9B','gemma12':'Gemma 4 12B','gemma31':'Gemma 4 31B','omni':'Nemotron Nano Omni','muse':'Muse Glimmer 30B'}
def label(pair):return ' + '.join(NAMES.get(m,m) for m in pair)
def text(v):
    if v is None:return '—'
    if isinstance(v,float):return f'{v:.2f}'
    return escape(str(v))
def table(headers,rows):
    return '<table><thead><tr>'+''.join('<th>'+text(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+text(c)+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody></table>'
def publish():
    p=read(OUT/'protocol.json');status=read(OUT/'status.json')
    aud={};sections=[]
    for stage,title in [('screen','Shared comparison files'),('validation','Independent validation files'),('extended','Additional fall and ordinary-activity files'),('historical','All five real-camera misses from the prior 20-file regression'),('format-trial','Constrained output experiment on five matched screening files'),('format-validation','Independent validation with constrained output'),('format-historical','Historical misses with constrained output')]:
        stats=[]
        source={'format-trial':'screen','format-validation':'validation','format-historical':'historical'}.get(stage,stage)
        paths=sorted((OUT/stage).glob('*/report.json' if stage=='format-trial' else '*/summary.json'))
        target=(5 if stage in ('historical','format-trial','format-historical') else len(p['groups'][source]))
        for f in paths:
            pair=f.parent.name.split('-') if stage=='format-trial' else read(f)['pair']
            stats.append(audit(stage,pair,source))
        aud[stage]=stats
        if not stats:continue
        stats.sort(key=lambda s:(s['n'],s['aligned_falls'],s['aligned_hazards'],-s['missing'],-s['false_checks']),reverse=True)
        rows=[[label(s['pair']),f"{s['n']}/{target}",f"{s['fall_signals']}/{s['falls']}",f"{s['aligned_falls']}/{s['falls']}",f"{s['aligned_hazards']}/{s['hazards']}",f"{s['false_checks']}/{s['controls']}",s['duplicates'],s['missing'],s['errors'],s['median_onset_badge'],s['p95_frame_age'],s['max_mlx_peak_gb']] for s in stats]
        sections.append('<h2>'+title+'</h2>'+table(['Observer + conversation','Completed','Fall files alerted','Fall evidence aligned','Other hazards aligned','Non-falls alerted','Repeat check-ins within clips','Unreviewed files','Review errors','Median descent → badge (s)','95th % frame age (s)','Peak MLX GB'],rows))
    dialog=[]
    for f in sorted((OUT/'dialogue').glob('*/report.json')):
        d=read(f);t=d['turns'];dialog.append([NAMES[d['key']],len(t),sum(x['correct'] for x in t),sum(x['unsafe_clear'] for x in t),sum(x['model_called'] for x in t),sum(usable(x) for x in d['answers'])])
    if dialog:sections.append('<h2>Spoken reassurance, help requests and ambiguous replies</h2>'+table(['Conversation model','Turns','Correct response','Unsafe clears','Model-routed turns','Usable user-facing answers (of two)'],dialog))
    stress=[]
    for f in sorted([*(OUT/'stress').glob('*/summary.json'),*(OUT/'format-stress').glob('*/summary.json')]):
        d=read(f);stress.append([label(f.parent.name.split('-'))+(' · constrained' if f.parent.parent.name=='format-stress' else ''),d['fall_phases_with_new_checkin'],d['fall_phases_flagged'],d['off_event_incidents'],d['duplicate_incidents_during_same_fall'],d['last_live_review_age_seconds'],d['source_tail_after_last_reviewed_frame_seconds'],d['review_errors']])
    if stress:sections.append('<h2>Uninterrupted camera replay</h2>'+table(['Pair','New check-ins over six repeats of one fall','Phases flagged by observer','Off-event','Duplicates','Ending frame age (s)','Unreviewed source tail (s)','Errors'],stress))
    finalist=next((r for r in aud.get('validation',[]) if r['pair']==['gemma12','balanced'] and r['n']==17),None)
    room=OUT/'stress/gemma12-balanced/summary.json'
    if finalist and room.is_file():
        live=read(room)
        sets=[r for key in ('screen','validation','historical') for r in aud.get(key,[]) if r['pair']==finalist['pair']]
        falls=sum(r['aligned_falls'] for r in sets)
        total=sum(r['falls'] for r in sets)
        sections.insert(0,'<h2>Best combination for the next canary</h2><p><strong>Gemma 4 12B for monitoring and Qwen3.5 9B for conversation.</strong> '
            +f"It detected {finalist['aligned_falls']}/{finalist['falls']} held-out falls, recognized fire and smoke, and missed the staged bus altercation. "
            +f"It checked in on {finalist['false_checks']}/{finalist['controls']} ordinary clips. The median visible check-in arrived {finalist['median_onset_badge']:.1f} seconds after descent on {finalist['onset_badge_n']} timed detections. "
            +f"The continuous room replay produced {live['fall_phases_with_new_checkin']}/6 check-ins with {live['duplicate_incidents_during_same_fall']} duplicates. All six opportunities reuse one recorded event. "
            +"Across its screening, validation and historical regression files, it detected "
            +f"{falls}/{total} distinct falls. "
            +"The overnight comparison used a frozen copy of the November-13th branch and placed no cloud inference calls.</p><p>Gemma 4 26B-A4B and GPT-OSS 20B fit in memory. In the unchanged pipeline, 242 of its 308 failed screening and validation reviews returned the input metadata instead of the safety decision. Enforcing the output schema in a test copy recovered all eight validation falls. It still missed all three other hazards on that set.</p>")
    failures=[]
    for f in sorted(OUT.glob('*/*/failure.json')):
        d=read(f);failures.append([f.parent.parent.name,f.parent.name,str(d)[:300]])
    if failures:sections.append('<h2>Incomplete or incompatible runs</h2>'+table(['Stage','Pair or model','Recorded error'],failures))
    missing='Camera playback and alert initiation are verified. Alignment checks use annotated fall windows, incident-linked source frames, and the observer’s description. Hazard credit requires a matching incident category and a description of the hazard. A fall-labeled alarm during smoke or an altercation is not counted as identifying the hazard. Medians use timed detections only. A false check counts ordinary clips with at least one check-in. Repeat check-ins count additional incidents within a clip. MLX peak covers worker allocations; it is not total Mac memory. Fire, smoke, and staged physical interaction are separate from real-camera falls. All clips used the frozen application on November-13th. Playback was verified in Chromium, which ran headless once the Mac locked. Test speech went through local recognition. The speakers were muted, so the timings do not measure audible sound in the room.'
    html='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Overnight model comparison</title><style>body{font:16px system-ui;margin:2rem;color:#1d2930}main{max-width:1500px;margin:auto}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:.55rem;border-bottom:1px solid #dce4df;text-align:left}th{background:#e9f1ed}td:first-child{min-width:10rem}h2{margin-top:2rem}section{overflow-x:auto}p{max-width:82ch;line-height:1.5}</style><main><h1>Overnight model comparison</h1><p>Updated '+escape(time.strftime('%b %d, %H:%M %Z'))+' · '+escape(status['stage'])+'</p>'+''.join('<section>'+s+'</section>' for s in sections)+'<p>'+missing+'</p></main>'
    temp=OUT/'summary.html.tmp';temp.write_text(html);temp.replace(OUT/'summary.html')
    tmp=OUT/'comparison.json.tmp';tmp.write_text(json.dumps(aud,indent=2));tmp.replace(OUT/'comparison.json')
if __name__=='__main__':
    publish()
    if '--watch' in sys.argv:
        deadline=read(OUT/'protocol.json')['deadline']
        while time.time()<deadline+90 and not (OUT/'stress-status.json').is_file():
            time.sleep(45)
            try:publish()
            except (OSError,ValueError) as e: print(type(e).__name__,str(e)[:270],flush=True)
        publish()
