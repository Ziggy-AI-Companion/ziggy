"""Acquire and validate an expanded research set, without touching the app.

The prepared set is a candidate set, not a claim that all catalogue datasets
or the 3,000-example target are available. Synthetic results stay separate.
"""
import csv,hashlib,io,json,random,shutil,tarfile,urllib.request,zipfile,concurrent.futures,time,fcntl
from collections import defaultdict,Counter
from pathlib import Path
from prepare import ROOT,download as base_download
from benchmark import frames_for,atomic_json

REV='83572a37b9e3081df8c06a56874b1d1f2a19386c'
META=ROOT/'data/expanded-metadata'

def download(url,path,limit=2*1024**3):
    part=path.with_suffix(path.suffix+'.part');deadline=time.monotonic()+7200
    while part.exists() and not path.exists():
        if time.monotonic()>deadline:raise RuntimeError('Existing partial download stalled: '+path.name)
        print('Waiting for existing download',path.name,flush=True);time.sleep(30)
    return base_download(url,path,limit)

def get_metadata(url,name):
    path=META/name;download(url,path)
    return json.loads(path.read_text())

def safe_path(base,name):
    p=Path(name)
    if p.is_absolute() or '..' in p.parts:raise ValueError('Unsafe archive member')
    return base/p

def extract(z,member,base):
    p=safe_path(base,member);p.parent.mkdir(parents=True,exist_ok=True)
    if not p.exists():
        tmp=p.with_suffix(p.suffix+'.part')
        with z.open(member) as src,tmp.open('wb') as out:shutil.copyfileobj(src,out)
        tmp.replace(p)
    return p

def row(sid,source,path,target,positive,license,url,**extra):
    return dict(id=sid,source=source,path=str(path.relative_to(ROOT)),target=target,positive=positive,
                split='candidate_test',label_scope='whole_clip' if path.suffix.lower() in ('.mp4','.avi') else 'image',
                license=license,source_url=url,group_id=sid,**extra)

