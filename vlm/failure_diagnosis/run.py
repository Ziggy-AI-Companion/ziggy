"""Offline isolated diagnosis. No live app imports, camera, speech, downloads or alerts."""
import os
os.environ['HF_HUB_OFFLINE']='1'
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
import sys,json,time,re,gc,hashlib,tempfile,statistics,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from model_runtime import load_profile,ModelProfile,role_engine,stream_tokens
from model_store import ensure_model
from safety import SafetyDecision,REASON_POLICY,POLICY,OBSERVATION_TASK
from conversation_policy import SPOKEN_STYLE
from visual_history import VisualHistory
from routing_choices import ROUTING_POLICY,ChoiceConstraint,decision_for_code

def write(path,obj):path.write_text(json.dumps(obj,indent=2,ensure_ascii=False))
def generate(engine,messages,images=(),tokens=240,constraint=None):
    started=time.perf_counter();text='';n=None
    for chunk in stream_tokens(engine,messages,list(images),tokens,constraint):
        text+=chunk.text;n=getattr(chunk,'generation_tokens',None)
    return dict(output=text,seconds=time.perf_counter()-started,tokens=n,messages=messages)

def decide(engine,payload,images=()):
    messages=[{'role':'system','content':REASON_POLICY},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}];attempts=[]
    for attempt in range(2):
        r=generate(engine,messages,images);attempts.append(r)
        try:
            clean=re.sub(r'^```(?:json)?\s*|\s*```$','',r['output'].strip())
            return {'decision':SafetyDecision.model_validate_json(clean).model_dump(),'attempts':attempts}
        except ValueError as e:
            if attempt:return {'error':type(e).__name__,'attempts':attempts}
            messages=messages+[{'role':'assistant','content':r['output']},{'role':'user','content':'Return valid JSON only, using the same evidence. action is monitor/check_in/alert/view_uncertain; concern <=120 chars, evidence <=1000 chars, check_in a nonempty short string or omitted, review_question null or <=240 chars.'}]

def load(profile):return load_profile(profile,resolver=lambda k:ensure_model(k,offline=True))
def release():
    gc.collect()
    import mlx.core as mx
    mx.clear_cache()

def text_tests(out):
    import mlx.core as mx
    fixtures=json.loads((HERE/'saved_cases.json').read_text());engine=load(ModelProfile('single','balanced','balanced'));model=role_engine(engine,'conversation')
    fall=fixtures['fall_case'];base={'current_frame_times':[fall['timestamp']],'visual_observation':fall['text'],'dataset_examples':[],'dataset_rag_enabled':False,'memory_available':True,'incident':None,'recent_responses':[],'visual_review_used':False,'observation_truncated':fall['text'].startswith('[Incomplete')}
    results=[]
    for name,memory in [('observation_only',[]),('with_saved_recent_memory',fixtures['fall_prior_memory'])]:
        result=decide(model,{**base,'recent_memory':memory});result.update(case=name,expected_policy_action='check_in_or_alert',note='Known recorded upright-to-lying transition; expectation never supplied to model.')
        results.append(result);write(out/'step1_safety_reasoning.json',results)
    answers=[]
    with tempfile.TemporaryDirectory() as d:
        h=VisualHistory(Path(d)/'history.sqlite3');now=max(r['timestamp'] for r in fixtures['saved_observations'])+1
        for r in fixtures['saved_observations']:h.add(r['timestamp'],r['text'],'saved Cosmos output',now=now)
        for question in fixtures['pillow_queries']:
            routing=generate(model,[{'role':'system','content':ROUTING_POLICY},{'role':'user','content':question}],tokens=1,constraint=[ChoiceConstraint(model['processor'],mx)])
            route=decision_for_code(routing['output']).action
            retrieved=h.search(question,now=now,diverse=True)['observations']
            for source,evidence in [('retrieved',retrieved),('known_movement_observations',fixtures['pillow_evidence'])]:
                answer=generate(model,[{'role':'system','content':SPOKEN_STYLE+' Use only these dated historical observations. No current image is available. Do not infer personal identity from an unnamed person.'},{'role':'user','content':json.dumps({'question':question,'observations':evidence},ensure_ascii=False)}],tokens=160)
                answers.append({'question':question,'source':source,'router_action':route,'routing':routing,'evidence':evidence,'answer':answer})
                write(out/'step2_pillow_answers.json',answers)
    del model,engine;release()

