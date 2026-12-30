from datetime import datetime
from evidence_text import explicit_object_query, time_label, spoken_cleanup


def test_explicit_query_preserves_time_and_pronouns_require_model():
    assert explicit_object_query('Where was my smartphone two hours ago?')=='Where was my smartphone two hours ago?'
    assert explicit_object_query('Was it moved previously?') is None
    assert explicit_object_query('Where is my yellow cushion?') is not None


def test_local_time_not_utc_or_machine_metadata():
    stamp=datetime.fromisoformat('2026-10-22T23:24:17+00:00').timestamp()
    assert time_label(stamp,'America/Los_Angeles',stamp+60)=='today at 4:24 PM PDT'
    assert time_label(stamp,'America/Los_Angeles',stamp+86400)=='yesterday at 4:24 PM PDT'
    raw='I last saw it at **2026-10-22T23:24:17.358000+00:00**.'
    assert spoken_cleanup(raw,'America/Los_Angeles',stamp+60)=='I last saw it today at 4:24 PM PDT.'


def test_time_zone_day_boundary_and_dst():
    stamp=datetime.fromisoformat('2026-11-01T08:30:00+00:00').timestamp()
    assert time_label(stamp,'America/Los_Angeles',stamp+3600)=='today at 1:30 AM PDT'
    assert time_label(stamp+3600,'America/Los_Angeles',stamp+3600)=='today at 1:30 AM PST'


def test_precise_observation_time_and_hat_query():
    stamp=datetime.fromisoformat('2026-10-31T18:42:52+00:00').timestamp()
    assert time_label(stamp,'America/Los_Angeles',stamp+60,seconds=True)=='today at 11:42:52 AM PDT'
    assert explicit_object_query('Where did I put my hat?')=='Where did I put my hat?'
