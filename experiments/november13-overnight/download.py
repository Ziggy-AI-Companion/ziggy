"""Fetch pinned public model files to the overnight experiment's own cache."""
import json, os, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
CACHE = HERE/'results'/'hf'
os.environ.update(HF_HOME=str(CACHE), HF_HUB_DISABLE_TELEMETRY='1', HF_XET_NUM_CONCURRENT_RANGE_GETS='4')
from huggingface_hub import snapshot_download
for key, spec in json.loads((HERE/'models.json').read_text()).items():
    for attempt in range(3):
        try:
            print('Downloading', key, flush=True)
            path = snapshot_download(spec['repo'], revision=spec['revision'], max_workers=3,
                                     allow_patterns=['*.json','*.safetensors','*.txt','*.model','*.jinja','*.tiktoken'])
            (HERE/'results'/f'{key}.ready').write_text(path)
            print('Cached', key, flush=True)
            break
        except Exception as exc:
            print(key, type(exc).__name__, str(exc).split('?')[0][:180], flush=True)
            time.sleep(3)