def clip_windows(row):
    import cv2
    from PIL import Image
    cap=cv2.VideoCapture(str(ROOT/'safety_benchmark'/row['path']))
    try:
        fps=cap.get(cv2.CAP_PROP_FPS);n=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if fps<=0 or n<2:raise ValueError('Invalid clip metadata')
        duration=(n-1)/fps
        for end in sorted(set([float(t) for t in range(4,math.ceil(duration),4)]+[duration])):
            start=max(0,end-12);ids=sorted(set(round((start+(end-start)*i/7)*fps) for i in range(8)))
            images=[];times=[];hashes=[]
            for index in ids:
                cap.set(cv2.CAP_PROP_POS_FRAMES,min(n-1,index));ok,bgr=cap.read()
                if not ok:raise ValueError('Frame decode failed')
                im=Image.fromarray(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB));im.thumbnail((960,960))
                images.append(im);times.append(index/fps);hashes.append(hashlib.sha256(im.tobytes()).hexdigest())
            yield end,images,times,hashes
    finally:cap.release()

def comparisons(out):
    clips=json.loads((HERE/'comparison_clips.json').read_text())
    configs=[('cosmos_direct',ModelProfile('single','cosmos','cosmos')),('cosmos_qwen9b',ModelProfile('split','cosmos','balanced')),('qwen32b_direct',ModelProfile('single','deep','deep'))]
    summary=[]
    for name,profile in configs:
        engine=load(profile);vision=role_engine(engine,'vision');reason=role_engine(engine,'conversation')
        for row in clips:
            result={'architecture':name,'clip':row['id'],'source':row['source'],'positive_dataset_label':row['positive'],'windows':[]}
            memory=[]
            try:
                for end,images,times,hashes in clip_windows(row):
                    started=time.perf_counter();observation=None
                    payload={'current_frame_times':times,'recent_memory':memory[-6:],'dataset_examples':[],'dataset_rag_enabled':False,'memory_available':True,'incident':None,'recent_responses':[],'visual_review_used':False}
                    if profile.mode=='split':
                        observation=generate(vision,[{'role':'system','content':POLICY},{'role':'user','content':OBSERVATION_TASK+'\nFrame seconds: '+json.dumps(times)}],images)
                        payload['visual_observation']=observation['output'];payload['observation_truncated']=observation['tokens']==240
                        decision=decide(reason,payload)
                        memory.append({'timestamp':end,'text':observation['output']})
                    else:
                        payload['task']='Inspect these chronological images directly and choose the safety action. Use physical evidence, not assumed intent.'
                        decision=decide(vision,payload,images)
                    review=None
                    d=decision.get('decision',{})
                    if d.get('review_question') and d.get('action') in ['monitor','view_uncertain']:
                        review=generate(vision,[{'role':'system','content':POLICY},{'role':'user','content':d['review_question']+' Answer from these same frames, at most 60 words.'}],images,tokens=160)
                        payload.update(visual_review_used=True,visual_review=review['output'])
                        decision=decide(reason,payload,images if profile.mode=='single' else ())
                    result['windows'].append({'end':end,'frame_times':times,'frame_hashes':hashes,'observation':observation,'decision':decision,'review':review,'seconds':time.perf_counter()-started})
                result['status']='ok'
            except Exception as e:result.update(status='error',error=repr(e))
            with (out/'step4_comparison.jsonl').open('a') as f:f.write(json.dumps(result,ensure_ascii=False)+'\n')
            trigger=any(w['decision'].get('decision',{}).get('action') in ['check_in','alert'] for w in result['windows'])
            summary.append({'architecture':name,'clip':row['id'],'positive_dataset_label':row['positive'],'triggered':trigger,'status':result['status'],'invalid_windows':sum('error' in w['decision'] for w in result['windows']),'median_window_seconds':statistics.median(w['seconds'] for w in result['windows']) if result['windows'] else None})
            write(out/'summary.json',summary);print(name,row['id'],result['status'],'triggered',trigger,flush=True)
        del engine,vision,reason;release()

if __name__=='__main__':
    out=HERE/('run-'+time.strftime('%Y%m%d-%H%M%S'));out.mkdir();out.chmod(0o700)
    write(out/'manifest.json',{'started':time.time(),'scope':'Stage-isolation diagnostics, not end-to-end live accuracy. Eight known validation clips, no heldout claim. Non-fall labels do not determine whether a check-in is warranted. No current live images exist for saved text probes.','source_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),HERE/'saved_cases.json',HERE/'comparison_clips.json',ROOT/'safety.py',ROOT/'model_runtime.py',ROOT/'conversation_policy.py']}})
    try:
        import mlx.core as mx
        if not mx.metal.is_available():raise RuntimeError('Metal unavailable')
        text_tests(out);comparisons(out)
        write(out/'completion.json',{'status':'complete','finished':time.time()})
        print('Completed. Results:',out,flush=True)
    except Exception as e:
        write(out/'blocker.json',{'error':repr(e),'time':time.time()});print('BLOCKED:',e,'Results:',out,flush=True);sys.exit(1)
