"""Report benchmark-only storage. Never deletes files or follows symlinks."""
from pathlib import Path
import os,json
root=Path(__file__).resolve().parent
items=[]
for child in sorted(root.iterdir()):
    total=0;count=0
    if child.is_symlink():continue
    if child.is_dir():
        for directory,dirs,files in os.walk(child,followlinks=False):
            dirs[:]=[d for d in dirs if not (Path(directory)/d).is_symlink()]
            for name in files:
                p=Path(directory)/name
                if not p.is_symlink():total+=p.stat().st_size;count+=1
    else:total=child.stat().st_size;count=1
    items.append(dict(path=str(child.relative_to(root)),bytes=total,files=count))
(root/'manifests/cleanup_inventory.json').write_text(json.dumps(items,indent=2))
for x in items:print(f'{x["path"]:30} {x["bytes"]/1024**3:8.3f} GiB {x["files"]:7} files')
print('Preserve results and manifests first. Existing app models are outside this benchmark directory. No files deleted.')
