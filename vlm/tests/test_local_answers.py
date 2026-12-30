"""Public lookups build fresh queries. Never use the owner's settings or network."""
from types import SimpleNamespace

import pytest

import app
import gemini_fallback as g


def lookup(text, *history, city="San Ramon, CA"):
    return g.local_public_lookup(text, city, "2026-12-22", history)


@pytest.mark.parametrize("question", [
    "SIGGING! What's the weather today?",
    "I thought you already have my location as San Ramon California. Why are you not telling me the local weather?",
    "Tell me about the weather outside.",
    "How's the weather in my area?",
    "Ziggy, what's the local weather?",
    "What's the weather like at my saved location?",
])
def test_weather_uses_only_city_and_date(question):
    assert lookup(question) == "Weather forecast in San Ramon, CA for today. Current local date: 2026-12-22."


def test_city_override_correction_and_names():
    q = "What's a fun thing to do in Dublin for a sweet treat?"
    correction = "I'm talking about Dublin, California and not Dublin, Ireland."
    names = "I will have specific names, give me recommendations."
    assert 'CA, USA' in lookup(q)
    assert 'San Ramon' not in lookup(q)
    for query in [lookup(correction,q), lookup(names,q,correction),
                  lookup("What are the names of the businesses?",q,correction,names)]:
        assert 'Dessert shops' in query and 'Dublin, California' in query
        assert 'Ireland' not in query and 'San Ramon' not in query
    assert lookup(names,q,"What's my medication schedule?") is None
    assert 'San Ramon, CA' in lookup("What's the weather?",q,correction,names)
    assert 'Paris, France' in lookup('What is the weather in Paris, France?')
    assert 'Portland, OR' in lookup("What's the weather?", city='Portland, OR')
    assert 'Dublin, California for tomorrow' in lookup('What about tomorrow?',q,correction)
    assert 'Dessert shops' in lookup('Can you give us the names of the businesses?',q,correction)
    assert 'coffee shops in Dublin, California' in lookup('How about coffee shops?',q,correction)
    assert lookup('What about Sam Smith?',q,correction) is None
    assert lookup("What's the weather?",city='') == ''


@pytest.mark.parametrize("text,expected", [
    ("What's going on in the area today?", "San Ramon, CA for today"),
    ("What can we do in Dublin, California?", "activities in Dublin, California"),
    ("What are some fun things to do in Dublin this weekend?", "activities in Dublin for this weekend"),
    ("Can you recommend some ice cream shops in Dublin, California?", "ice cream shops"),
    ("Where should we go for a sweet treat in Dublin, California?", "bakeries in Dublin, California"),
    ("Are there any festivals in Dublin tonight?", "community events in Dublin for tonight"),
    ("Where can we eat in Dublin, California?", "restaurants"),
    ("Are there any local events near me?", "San Ramon, CA"),
    ("¿Qué eventos hay cerca hoy?", "San Ramon, CA"),
    ("आज मैं कहाँ जा सकती हूँ?", "San Ramon, CA"),
])
def test_local_activity(text,expected):
    assert expected in lookup(text)


@pytest.mark.parametrize('question', [
    "What is happening in the local area in San Ramon?",
    "What are the local events in San Ramon?",
    "Reachy, what's going on in the San Ramon area today?",
    "Richie, what is happening in the local area of San Ramon?",
    "Are there any events going on around San Ramon?",
    "Can you ask Gemini for events today in San Ramon?",
    "Do you have any local events happening in San Ramon?",
    "What's happening in and around San Ramon?",
    "What's going on in my local area?",
    "Is there anything fun going on near me?",
    "What are some local events taking place today?",
])
def test_event_requests_resolve_to_one_sanitized_lookup(question):
    assert lookup(question) == 'Public local events and activities in San Ramon, CA for today. Current local date: 2026-12-22.'


