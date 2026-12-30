import pytest
from model_runtime import ModelProfile, load_profile, role_engine


def test_profile_deduplicates_shared_weights():
    loaded = []
    def loader(path, **kwargs):
        loaded.append((path, kwargs))
        return object(), object()
    engine = load_profile(ModelProfile('split', 'balanced', 'balanced'), loader, lambda key:key)
    assert len(loaded) == 1
    assert loaded[0][1] == {'trust_remote_code': False}
    assert role_engine(engine, 'vision') is role_engine(engine, 'conversation')


def test_split_loads_two_swappable_roles():
    engine = load_profile(ModelProfile(), lambda path,**kw:(path, object()), lambda key:key)
    assert role_engine(engine,'vision')['model'] == 'cosmos'
    assert role_engine(engine,'conversation')['model'] == 'balanced'


def test_invalid_profile_rejected_before_loading():
    with pytest.raises(ValueError):
        load_profile(ModelProfile(vision='untrusted-repo'), lambda *a:pytest.fail('loaded'))


def test_partial_profile_is_never_returned():
    count = []
    def loader(*args, **kwargs):
        count.append(1)
        if len(count)==2:
            raise RuntimeError('Allocation failed')
        return object(), object()
    with pytest.raises(RuntimeError, match='Allocation failed'):
        load_profile(ModelProfile(), loader, lambda key:key)
