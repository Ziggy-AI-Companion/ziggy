"""Isolated, resumable preparation. Never imports or modifies the application."""
from pathlib import Path
import os,json,hashlib,time,urllib.request,zipfile,shutil,random
ROOT=Path(__file__).resolve().parent
os.environ['HF_HOME']=str(ROOT/'.hf-cache')
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['HF_HUB_DISABLE_XET']='1'
COSMOS_REV='9921dabe46e862b71f299cc6948fa78ae8a0261e'

def download(url,path,limit=2*1024**3):
    if path.exists() and path.stat().st_size: return
    path.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(ROOT).free<30*1024**3: raise RuntimeError('Less than 30 GiB free; download stopped')
    part=path.with_suffix(path.suffix+'.part')
    print('Downloading',path.name,flush=True)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url,timeout=60) as src,part.open('wb') as out:
                total=0
                while chunk:=src.read(1024*1024):
                    total+=len(chunk)
                    if total>limit: raise RuntimeError('Download exceeds per-file limit')
                    out.write(chunk)
            part.replace(path)
            digest=hashlib.file_digest(path.open('rb'),'sha256').hexdigest()
            with (ROOT/'manifests'/'downloads.jsonl').open('a') as log:
                log.write(json.dumps(dict(path=str(path.relative_to(ROOT)),url=url,bytes=total,sha256=digest,time=time.time()))+'\n')
            return
        except Exception:
            if attempt==2:raise
            time.sleep(2)

def main():
    for d in ['data','models','manifests','logs','results']:(ROOT/d).mkdir(exist_ok=True)
    # Official-source RGB clips: a reproducible development pilot, not the final test split.
    samples=[]
    rng=random.Random(20261022)
    for kind,count,label in [('fall',30,True),('adl',40,False)]:
        ids=sorted(rng.sample(range(1,count+1),10))
        for n in ids:
            filename=f'{kind}-{n:02}-cam0.mp4'
            path=ROOT/'data'/'urfd'/filename
            download('https://fenix.ur.edu.pl/~mkepski/ds/data/'+filename,path)
            samples.append(dict(id=f'urfd-{kind}-{n:02}',source='URFD',split='development',path=str(path.relative_to(ROOT)),target='fall',positive=label,label_scope='whole_clip',license='CC-BY-NC-SA-4.0; noncommercial research',source_url='https://fenix.ur.edu.pl/~mkepski/ds/uf.html'))
    (ROOT/'manifests'/'urfd.json').write_text(json.dumps(samples,indent=2))
    for name in ['fire_videos.1406.zip','smoke_videos.1407.zip']:
        path=ROOT/'data'/name
        download('https://zenodo.org/api/records/836749/files/'+name+'/content',path)
        # Only inspect first; labels and original split must be verified before evaluation.
        with zipfile.ZipFile(path) as archive:
            (ROOT/'manifests'/(name+'.contents.json')).write_text(json.dumps([dict(name=x.filename,bytes=x.file_size) for x in archive.infolist()],indent=2))
    print('Downloading pinned Cosmos weights into benchmark-only directory',flush=True)
    from huggingface_hub import snapshot_download
    snapshot_download('mlx-community/Cosmos-Reason1-7B-4bit',revision=COSMOS_REV,local_dir=ROOT/'models'/'cosmos-reason1-7b',allow_patterns=['*.json','*.safetensors','*.txt','*.md','*.jinja','*.model'],max_workers=2)
    (ROOT/'manifests'/'cosmos.json').write_text(json.dumps(dict(repo='mlx-community/Cosmos-Reason1-7B-4bit',revision=COSMOS_REV,path='models/cosmos-reason1-7b'),indent=2))
    print('Preparation finished. No GPU evaluation has run.',flush=True)

if __name__=='__main__':main()