def test_local_lookups_preserve_public_city_and_exclude_private_context():
    assert 'in Dublin for today' in lookup('What can we do for fun in Dublin?')
    assert 'in San Ramon, California for tomorrow' in lookup("What's on tomorrow in San Ramon?",city="San Ramon, California")
    for text in ["What's happening in this room?", "What is happening here in the kitchen?",
                 "Any events on my calendar?", "Read the letter about events in San Ramon.",
                 "Show me the events in my medical history.", "What events are on my schedule?"]:
        assert lookup(text) is None


def test_record_lookup_outcome_without_the_query_or_answer(tmp_path):
    rows=[]
    def fake(payload,key):
        return {'candidates':[{'content':{'parts':[{'text':'Local answer'}]},
                               'groundingMetadata':{'groundingChunks':[{'web':{'uri':'https://example.org'}}]}}]}
    client=g.GeminiFallback(tmp_path,transport=fake,report=rows.append)
    client._save(client.config_path,dict(api_key='test',enabled=True,paid_usage_authorized=True))
    job=client.submit(lookup('What are the local events?'))
    client.pool.shutdown(wait=True)
    assert client.get(job)['state']=='ready'
    assert len(rows)==1 and rows[0]==dict(kind='public_lookup',topic='local',outcome='ready',
                                         sources=1,seconds=rows[0]['seconds'])


@pytest.mark.parametrize("text", [
    "What is going on?", "What is the temperature in my bedroom?",
    "What's the weather near my doctor?", "What is my medication reminder?",
    "How much should I invest in Dublin?", "What are my tax options?",
    "What's the weather in 132 Main Street?", "Read the weather on this letter",
    "What should I take for my symptoms?", "What can I do about my mortgage?",
    "What can we do in the living room?", "Give me recommendations.",
    "What is the forecast for my financial portfolio?",
    "What does it say on the screen?", "Is someone on the floor?",
])
def test_not_public_lookups(text):
    assert lookup(text) is None


@pytest.mark.parametrize("text", ["Which stocks should I buy today?", "Give financial advice.",
                                   "Which dose of insulin?", "What is the best tax strategy?"])
def test_sensitive_questions_cannot_use_general_fallback(text):
    assert not g.eligible(text)


def test_unverified_answer_never_becomes_spoken_fact(tmp_path):
    def fake(payload,key):
        assert payload['tools']==[{'google_search':{}}]
        return {'candidates':[{'content':{'parts':[{'text':'Made-up weather'}]}}]}
    client=g.GeminiFallback(tmp_path,transport=fake)
    client._save(client.config_path,dict(api_key='test',enabled=True,paid_usage_authorized=True))
    job=client.submit(lookup("What's the weather?"))
    client.pool.shutdown(wait=True)
    assert client.get(job)['state']=='error'
    assert 'Made-up' not in client.get(job)['text']


def test_location_lookup_skips_gpu_and_excludes_saved_private_data(monkeypatch):
    calls=[]
    monkeypatch.setattr(app,'cloud',SimpleNamespace(status=lambda:{'enabled':True},submit=lambda q:calls.append(q) or 'ok'))
    monkeypatch.setattr(app,'state',{})
    monkeypatch.setattr(app,'stream_tokens',lambda *a: pytest.fail('unexpected local model call'))
    monkeypatch.setattr(app,'safety_active',lambda:False)
    app.cancel_event.clear()
    app.care.save({'name':'Private Person','location':'San Ramon, CA'})
    body=app.AnalyzeRequest(interaction=True,prompt="Give me specific names.",model_routing=True,
        history=[{'role':'user','content':'What can we do in Dublin, California?'},
                 {'role':'assistant','content':'Private material should be ignored'}])
    app.analyze_worker(body,None)
    assert len(calls)==1 and 'Dublin, California' in calls[0] and 'Private' not in calls[0]
    assert app.state['result']['cloud_job']=='ok'
    monkeypatch.setattr(app,'safety_active',lambda:True)
    app.analyze_worker(body,None)
    assert len(calls)==1 and app.state['result']['cloud_job'] is None
