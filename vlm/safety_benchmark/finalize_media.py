"""Verify official archive class folders and build a balanced development manifest."""
import json,zipfile,random,hashlib,shutil
from pathlib import Path
from benchmark import ROOT,frames_for

def main():
    rng=random.Random(20261022)
    samples=json.loads((ROOT/'manifests/urfd.json').read_text())
    for target,archive_name,size in [('fire','fire_videos.1406.zip',622676845),('smoke','smoke_videos.1407.zip',197589846)]:
        archive=ROOT/'data'/archive_name
        if not archive.exists() or archive.stat().st_size!=size:raise RuntimeError('Download incomplete: '+archive_name)
        with zipfile.ZipFile(archive) as z:
            bad=z.testzip()
            if bad:raise RuntimeError('Archive CRC failure: '+bad)
            for folder,positive in [('pos',True),('neg',False)]:
                members=sorted(x for x in z.namelist() if Path(x).parts[0]==folder and Path(x).suffix.lower() in ['.avi','.mp4','.mpg','.mpeg','.mov'])
                if not members:raise RuntimeError('Expected verified pos/neg folders missing: '+archive_name)
                selected=sorted(rng.sample(members,min(10,len(members))))
                for member in selected:
                    if '..' in Path(member).parts or Path(member).is_absolute():raise RuntimeError('Unsafe archive path')
                    path=ROOT/'data/firesense'/target/member
                    path.parent.mkdir(parents=True,exist_ok=True)
                    if not path.exists():
                        with z.open(member) as src,path.open('wb') as dst:shutil.copyfileobj(src,dst)
                    samples.append(dict(id=f'firesense-{target}-{Path(member).stem}',source='FIRESENSE',split='development',path=str(path.relative_to(ROOT)),target=target,positive=positive,label_scope='whole_clip',label_provenance='Original archive '+folder+' folder',license='CC-BY-4.0',source_url='https://zenodo.org/records/836749'))
    seen={};valid=[];excluded=[]
    for sample in samples:
        with (ROOT/sample['path']).open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
        if digest in seen and seen[digest]!=sample['target']:raise RuntimeError('Cross-target duplicate needs review: '+sample['id'])
        if digest in seen:raise RuntimeError('Duplicate clip: '+sample['id'])
        seen[digest]=sample['target'];sample['sha256']=digest
        try:
            images,times=frames_for(sample)
            if len(images)<2:raise RuntimeError('Video decoded fewer than two frames')
        except Exception as exc:
            excluded.append(dict(id=sample['id'],path=sample['path'],reason=str(exc)))
            continue
        sample['sample_timestamps']=times
        valid.append(sample)
    (ROOT/'manifests/media_exclusions.json').write_text(json.dumps(excluded,indent=2))
    samples=valid
    if len(samples)<40:raise RuntimeError('Too few valid pilot clips; review exclusions')
    rng.shuffle(samples)
    (ROOT/'manifests/pilot.json').write_text(json.dumps(samples,indent=2))
    cosmos=ROOT/'models/cosmos-reason1-7b/model.safetensors'
    if not cosmos.exists() or not (ROOT/'manifests/cosmos.json').exists():raise RuntimeError('Cosmos download incomplete')
    (ROOT/'manifests/READY').write_text('Development pilot media verified. GPU execution and full evaluation pending.\n')
    print('READY:',len(samples),'verified development samples. No inference run.')

if __name__=='__main__':main()
