"""Save an immutable local source checkpoint; never archive model weights, logs or videos."""
import datetime,hashlib,json,sys,tarfile,tempfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def snap():
    legacy=ROOT/'checkpoints/vlm-cosmos-qwen-pre-retrieval-2026-11-08.tar.gz'
    with tarfile.open(legacy) as t: names={m.name for m in t if m.isfile()}
    for folder in ['vlm','vlm/tests','live_fall_test','live_observation','test_cycle']:
        for p in (ROOT/folder).iterdir():
            if p.is_file() and not p.is_symlink() and (p.suffix in {'.py','.js','.command','.md','.json','.lock','.toml'} or p.name=='index.html') and p.name not in {'watch-state.js','previous-five.js','index.html'}:
                names.add(str(p.relative_to(ROOT)))
    names.add('test_cycle/tracker.template')
    blobs={n:(ROOT/n).read_bytes() for n in sorted(names) if (ROOT/n).is_file()}
    inventory={n:hashlib.sha256(b).hexdigest() for n,b in blobs.items()}
    manifest=json.dumps(inventory,sort_keys=True,indent=2).encode()
    short=hashlib.sha256(manifest).hexdigest()[:12];day=datetime.date.today().isoformat()
    dst=ROOT/'checkpoints'/f'vlm-cycle-{day}-{short}.tar.gz'
    if not dst.exists():
        import io
        with tempfile.NamedTemporaryFile(dir=dst.parent,delete=False) as tmp:temp=Path(tmp.name)
        try:
            with tarfile.open(temp,'w:gz') as t:
                for n,b in blobs.items():
                    info=t.gettarinfo(str(ROOT/n),arcname=n);info.size=len(b);t.addfile(info,io.BytesIO(b))
                info=tarfile.TarInfo('SOURCE-MANIFEST.json');info.size=len(manifest);t.addfile(info,io.BytesIO(manifest))
            os.link(temp,dst);dst.chmod(0o444)
        finally:temp.unlink(missing_ok=True)
    with tarfile.open(dst) as t:
        assert json.load(t.extractfile('SOURCE-MANIFEST.json'))==inventory
        assert all(hashlib.sha256(t.extractfile(n).read()).hexdigest()==v for n,v in inventory.items())
    h=hashlib.sha256(dst.read_bytes()).hexdigest()
    dst.with_suffix('.gz.sha256').write_text(h+'  '+dst.name+'\n')
    return {'date':day,'checkpoint':dst.name,'checksum':h,'files':len(inventory)}
if __name__=='__main__':print(json.dumps(snap(),indent=2))
