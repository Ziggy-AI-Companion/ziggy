"""Offline spoken check-in regression. Requires macOS voices, local Whisper and Node.
Run from the private project with vlm/.venv/bin/python -B experiments/reachy-bringup/evaluate_checkins.py.
Nothing is sent to Reachy or the Mac speakers.
"""
import base64
from collections import Counter
import json
import subprocess

import numpy as np

from evaluate_listening import ROOT, playback_matches, route_speech, spectrum, synthesize, transcribe
from safety import explicit_reply

# Use the browser's actual segmentation in 128-sample chunks. Each render uses
# three copies of every 16 kHz sample to represent a 48 kHz Web Audio signal.
SEGMENT = """
require(process.argv[1]);
const inputs=JSON.parse(require('fs').readFileSync(0,'utf8'));
const outputs=inputs.map(({audio,checking})=>{
  const f=Buffer.from(audio,'base64'), samples=new Float32Array(f.buffer,f.byteOffset,f.length/4);
  const mic=new MonitorCore.SessionTurns(48000,{shortAddress:true}),clips=[];
  for(let j=0;j<samples.length;j+=128){
    const {clip}=mic.feed(samples.subarray(j,j+128),false,checking);
    if(clip) clips.push(Buffer.from(clip.buffer,clip.byteOffset,clip.byteLength).toString('base64'));
  }
  return clips;
});
console.log(JSON.stringify(outputs));
"""
PHRASES = {
    "Yes, I am okay.": "okay", "I'm okay.": "okay", "I need help.": "help",
    "Yes, I am okay. Yes, I am okay.": "okay", "I am not okay.": "help",
    "I am okay but I need help.": "help", "What is two plus three?": "question",
}


def level(samples, rms):
    return samples * rms / max(.0001, np.sqrt(np.mean(samples**2)))


def action(signal, checking, playback='', reference=None):
    result = transcribe(signal)
    incident = {'id':'test', 'awaiting_response':True} if checking else None
    matched = reference is not None and playback_matches(signal, [spectrum(reference)])
    decision = route_speech(result['text'], 'Ziggy', incident, 'test' if checking else None,
                            playback, result['language'], uncertain=result.get('uncertain', False),
                            acoustic_echo=matched)
    if decision['kind'] != 'safety':
        return decision['kind']
    verdict = explicit_reply(decision['transcript'])
    if verdict == 'okay' and (matched or result.get('uncertain')):
        return 'ignored'
    return verdict or 'needs interpretation'


def capture_cases():
    tests = []
    for phrase, expected in PHRASES.items():
        for voice in ('Samantha', 'Rishi', 'Karen'):
            speech = synthesize(phrase, voice)
            for rms in (.04, .011, .006):
                signal = np.pad(np.repeat(level(speech, rms), 3), (18000,61000))
                signal = signal + np.random.default_rng(217).normal(0,.00065,signal.shape)
                item = dict(audio=base64.b64encode(signal.astype('<f4')).decode(), checking=expected!='question')
                tests.append((phrase, voice, rms, expected, item))
    batch = json.dumps([item for *_,item in tests])
    outputs = subprocess.check_output(['node','-e',SEGMENT,str(ROOT/'monitor-core.js')],input=batch,text=True)
    for (phrase,voice,rms,expected,item),clips in zip(tests,json.loads(outputs),strict=True):
        actions = [action(np.frombuffer(base64.b64decode(c),dtype='<f4')[::3].copy(),item['checking'])
                   for c in clips]
        yield f'capture {rms}', (phrase,voice), actions, [expected]


def mixed_cases():
    for prompt in ('Are you okay?', 'Jamie, are you okay?', 'I did not hear a reply. Are you okay or do you need help?'):
        reference=synthesize(prompt,'Samantha')
        for answer,expected in [('Yes, I am okay.','okay'),('I need help.','help'),('','ignored')]:
            speech=synthesize(answer,'Rishi') if answer else np.zeros(6000,dtype=np.float32)
            for offset in (-8000,0):
                position=len(reference)+offset
                signal=np.zeros(max(len(reference),position+len(speech)),np.float32)
                signal[:len(reference)]+=level(reference,.015)
                signal[position:position+len(speech)]+=level(speech,.011)
                signal+=np.random.default_rng(1122).normal(0,.0006,signal.shape)
                yield 'mixed' if answer else 'echo only', (prompt,answer,offset), action(signal,True,prompt,reference), expected


if __name__=='__main__':
    from itertools import chain
    counts,passed=Counter(),Counter()
    for group,trial,actual,expected in chain(capture_cases(),mixed_cases()):
        counts[group]+=1
        if actual==expected:
            passed[group]+=1
        else:
            print('CHECK',group,trial,actual,expected,flush=True)
    for group,count in counts.items():
        print(group,passed[group],'of',count)
    raise SystemExit(0 if counts==passed else 1)
