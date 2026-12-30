from visual_history import VisualHistory, RETENTION


def test_persists_and_expires_exactly_at_24_hours(tmp_path):
    path = tmp_path/'private'/'history.sqlite3'
    store = VisualHistory(path)
    now = 200000
    store.add(now-RETENTION+1, 'Keys are on the table.', 'test-model', now)
    store.add(now-RETENTION, 'Expired', 'test-model', now)
    store.add(now+1, 'Future', 'test-model', now)
    assert VisualHistory(path).stats(now)['count'] == 1
    assert path.stat().st_mode & 0o777 == 0o600
    assert store.stats(now+1)['count'] == 0


def test_retrieval_is_bounded_relevant_dated_and_text_only(tmp_path):
    store = VisualHistory(tmp_path/'history.sqlite3')
    now=200000
    for i in range(30):
        store.add(now-1000+i, 'Keys are on the table.', 'test', now)
    store.add(now-1, 'A person sits on a sofa.', 'test', now)
    result=store.search('Where did I leave my keys earlier?', now=now)
    assert len(result['observations']) == 8
    assert all('Keys' in row['text'] for row in result['observations'])
    assert sorted(row['timestamp'] for row in result['observations']) == [row['timestamp'] for row in result['observations']]
    assert result['images_available'] is False
    assert store.search('Where was my umbrella earlier?', now=now)['observations'] == []
    store.clear()
    assert store.stats(now)['count'] == 0


def test_relative_time_retrieval_does_not_substitute_current_scene(tmp_path):
    store = VisualHistory(tmp_path/'history.sqlite3')
    now=200000
    store.add(now-600, 'A person is reading.', 'test', now)
    store.add(now-1, 'A person is standing.', 'test', now)
    result=store.search('What was I doing 10 minutes ago?', now=now)
    assert len(result['observations']) == 1
    assert 'reading' in result['observations'][0]['text']
    assert store.search('What was I doing 30 hours ago?', now=now)['observations'] == []


def test_phone_synonyms_match_in_both_directions_and_reject_incidental_matches(tmp_path):
    store = VisualHistory(tmp_path/'history.sqlite3')
    now = 200000
    store.add(now-100, 'A person holds a phone toward the camera.', 'test', now)
    store.add(now-90, 'A smartphone is visible in their hand.', 'test', now)
    store.add(now-10, 'The person raises an empty hand.', 'test', now)
    for question in ['Have you seen a smartphone?', 'Did you notice a mobile phone in my hand?',
                     'Do you remember the cell phone I showed you?', 'Have you seen an iPhone?']:
        rows = store.search(question, now=now)['observations']
        assert len(rows) == 2, question
        assert all('phone' in row['text'] for row in rows)
    assert len(store.search('What did I show you a minute ago?', now=now)['observations']) == 3


def test_relative_time_words_are_parsed_and_not_used_as_content_keywords(tmp_path):
    store = VisualHistory(tmp_path/'history.sqlite3')
    now = 200000
    store.add(now-60, 'A person shows a phone.', 'test', now)
    store.add(now-3600, 'A person shows a phone.', 'test', now)
    for query in ['Have you seen the smartphone I showed you a minute ago?',
                  'Did you see a mobile phone one minute ago?',
                  'What did I show you just now?']:
        rows = store.search(query, now=now)['observations']
        assert len(rows) == 1, query
        assert rows[0]['timestamp'] == now-60
    assert store.search('Where was my phone two hours ago?', now=now)['observations'] == []


def test_unnamed_demonstration_survives_many_newer_room_captions(tmp_path):
    store = VisualHistory(tmp_path/'history.sqlite3')
    now = 200000
    store.add(now-100, 'A person is holding a smartphone toward the camera.', 'test', now)
    for i in range(20):
        store.add(now-90+i*4, 'A person stands beside a wall. The room is unchanged.', 'test', now)
    rows = store.search('What did I show you a minute ago?', now=now)['observations']
    assert len(rows) <= 8
    assert any('smartphone' in row['text'] for row in rows)


def test_temporal_retrieval_keeps_earlier_location_despite_newer_duplicates(tmp_path):
    store=VisualHistory(tmp_path/'history.sqlite3');now=200000
    store.add(now-2000,'The yellow Google pillow is on the vase.','test',now)
    for i in range(30):
        store.add(now-300+i*5,'The yellow Google pillow is on the chair.','test',now)
    rows=store.search('yellow Google pillow earlier locations',now=now,diverse=True)['observations']
    assert len(rows)<=8
    assert rows[0]['timestamp']==now-2000
    assert 'vase' in rows[0]['text'] and 'chair' in rows[-1]['text']


