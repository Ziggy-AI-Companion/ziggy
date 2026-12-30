import json
import numpy as np
from safetensors.numpy import save_file
import model_store


def test_consolidated_mlx_weights_reused_despite_stale_upstream_index(tmp_path, monkeypatch):
    local=tmp_path/'cosmos'; local.mkdir()
    (local/'config.json').write_text('{}')
    (local/'model.safetensors.index.json').write_text(json.dumps({'weight_map':{'upstream.key':'missing-shard.safetensors'}}))
    save_file({'language_model.layer.weight':np.zeros(1),'vision_tower.layer.weight':np.zeros(1)},local/'model.safetensors')
    monkeypatch.setattr(model_store,'ROOT',tmp_path)
    monkeypatch.setattr(model_store,'SPECS',{'test':{'local_path':'cosmos','repo':'unused','revision':'unused'}})
    assert model_store.ensure_model('test',offline=True)==str(local)