def prepare():
    lock=(ROOT/'manifests/preparation.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX)
    if (ROOT/'manifests/expanded_candidates.json').exists():
        print('Expanded candidate manifest already exists; preserved unchanged.',flush=True);return
    META.mkdir(parents=True,exist_ok=True)
    rng=random.Random(20261023);samples=[];exclusions=[]
    pilot=json.loads((ROOT/'manifests/pilot.json').read_text())
    pilot_ids={s['id'] for s in pilot}
    # Expand both pilot sources while keeping the already inspected clips out.
    ur_jobs=[]
    for kind,count,positive in [('fall',30,True),('adl',40,False)]:
        for n in range(1,count+1):
            sid=f'urfd-{kind}-{n:02}'
            if sid in pilot_ids:continue
            name=f'{kind}-{n:02}-cam0.mp4';path=ROOT/'data/urfd'/name
            ur_jobs.append(('https://fenix.ur.edu.pl/~mkepski/ds/data/'+name,path))
            samples.append(row(sid,'URFD',path,'fall',positive,'CC-BY-NC-SA-4.0','https://fenix.ur.edu.pl/~mkepski/ds/uf.html',domain='staged_real'))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda job:download(*job),ur_jobs))
    for target,archive_name in [('fire','fire_videos.1406.zip'),('smoke','smoke_videos.1407.zip')]:
        with zipfile.ZipFile(ROOT/'data'/archive_name) as z:
            for member in sorted(z.namelist()):
                if Path(member).suffix.lower() not in ('.avi','.mp4','.mpg','.mpeg','.mov'):continue
                folder=Path(member).parts[0]
                if folder not in ('pos','neg'):continue
                sid=f'firesense-{target}-{Path(member).stem}'
                if sid in pilot_ids:continue
                path=extract(z,member,ROOT/'data/firesense'/target)
                s=row(sid,'FIRESENSE',path,target,folder=='pos','CC-BY-4.0','https://zenodo.org/records/836749',domain='real_video')
                s['label_scope']='whole_clip';samples.append(s)
    # Save actual source metadata and verify provider checksums for Zenodo archives.
    for record,filename,local in [('12921216',None,'gmdcsa24.zip'),('7044203','bus-violence.zip','bus-violence.zip')]:
        meta=get_metadata('https://zenodo.org/api/records/'+record,record+'.json')
        file=next(f for f in meta['files'] if filename is None or f['key']==filename)
        p=ROOT/'data'/local;download(file['links']['self'],p,limit=6*1024**3)
        algo,expected=file['checksum'].split(':')
        with p.open('rb') as src:actual=hashlib.file_digest(src,algo).hexdigest()
        if actual!=expected:raise ValueError('Archive checksum mismatch: '+local)
    get_metadata('https://www.kaggle.com/api/v1/datasets/view/sayedgamal99/smoke-fire-detection-yolo','dfire-kaggle.json')
    download('https://raw.githubusercontent.com/gaia-solutions-on-demand/DFireDataset/master/LICENSE',META/'dfire-LICENSE.txt')
    download('https://raw.githubusercontent.com/gaia-solutions-on-demand/DFireDataset/master/README.md',META/'dfire-README.md')
    download('https://www.kaggle.com/api/v1/datasets/download/sayedgamal99/smoke-fire-detection-yolo',ROOT/'data/dfire.zip',limit=6*1024**3)
    with zipfile.ZipFile(ROOT/'data/gmdcsa24.zip') as z:
        for member in sorted(z.namelist()):
            if not member.lower().endswith('.mp4'):continue
            parts=Path(member).parts
            if not ('ADL' in parts or 'Fall' in parts):raise ValueError('Unrecognized GMD class')
            path=extract(z,member,ROOT/'data/gmdcsa24')
            subject=next(p for p in parts if p.startswith('Subject'))
            samples.append(row('gmd-'+subject.replace(' ','_')+'-'+parts[-2]+'-'+Path(member).stem,'GMDCSA24',path,'fall','Fall' in parts,'CC-BY-4.0','https://zenodo.org/records/12921216',subject=subject,domain='staged_real'))
        for member in z.namelist():
            if member.endswith('.csv'):extract(z,member,ROOT/'data/gmdcsa24')
    # New accessible primary source. Its violence label also includes stealing;
    # never misrepresent this as a pure physical-assault ground truth.
    with zipfile.ZipFile(ROOT/'data/bus-violence.zip') as z:
        candidates=defaultdict(list)
        for member in z.namelist():
            if Path(member).suffix.lower() not in ('.avi','.mp4'):continue
            parts=Path(member).parts
            if 'NoViolence' in parts:positive=False
            elif 'Violence' in parts:positive=True
            else:raise ValueError('Unrecognized Bus Violence folder: '+member)
            candidates[positive].append(member)
        for positive,members in candidates.items():
            rng.shuffle(members)
            for member in members[:400]:
                path=extract(z,member,ROOT/'data/bus-violence')
                samples.append(row('bus-'+str(int(positive))+'-'+Path(member).stem,'Bus Violence',path,'violence',positive,'Provider description: noncommercial research; metadata CC-BY-4.0','https://zenodo.org/records/7044203',domain='staged_bus',label_provenance='Provider Violence/NoViolence folder; includes theft; not exclusively physical attack',event_group_status='synchronized views/event identity requires review'))
        for member in z.namelist():
            if member.endswith('.txt'):extract(z,member,ROOT/'data/bus-violence')
    # D-Fire test partition only. Exclude third-party PublicDataset images.
    # Each image appears once even when annotated for both fire and smoke.
    with zipfile.ZipFile(ROOT/'data/dfire.zip') as z:
        names=set(z.namelist());pools=defaultdict(list)
        for member in sorted(names):
            if not member.startswith('data/test/labels/') or not member.endswith('.txt') or 'PublicDataset' in member:continue
            labels={int(line.split()[0]) for line in z.read(member).decode().splitlines() if line.strip()}
            if not labels<={0,1}:raise ValueError('Unexpected YOLO class')
            image=member.replace('/labels/','/images/').replace('.txt','.jpg')
            if image not in names:continue
            pools[tuple(sorted(labels))].append((image,member))
        selected=[]
        # 500 negative images, 250 smoke-only, 250 with fire. Report target separately.
        for key,n in [((),500),((0,),250)]:
            rng.shuffle(pools[key]);selected.extend((x,key) for x in pools[key][:n])
        fire=pools[(1,)]+pools[(0,1)];rng.shuffle(fire)
        for image,label in fire[:250]:
            labs=tuple(sorted({int(x.split()[0]) for x in z.read(label).decode().splitlines() if x.strip()}));selected.append(((image,label),labs))
        for index,((image,label),labels) in enumerate(selected):
            target='fire' if 1 in labels else 'smoke' if 0 in labels else ('fire' if index%2 else 'smoke')
            path=extract(z,image,ROOT/'data/dfire');extract(z,label,ROOT/'data/dfire')
            samples.append(row('dfire-'+Path(image).stem,'D-Fire',path,target,bool(labels),'CC0 collection; original-image rights retained; no article frame reuse assumed','https://github.com/gaia-solutions-on-demand/DFireDataset',domain='real_image',label_provenance='YOLO names smoke=0 fire=1; original test partition',all_labels=dict(fire=1 in labels,smoke=0 in labels)))
    # Supplement, explicitly synthetic: independent video paths, not annotation rows.
    base='https://huggingface.co/datasets/simplexsigil2/omnifall/resolve/'+REV+'/'
    for name in ['README.md','LABELS.md','STRUCTURE.md','labels/of-syn.csv']:
        download(base+name,ROOT/'data/omnifall-metadata'/name)
    annotated=defaultdict(list)
    for r in csv.DictReader((ROOT/'data/omnifall-metadata/labels/of-syn.csv').open()):annotated[r['path']].append(r)
    pools=defaultdict(list)
    for key,rs in annotated.items():pools[any(int(r['label'])==1 for r in rs)].append(key)
    wanted={}
    for positive,keys in pools.items():
        rng.shuffle(keys)
        for key in keys[:400]:wanted[key]=positive
    archive=ROOT/'data/omnifall-synthetic_av1.tar';download(base+'data_files/omnifall-synthetic_av1.tar',archive,limit=11*1024**3)
    with archive.open('rb') as src:
        if hashlib.file_digest(src,'sha256').hexdigest()!='c1f7b3beeedf2ffbdb3a3c131da512ceef0d788a93aac93c656b3978a945f13a':raise ValueError('OmniFall archive checksum mismatch')
    with tarfile.open(archive) as tar:
        for member in tar:
            if not member.isfile() or not member.name.endswith('.mp4'):continue
            key='/'.join(Path(member.name).with_suffix('').parts[-2:])
            if key not in wanted:continue
            path=safe_path(ROOT/'data/omnifall-synthetic',key+'.mp4');path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():
                with tar.extractfile(member) as src,path.open('wb') as out:shutil.copyfileobj(src,out)
            rs=annotated[key]
            samples.append(row('ofsyn-'+key.replace('/','-'),'OmniFall Synthetic',path,'fall',wanted[key],'See pinned OmniFall card; noncommercial research','https://huggingface.co/datasets/simplexsigil2/omnifall',domain='synthetic',revision=REV,label_provenance='Any temporally annotated class 1 in full video; not inferred from filename',camera_distance=rs[0]['camera_distance']))
    # Validate every selected input, exact dedup, and conservative near-image dedup.
    seen={};image_hashes=[];valid=[]
    for i,sample in enumerate(samples):
        try:
            p=ROOT/sample['path']
            with p.open('rb') as src:digest=hashlib.file_digest(src,'sha256').hexdigest()
            if digest in seen:raise ValueError('Exact duplicate of '+seen[digest])
            images,times=frames_for(sample)
            if sample['label_scope']=='image':
                pixels=list(images[0].convert('L').resize((9,8)).getdata())
                dh=sum((pixels[y*9+x]>pixels[y*9+x+1])<<(y*8+x) for y in range(8) for x in range(8))
                if any((dh^other).bit_count()<=3 for other in image_hashes):raise ValueError('Near-image duplicate by dHash; conservative exclusion')
                image_hashes.append(dh)
            seen[digest]=sample['id'];sample.update(sha256=digest,sample_timestamps=times);valid.append(sample)
        except Exception as e:exclusions.append(dict(id=sample['id'],reason=str(e)))
        if i%100==0:print('Validated',i,'of',len(samples),flush=True)
    rng.shuffle(valid)
    atomic_json(ROOT/'manifests/expanded_candidates.json',valid)
    atomic_json(ROOT/'manifests/expanded_exclusions.json',exclusions)
    atomic_json(ROOT/'manifests/expanded_preparation.json',dict(status='candidate_set_prepared',count=len(valid),by_source=dict(Counter(s['source'] for s in valid)),exclusions=len(exclusions),full_benchmark_complete=False,
        pending=['human/source event-group review for Bus Violence','holdout freeze after corrected pilot','sparks access and labels','additional real fall domains','continuous replay','blinded evidence review']))
    print('Prepared',len(valid),'candidates. Not yet a frozen 3000-example benchmark.',flush=True)

if __name__=='__main__':prepare()