def test_yellow_pillow_temporal_endpoints_do_not_select_gray_seat_cushion(tmp_path):
    store=VisualHistory(tmp_path/'history.sqlite3');now=200000
    store.add(now-3000,'A person is seated on a gray cushion.','test',now)
    store.add(now-2000,'The yellow Google pillow is on the vase.','test',now)
    store.add(now-100,'The yellow pillow is on the chair.','test',now)
    rows=store.search('yellow Google pillow earlier locations',now=now,diverse=True)['observations']
    assert len(rows)==2
    assert all('yellow' in row['text'] for row in rows)


def test_brief_intermediate_location_survives_duplicate_recent_captions(tmp_path):
    store=VisualHistory(tmp_path/'history.sqlite3');now=200000
    store.add(now-400,'Phone held in a hand.','test',now)
    store.add(now-300,'Phone on top of the vase behind the person.','test',now)
    for i in range(40):
        store.add(now-200+i,'Phone on the desk.','test',now)
    rows=store.search('Where was my phone?',now=now,diverse=True)['observations']
    assert len(rows)<=8
    assert any('vase' in row['text'] for row in rows)
    assert rows[-1]['timestamp']==now-161


def test_hat_cap_alias_preserves_location_and_excludes_unrelated_vase(tmp_path):
    store=VisualHistory(tmp_path/'history.sqlite3'); now=200000
    store.add(now-120,'A black cap is held in a hand.','test',now)
    store.add(now-80,'A cap is placed on top of the decorative vase.','test',now)
    store.add(now-2,'A yellow pillow is on the vase.','test',now)
    for question in ['Where is my hat?', 'Where was my baseball cap?']:
        rows=store.search(question,now=now,diverse=True)['observations']
        assert len(rows)==2
        assert rows[-1]['timestamp']==now-80
        assert 'cap is placed on top' in rows[-1]['text']


def test_when_question_preserves_early_placement_amid_varied_recent_captions(tmp_path):
    store=VisualHistory(tmp_path/'history.sqlite3');now=200000
    store.add(now-300,'Yellow pillow held in hand beside a vase.','test',now)
    store.add(now-290,'Yellow pillow on the vase.','test',now)
    for i in range(30):
        store.add(now-200+i,f'Yellow pillow on the vase. Person pose {i}.','test',now)
    rows=store.search('When first observed yellow pillow on vase?',now=now,diverse=True)['observations']
    assert len(rows)<=8
    assert any(row['timestamp']==now-290 for row in rows)
    assert rows[-1]['timestamp']==now-171

def test_nearby_keeps_preceding_actions_without_object_name(tmp_path):
    from visual_history import VisualHistory
    h=VisualHistory(tmp_path/'history.db')
    h.add(900,'A yellow pillow is airborne.','test',now=1000)
    h.add(910,'He catches it with both hands.','test',now=1000)
    h.add(920,'He is placing the yellow pillow on the chair.','test',now=1000)
    h.add(990,'Yellow pillow on chair.','test',now=1000)
    result=h.search('yellow pillow',now=1000,diverse=True)
    nearby=h.nearby(result,'before placing pillow',now=1000)
    assert [o['timestamp'] for o in nearby['observations']]==[900,910,920]

def test_safety_context_is_bounded_and_excludes_future_and_old(tmp_path):
    from visual_history import VisualHistory
    h=VisualHistory(tmp_path/'history.db')
    h.add(800,'Old unrelated activity','test',now=1100)
    for t in range(950,1010,5):h.add(t,'Observed action '+str(t),'test',now=1100)
    rows=h.recent_safety_context(1000)
    assert len(rows)==6
    assert [r['timestamp'] for r in rows]==[975,980,985,990,995,1000]


def test_long_observations_preserve_evidence_and_mark_excerpts(tmp_path):
    import time
    from visual_history import VisualHistory
    h=VisualHistory(tmp_path/'history.sqlite3');now=time.time()
    text='x'*1100+' Person moved a phone onto the vase.'
    h.add(now-1,text,'test',now=now)
    with h.connect() as db:
        stored=db.execute('SELECT text FROM observations').fetchone()[0]
    assert stored==text
    assert h.recent_safety_context(now)[0]['text'].endswith('[History excerpt truncated]')
    h.add(now-2,'y'*4000,'test',now=now)
    with h.connect() as db:
        assert db.execute('SELECT text FROM observations WHERE timestamp=?',(now-2,)).fetchone()[0].endswith('[Stored observation truncated]')
