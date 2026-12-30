import json
from dataset_rag import DatasetRAG

def test_all_sources_have_positive_and_negative_references():
    r=DatasetRAG();assert r.error is None
    assert len(r.cards)==24
    assert len({c['source'] for c in r.cards})==6
    for source in {c['source'] for c in r.cards}:
        assert {c['positive'] for c in r.cards if c['source']==source}=={True,False}
    assert all(c['reference_only'] and c['split']=='development' for c in r.cards)

def test_retrieval_bounded_balanced_and_no_extra_inference():
    r=DatasetRAG();cards=r.retrieve('A seated person falls from a chair and lies on the floor.')
    assert 1<len(cards)<=4
    assert {c['positive'] for c in cards}=={True,False}
    assert all(c['target']=='fall' for c in cards)
    assert all('sha256' not in c for c in cards) # provenance stays in catalogue, not prompt bloat
    assert r.retrieve('')==[]

def test_invalid_or_missing_catalogue_fails_closed(tmp_path):
    p=tmp_path/'cards.json';assert DatasetRAG(p).error
    p.write_text(json.dumps({'version':1,'examples':[{'split':'test','reference_only':True,'positive':True}]}))
    assert DatasetRAG(p).error
