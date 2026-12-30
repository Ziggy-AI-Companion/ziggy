"""Pinned public weights; no private media or prompts are sent to the Hub."""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
SPECS = json.loads((ROOT / "models.json").read_text())


def discover_imports():
    """Only completed local installations appear in the browser selectors."""
    for file in (ROOT/'models'/'native').glob('vision_*/install.json'):
        try:
            spec = json.loads(file.read_text())
            sha = spec["revision"]
            if not re.fullmatch('[0-9a-f]{40}',sha) or file.parent.name!="vision_"+sha:
                continue
            if not re.fullmatch(r'mlx-community/[A-Za-z0-9_.-]+',spec["repo"]):
                continue
            if not (file.parent/"config.json").is_file() or not any(file.parent.glob("model*.safetensors")):
                continue
            key = next((k for k, row in SPECS.copy().items() if row["repo"]==spec["repo"] and row["revision"]==sha),file.parent.name)
            SPECS[key] = dict(repo=spec["repo"],revision=sha,
                                           local_path=str(file.parent.relative_to(ROOT)))
        except (OSError,TypeError,KeyError,ValueError):
            continue


discover_imports()


def ensure_model(key="live", offline=True):
    from huggingface_hub import snapshot_download
    spec = SPECS[key]
    # Reuse the pinned benchmark download; never duplicate several GB of weights.
    local = ROOT / spec.get("local_path", "__no_local_model__")
    if key.startswith("vision_") or spec.get("local_path","").startswith("models/native/vision_"):
        if not (local / 'install.json').is_file():
            raise ValueError("Model installation is incomplete")
        return str(local)
    index = local / "model.safetensors.index.json"
    # MLX conversions may retain the upstream index after consolidating and
    # renaming tensors. Validate the actual safetensors container in that case.
    consolidated = local / "model.safetensors"
    if consolidated.is_file() and (local / "config.json").is_file():
        from safetensors import safe_open
        with safe_open(consolidated, framework="numpy") as weights:
            names = weights.keys()
            if any(n.startswith("language_model.") for n in names) and any(n.startswith("vision_tower.") for n in names):
                return str(local)
    if index.is_file() and (local / "config.json").is_file():
        shards = set(json.loads(index.read_text())["weight_map"].values())
        if shards and all((local / name).is_file() for name in shards):
            return str(local)
    # No downloaded Python or pickle code; use the installed MLX implementation.
    return snapshot_download(
        spec["repo"], revision=spec["revision"], local_files_only=True,
        allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.jinja", "*.tiktoken"],
        max_workers=3,
    )


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=SPECS, nargs="?", default="live")
    args = parser.parse_args()
    print(ensure_model(args.model))

def locally_ready(spec):
    """Cheap, disk-only preflight. Do not evict the running model for missing files."""
    local = ROOT/spec['local_path'] if spec.get('local_path') else (
        Path(os.environ['HF_HOME'])/'hub'/('models--'+spec['repo'].replace('/','--'))/'snapshots'/spec['revision'])
    try:
        if not (local/'config.json').is_file():
            return False
        if (local/'model.safetensors').is_file():
            return True
        # MLX conversions sometimes retain an upstream index for 18 shards
        # after re-packing into four. Check the actual complete sequence.
        files = set(local.glob("model-?????-of-?????.safetensors"))
        count = len(files)
        return bool(count) and all((local/f"model-{i:05d}-of-{count:05d}.safetensors").is_file()
                                   for i in range(1,count+1))
    except (OSError, TypeError, ValueError, KeyError):
        return False
