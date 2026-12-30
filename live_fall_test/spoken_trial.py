"""Test-side media and verification. Never supplies a transcript to the app."""
import base64, json, re, subprocess, wave
from pathlib import Path
import numpy as np

def reply_wav(folder):
    aiff=folder/'participant.aiff';wav=folder/'participant.wav'
    subprocess.run(['/usr/bin/say','-r','155','-o',str(aiff),"Yes, I'm okay."],check=True,timeout=20)
    subprocess.run(['/usr/bin/afconvert','-f','WAVE','-d','LEI16@16000','-c','1',str(aiff),str(wav)],check=True,timeout=20)
    with wave.open(str(wav),'rb') as w:
        samples=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(float)
        if w.getframerate()!=16000 or w.getnchannels()!=1 or len(samples)<4000 or np.max(np.abs(samples))<1500:
            raise RuntimeError('The macOS voice produced no usable test speech.')
    return base64.b64encode(wav.read_bytes()).decode('ascii')

def reply_due(incident,events,sent):
    if not incident or incident['id'] in sent or incident['state']=='resolved' or not incident.get('awaiting_response'):
        return False
    return any(e.get('event')=='checkin_delivered' and e.get('id')==incident['id'] and e.get('announcement_id')==incident.get('announcement_id') for e in events)

def loop_results(events,sent,resolved):
    results=[]
    for i in (e for e in events if e.get('event')=='incident'):
        ident=i['id']
        replies=[e for e in events if e.get('event')=='response' and e.get('id')==ident and e.get('source')=='spoken' and ident in sent and e['at']>=sent[ident]]
        ack=next((e for e in replies if e.get('outcome')=='okay' and re.fullmatch(r"(?:yes )?(?:i m |i am |im )?(?:ok|okay)",' '.join(re.findall(r"[a-z]+",(e.get('transcript') or '').lower())))),None)
        results.append(dict(incident_id=ident,reply_sent_at=sent.get(ident),spoken_responses=replies,resolved=ident in resolved,
            passed=bool(ack and ident in resolved),seconds_reply_to_resolution=round(ack['at']-sent[ident],2) if ack and ident in resolved else None))
    return results
