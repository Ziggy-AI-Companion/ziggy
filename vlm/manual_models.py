"""Public, user-initiated model imports. Inference stays offline.

Only this module contacts model hosts. A search does not start a download and a
completed install does not select a new observer. No token, transcript, profile
or camera data is needed. Partial downloads are never listed.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
from urllib.parse import urljoin, urlparse

from fastapi import HTTPException
from pydantic import BaseModel, Field
import requests

from native_voice.listener import LOCAL_MODELS
from native_voice.local_vad import _MODEL_FILES, _MODEL_REVISION
from model_store import SPECS, discover_imports, locally_ready

HUB = "https://huggingface.co"
SPEECH = {
    "silero": ("snakers4/silero-vad", _MODEL_REVISION, "Silero · speech detection", "About 1 MB"),
    "parakeet": ("mlx-community/parakeet-tdt-0.6b-v3", "ed2b7e8c15f9aaa0b5772e2efb986255eaef7e15",
                 "Parakeet v3 · experimental transcription", "2.51 GB"),
    "qwen_voice": ("mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-4bit", "08c72cad5e2fd0f41730c8bd1f28149585e46361",
                   "Qwen3-TTS · expressive replies", "1.70 GB"),
}
PUBLIC = re.compile(r"mlx-community/[A-Za-z0-9][A-Za-z0-9_.-]{0,110}")
SHA = re.compile(r"[0-9a-f]{40}")
WEIGHT = re.compile(r"model(?:-\d{5}-of-\d{5})?\.safetensors")
SUPPORT = frozenset(("config.json", "generation_config.json", "preprocessor_config.json",
    "processor_config.json", "video_preprocessor_config.json", "tokenizer.json", "tokenizer.model",
    "tokenizer_config.json", "special_tokens_map.json", "vocab.json", "vocab.txt", "tokenizer.vocab",
    "chat_template.json", "configuration.json", "added_tokens.json", "merges.txt", "model.safetensors.index.json", "chat_template.jinja"))
# These redirects serve public Hub objects. Never forward credentials or unpinned filenames.
def fetch(url, *, limit, target=None, checksum=None, progress=None):
    with requests.Session() as client:
        client.trust_env = False
        for _ in range(7):
            u = urlparse(url)
            host = u.hostname or ""
            if (u.scheme != "https" or u.port not in (None,443) or u.username or
                (host not in ("raw.githubusercontent.com","huggingface.co") and
                 not host.endswith((".huggingface.co",".hf.co")))):
                raise ValueError("Unexpected model host")
            with client.get(url, timeout=(6, 30), stream=True, allow_redirects=False,
                            headers={"Accept-Encoding":"identity"}) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError("Incomplete model response")
                count = 0
                digest = hashlib.sha256()
                buf = bytearray()
                stream = target.open("xb") if target else None
                try:
                    for block in response.iter_content(512*1024):
                        count += len(block)
                        if count > limit:
                            raise ValueError("File exceeds the expected size")
                        digest.update(block)
                        if stream:
                            stream.write(block)
                        else:
                            buf.extend(block)
                        if progress:
                            progress(len(block))
                finally:
                    if stream:
                        stream.close()
                if checksum and digest.hexdigest() != checksum:
                    raise ValueError("File failed checksum verification")
                if target:
                    return count
                return json.loads(buf)
    raise ValueError("Too many model redirects")


def search(query):
    from urllib.parse import urlencode
    query = query.strip().removeprefix("mlx-community/")
    if not re.fullmatch(r"[A-Za-z0-9_. -]{0,80}",query):
        raise ValueError("Enter a model name such as Gemma or Qwen")
    params = dict(author="mlx-community", pipeline_tag="image-text-to-text",
                  sort="lastModified", direction=-1, limit=40)
    if query:
        params["search"] = query
    entries = fetch(HUB+"/api/models?"+urlencode(params),limit=2_000_000)
    installed = {s["repo"] for s in SPECS.copy().values() if locally_ready(s)}
    return [dict(repo=m["id"], installed=m["id"] in installed)
            for m in entries if PUBLIC.fullmatch(m.get("id","")) and not m.get("gated")
            and not m.get("private") and not m.get("disabled")]


def package(repo, kind):
    if not PUBLIC.fullmatch(repo):
        raise ValueError("Only public MLX community models are supported")
    pin = "/revision/"+SPEECH[kind][1] if kind in SPEECH else ""
    item = fetch(f"{HUB}/api/models/{repo}{pin}?blobs=true",limit=2_000_000)
    sha = item.get('sha','')
    if (item.get('id') != repo or not SHA.fullmatch(sha) or item.get("gated") or
            item.get("private") or item.get("disabled")):
        raise ValueError("Unavailable or restricted model")
    if kind in SPEECH and sha != SPEECH[kind][1]:
        raise ValueError("Unexpected speech model version")
    if kind == "vision" and item.get("pipeline_tag") not in ("image-text-to-text","visual-question-answering"):
        raise ValueError("Choose an image and text model")
    files = {}
    for row in item["siblings"]:
        name = row["rfilename"]
        short = name.removeprefix("speech_tokenizer/") if kind == "qwen_voice" else name
        weight = WEIGHT.fullmatch(short)
        if not weight and short not in SUPPORT:
            continue
        size = row["size"]
        digest = (row.get('lfs') or {}).get("sha256")
        if type(size) is not int or size < 0 or (not weight and size>100_000_000):
            raise ValueError("Invalid model package")
        if weight and not re.fullmatch(r"[a-f0-9]{64}",digest or ""):
            raise ValueError("Missing weight checksum")
        files[name] = size, digest
    if "config.json" not in files or not any(WEIGHT.fullmatch(x) for x in files):
        raise ValueError("This package is missing a config or safe tensor weights")
    total = sum(n for n,_ in files.values())
    return sha, files, total


def inspect_config(config, kind):
    if not isinstance(config,dict) or config.get('auto_map'):
        raise ValueError("Custom model code is disabled")
    if kind != "vision":
        return
    family = str(config.get("model_type","")).replace("-","_")
    if not re.fullmatch(r"[a-z0-9_]+",family) or not config.get("vision_config"):
        raise ValueError("Unrecognized vision model configuration")
    module = importlib.util.find_spec("mlx_vlm")
    if not module or not (Path(module.origin).parent/"models"/family/"__init__.py").is_file():
        raise ValueError("This architecture needs newer MLX support")


def inspect_model(repo):
    sha, files, total = package(repo, "vision")
    config = fetch(f"{HUB}/{repo}/resolve/{sha}/config.json",limit=2_000_000)
    inspect_config(config, "vision")
    if total > 40_000_000_000:
        raise ValueError("Over the 40 GB trial limit for this 64 GB Mac")
    return dict(repo=repo, revision=sha, size=total, architecture=config["model_type"])


def validate_files(directory, files):
    from safetensors import safe_open
    index = directory/"model.safetensors.index.json"
    if index.exists():
        mapping = json.loads(index.read_text())["weight_map"]
        if not mapping or any(not WEIGHT.fullmatch(v) or v not in files for v in mapping.values()):
            raise ValueError("Missing or invalid model shard")
    elif "model.safetensors" not in files:
        raise ValueError("Missing shard index")
    for name in files:
        if name.endswith(".safetensors"):
            with safe_open(directory/name, framework="np") as weights:
                if not weights.keys():
                    raise ValueError("Empty weights")


class Install(BaseModel):
    kind: str = Field(pattern="^(vision|silero|parakeet|qwen_voice)$")
    repo: str = Field(default="", max_length=140)
    revision: str = Field(default="", max_length=40)
    size: int = Field(default=0,ge=0)


class Library:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = dict(status='idle')
        self.candidates = set()

    def status(self):
        with self.lock:
            return dict(self.state, tools=[dict(kind=k, label=label, size=size,
                         installed=(LOCAL_MODELS/k/"install.json").is_file()) for k,(_,_,label,size) in SPEECH.items()])

    def start(self, body):
        with self.lock:
            if self.state['status'] == 'running':
                raise HTTPException(409, 'A download is already in progress')
            if body.kind == 'vision':
                if (body.repo,body.revision,body.size) not in self.candidates:
                    raise HTTPException(400,'Check the size and version first')
                if any(s['repo']==body.repo and locally_ready(s) for s in SPECS.copy().values()):
                    raise HTTPException(409,'Already in your model list')
            self.state = dict(status='running', name=body.repo if body.kind=='vision' else body.kind,
                              received=0,total=body.size)
        threading.Thread(target=self.run,args=(body,),daemon=True).start()
        return self.status()

    def progress(self,n):
        with self.lock:
            self.state['received']+=n

    def run(self,body):
        try:
            kind = body.kind
            LOCAL_MODELS.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=LOCAL_MODELS) as temp:
                folder = Path(temp)
                if kind == "silero":
                    repo, sha = SPEECH[kind][:2]
                    for name,(path,checksum) in _MODEL_FILES.items():
                        fetch(f"https://raw.githubusercontent.com/{repo}/{sha}/{path}",
                              limit=5_000_000,target=folder/name,checksum=checksum,progress=self.progress)
                    from native_voice.local_vad import SileroVAD
                    SileroVAD(folder)
                else:
                    repo = body.repo if kind=="vision" else SPEECH[kind][0]
                    sha, files, total = package(repo, kind)
                    if kind=="vision" and (sha!=body.revision or total!=body.size):
                        raise ValueError("The model changed. Check its version again.")
                    if shutil.disk_usage(folder).free < total+3_000_000_000:
                        raise ValueError("Insufficient disk space for this model")
                    with self.lock:
                        self.state.update(total=total)
                    for name in sorted(files,key=lambda n:(n!='config.json',n.endswith('.safetensors'))):
                        size, checksum = files[name]
                        dest = folder/name
                        dest.parent.mkdir(exist_ok=True)
                        got = fetch(f"{HUB}/{repo}/resolve/{sha}/{name}",limit=size,
                                    target=dest,checksum=checksum,progress=self.progress)
                        if got != size:
                            raise ValueError("Truncated model file")
                        if name=="config.json":
                            inspect_config(json.loads(dest.read_text()),kind)
                    validate_files(folder, files)
                key = "vision_"+sha if kind=="vision" else kind
                (folder/'install.json').write_text(json.dumps(dict(repo=repo, revision=sha)))
                folder.rename(LOCAL_MODELS/key)
                if kind=="vision":
                    discover_imports()
            with self.lock:
                self.state.update(status='done',kind=kind)
        except Exception as exc:
            detail = str(exc) if type(exc) is ValueError else "Import failed. Check connectivity, disk space and model compatibility."
            with self.lock:
                self.state.update(status='failed',detail=detail)


def register(app):
    library = Library()

    @app.get('/api/library')
    def status():
        return library.status()

    @app.post('/api/library/search')
    def search_models(body: dict):
        try:
            return {"matches":search(str(body.get("query","")))}
        except Exception:
            raise HTTPException(400,"Could not check Hugging Face. Check the model name or connection.")

    @app.post('/api/library/check')
    def check(body: dict):
        try:
            info=inspect_model(str(body.get("repo","")))
        except ValueError as exc:
            raise HTTPException(400,str(exc))
        except Exception:
            raise HTTPException(400,"Could not verify package metadata.")
        with library.lock:
            if len(library.candidates)>100:
                library.candidates.clear()
            library.candidates.add((info['repo'],info['revision'],info['size']))
        return info

    @app.post('/api/library/install')
    def install(body: Install):
        return library.start(body)
