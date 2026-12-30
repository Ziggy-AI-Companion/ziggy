"""Separate optional test of enforcing the existing safety-response contract in generation."""
import tarfile, tempfile, time, os
from pathlib import Path
import campaign as c

def main():
    p=c.read(c.OUT/'protocol.json')
    if time.time()>p['deadline']-600:return
    folder=c.OUT/'format-trial';folder.mkdir(exist_ok=True)
    selected=[]
    for row in p['groups']['screen']:
        if row['id'] in {'urfd-fall-20','gmd-Subject_4-Fall-02','urfd-adl-30','fire-posVideo10.869','smoke-testpos09.825'}:
            selected.append(row)
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        with tarfile.open(c.OUT/'test-app.tar.gz') as tar:tar.extractall(tmp,filter='data')
        app=tmp/'vlm/app.py';code=app.read_text()
        old='tokens=256;constraint=None'
        assert code.count(old)==1
        schema={"type":"object","properties":{
            "person_down":{"type":"boolean"},"loss_of_support":{"type":"boolean"},
            "observation":{"type":"string","minLength":1,"maxLength":220},
            "kind":{"enum":["fall","environment","interaction","other"]},
            "action":{"enum":["monitor","soft","check_in","alert","view_uncertain"]},
            "relation":{"enum":["same","distinct","unknown"]},"new_event":{"type":"boolean"}},
            "additionalProperties":False}
        schema['required']=list(schema['properties'])
        new='from mlx_vlm.structured import build_json_schema_logits_processor\n            tokenizer=getattr(selected["processor"], "tokenizer", selected["processor"])\n            tokens=256;constraint=[build_json_schema_logits_processor(tokenizer,'+repr(schema)+')]'
        app.write_text(code.replace(old,new))
        archive=folder/'schema-trial.tar.gz'
        with tarfile.open(archive,'w:gz') as tar:tar.add(tmp/'vlm',arcname='vlm')
    c.run.ARCHIVE=archive
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    c.run.continuous.GAP=c.continuous_rgb.GAP=60
    c.run.continuous.make_feed=c.continuous_rgb.make_feed;c.run.continuous.WATCH=c.continuous_rgb.WATCH
    c.run.continuous.summarize=c.continuous_rgb.summarize;c.run.watch=lambda *a,**kw:None
    for pair in [('gemma26','gptoss'),('cosmos','balanced')]:
        if time.time()>p['deadline']-460:break
        f=folder/'-'.join(pair);f.mkdir(exist_ok=True)
        if (f/'report.json').exists():continue
        try:
            result=c.run.runclip(selected[0],f,sequence=selected,frozen=True,vision_profile=pair[0],conversation_profile=pair[1],monitor_reply_audio=False)
            c.save(f/'report.json',result)
        except Exception as ex:c.save(f/'failure.json',dict(error=repr(ex)))
if __name__=='__main__':main()
