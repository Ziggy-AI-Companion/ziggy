"""Silent regression for microphone pauses. Uses generated voices and local Whisper.

Run with the Ziggy Python environment and Node on the path. Optionally give a
previous monitor-core.js to repeat the same trials with its speech detector.
No hardware, network, real recordings, logins, or actual public lookups.
"""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import subprocess

import numpy as np

from evaluate_listening import ROOT, route_speech, transcribe
from evaluate_overlap import voice
from gemini_fallback import local_public_lookup
from safety import explicit_reply
from companion import intent


SEGMENT = """
const fs=require('node:fs');
require(process.argv[1]);
const input=fs.readFileSync(0);
const pcm=new Float32Array(input.buffer,input.byteOffset,input.length/4);
const turns=new MonitorCore.SessionTurns(16000,{shortAddress:true}), clips=[];
for(let i=0;i+160<=pcm.length;i+=160){
  const {clip}=turns.feed(pcm.subarray(i,i+160),false,process.argv[2]==='safety');
  if(clip)clips.push(Buffer.from(clip.buffer,clip.byteOffset,clip.byteLength).toString('base64'));
}
console.log(JSON.stringify(clips));
"""


def evaluate(core, signal, label):
    safety = label in ('okay','help')
    cmd = ['node','-e',SEGMENT,str(core),'safety' if safety else 'question']
    clips = json.loads(subprocess.check_output(cmd, input=signal.astype('<f').tobytes()))
    if len(clips)!=1:
        return False
    pcm = np.frombuffer(base64.b64decode(clips[0]),dtype='<f').copy()
    if len(pcm)<4800 or np.sqrt(np.mean(pcm**2))<.002:
        return False  # Match the server's silent/too-short clip check.
    result = transcribe(pcm)
    check = {'id':'a','state':'checking','awaiting_response':True} if safety else None
    weak = result.get('uncertain',False)
    route = route_speech(result['text'],'Ziggy',check,'a' if check else None,
                         '',result['language'],uncertain=weak)
    words = route['transcript'].lower()
    if safety:
        return (route['kind']=='safety' and explicit_reply(words)==label
                and not (label=='okay' and weak))
    if route['kind']!='question':
        return False
    if label=='document':
        return intent(words)['task']=='document'
    if label=='events':
        query=local_public_lookup(words,'San Ramon, California','2026-12-22')
        return bool(query and query.startswith('Public local events and activities in San Ramon'))
    return ('two' in words or '2' in words) and ('three' in words or '3' in words)


def distance(core):
    """Very quiet speech with delayed reflections, plus noise-only controls."""
    passed=0
    for name in ('Samantha','Karen','Rishi'):
        for question,label in [('What is two plus three?','math'),('Can you read this letter for me?','document'),
                               ('I am okay.','okay'),('I need help.','help')]:
            x=np.pad(.0035*voice(question,name),(16000,48000))
            for gain,delay in ((.36,750),(.19,1800),(.14,2850)):
                x[delay:]+=gain*x[:-delay]
            x+=np.random.default_rng(103).normal(size=len(x))*.0008
            if evaluate(core,x,label):
                passed+=1
            else:
                print('Miss:',name,label)
    noise_clips=0
    for level in (.0005,.0015,.004,.01,.014):
        noise=np.random.default_rng(103).normal(size=7*16000)*level
        for mode in ('safety','question'):
            result=subprocess.check_output(['node','-e',SEGMENT,str(core),mode],input=noise.astype('<f').tobytes())
            noise_clips+=len(json.loads(result))
    print('Quiet speech with reflections',passed,'/ 12, noise-only clips',noise_clips)
    return passed==12 and noise_clips==0


def run(core):
    scenes = [('quiet',.007,.0009,.0009),('rising background',.026,.001,.007),
              ('soft speech',.013,.0035,.0035)]
    phrases = [('I am okay.','okay'),('I need help.','help'),
               ('What are the local events in San Ramon?','events'),('What is two plus three?','math')]
    passed, total = Counter(), Counter()
    for scene, level, initial, after in scenes:
        for speaker in ('Samantha','Rishi','Karen'):
            for text, label in phrases:
                sample = voice(text,speaker)
                # One second of initial background and three seconds to end the turn.
                audio = np.pad(level*sample,(16000,48000))
                noise = np.full_like(audio,initial)
                noise[16000+len(sample)//2:] = after
                audio = audio+np.random.default_rng(2207).normal(size=len(audio))*noise
                total[scene]+=1
                if evaluate(core,audio,label):
                    passed[scene]+=1
                else:
                    print('Miss:',scene,speaker,label)
    for scene in total:
        print(scene,passed[scene],'/',total[scene])
    return passed==total


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core',type=Path,default=ROOT/'monitor-core.js')
    parser.add_argument('--distance',action='store_true')
    args=parser.parse_args()
    test=distance if args.distance else run
    raise SystemExit(0 if test(args.core.resolve()) else 1)
