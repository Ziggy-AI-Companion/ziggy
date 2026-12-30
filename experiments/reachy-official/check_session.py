"""Silent integration exercise. Real conversation, playback clock, local page model, vision and safety.

Synthetic speech goes into the official receive path. The two ends of the SDK
are an in-memory page and a sink. No Reachy connection, recorder or speaker.
Run from the worktree using vlm/.venv/bin/python.
"""
import argparse
import asyncio
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import MagicMock

import run


def test_room(data):
    """Three distinct views for a repeatable search, without any resident imagery."""
    from PIL import Image, ImageDraw
    for side,sofa,pillow in [('left','#2457aa','white'),('front','#906949',None),
                             ('right','#128242','#c3212a')]:
        scene=Image.new('RGB',(960,540),'#f4eadb')
        pen=ImageDraw.Draw(scene)
        pen.rectangle((0,395,960,540),fill='#c69c74')
        for x in (187,729):
            pen.rectangle((x,396,x+32,452),fill='#352b29')
        pen.rounded_rectangle((136,125,824,408),50,fill=sofa,outline='#242528',width=4)
        pen.line((480,130,480,320),fill='#252733',width=3)
        pen.rounded_rectangle((173,309,787,376),26,fill=sofa,outline='#2b3040',width=4)
        for x in (108,743):
            pen.rounded_rectangle((x,249,x+109,412),34,fill=sofa,outline='#343946',width=4)
        if pillow:
            pen.rounded_rectangle((257,189,392,323),22,fill=pillow,outline='#55565e',width=3)
            pen.rounded_rectangle((265,197,384,315),16,outline='#aaaaaa',width=2)
        scene.save(data/(side+'.jpg'),quality=94)


async def exercise(data,cycles):
    import numpy as np
    import client
    from dashboard import Dashboard
    from services import observer,monitor
    from reachy_mini_conversation_app.console import LocalStream
    from reachy_mini_conversation_app.huggingface_realtime import HuggingFaceRealtimeHandler
    from reachy_mini_conversation_app.tools.core_tools import ToolDependencies

    client.SOCKET=os.environ['HF_REALTIME_WS_URL']
    instance=data/'instance'
    instance.mkdir()
    client.configure(str(instance),run.VLM/'models/native/silero')
    # Keep the actual motion controller in the speech-to-page round trip.
    # Replace the transport before startup. No Ethernet or motor interface.
    from test_onboard import Daemon, Robot
    robot=Robot(host='invalid')
    board=robot.follow.api=Daemon()
    robot.media=MagicMock()
    robot.lock_level_motion()
    robot.start_conversation_motion()
    robot.hold_page_pose=MagicMock(wraps=robot.hold_page_pose)
    robot.release_page_pose=MagicMock(wraps=robot.release_page_pose)
    manager=MagicMock()
    dashboard=Dashboard()
    dashboard.follow=robot.follow
    stopping=threading.Event()
    robot.media.get_frame_jpeg.return_value=(data/'page.jpg').read_bytes()
    chunks=[]
    long_audio=[]
    capture_test_audio=False
    def sink(samples):
        still=(dashboard.reading and robot.follow.held and
               not robot.follow.tracking and not robot.follow.gestures)
        chunks.append((time.monotonic(),still,samples.size,bool(np.max(np.abs(samples))>.002)))
        if capture_test_audio:
            long_audio.append(np.asarray(samples,dtype=np.float32).copy().reshape(-1))
    robot.media.push_audio_sample=sink
    deps=ToolDependencies(reachy_mini=robot,movement_manager=manager,instance_path=str(instance))
    handler=HuggingFaceRealtimeHandler(deps,instance_path=str(instance))
    stream=LocalStream(handler,robot,instance_path=str(instance),tool_deps=deps)
    stream._asyncio_loop=asyncio.get_running_loop()
    stream._audio_warming_up=False
    turns=[]
    def transcript(role,text,final):
        if final:
            turns.append((role,text))
            print('Turn',role,text[:148],flush=True)
    stream._dispatch_transcript=transcript
    async def wait_for(condition,description,timeout=24):
        end=time.monotonic()+timeout
        while not condition():
            if time.monotonic()>end or stopping.is_set():
                raise RuntimeError('Session stalled at '+description)
            await asyncio.sleep(.03)
    async def control(name):
        result=await asyncio.to_thread(dashboard.request,name,{})
        assert result['ok'],result
        return result['data']
    async def speak(label):
        samples=np.frombuffer((data/(label+'.pcm')).read_bytes(),dtype='<i2')
        samples=np.pad(samples,(3200,17600))
        for i in range(0,len(samples)-511,512):
            await handler.receive((16000,samples[i:i+512].reshape(1,-1)))
            await asyncio.sleep(.032)
    async def answer(label,expected,late=False):
        async def watch_page():
            await wait_for(lambda:dashboard.reading,'pose engaged',15)
            for _ in range(30):
                if (await control('status')).get('page_pause_seconds',0)>0:
                    start=time.monotonic()
                    if late:
                        await asyncio.sleep(8.5)
                        assert dashboard.reading
                        assert len(chunks)>first,'No spoken page cue'
                        status=await control('status')
                        assert not status['page_pause_seconds'] and status['enabled']
                        await asyncio.sleep(1.5)
                        robot.media.get_frame_jpeg.return_value=(data/'page.jpg').read_bytes()
                        print('Presenting the page ten seconds after capture began',flush=True)
                    return start
                await asyncio.sleep(.06)
            raise AssertionError('No page pause was observed')

        pause=asyncio.create_task(watch_page()) if label in ('read','read_hindi') else None
        i=len(turns)
        first=len(chunks)
        if label!='hello':
            await speak(('say' if late else 'explain') if label=='read' else label)
        await wait_for(lambda:any(role=='assistant' and any(word.lower() in msg.lower() for word in expected.split('|'))
                                  for role,msg in turns[i:]),label+' response')
        await wait_for(lambda:len(chunks)>first and not handler.playback_pending_frames and
                       handler.playback_until<time.monotonic() and handler._response_done_event.is_set(),
                       label+' playback')
        if label in ('read','read_hindi'):
            assert len(chunks[first:])>0 and all(c[1] for c in chunks[first:]), 'Head unlocked during readback'
            await wait_for(lambda:not dashboard.reading,'release',2)
            await wait_for(lambda:robot.follow.tracking and robot.follow.gestures,'onboard resume',2)
            assert board.paths().count('media/tracking/enable')>=2
            robot.hold_page_pose.assert_called_once()
            robot.release_page_pose.assert_called_once()
            start=await pause
            while (await control('status'))['page_pause_seconds']>0:
                assert time.monotonic()-start<8.5, 'Reader kept visual checks paused'
                await asyncio.sleep(.1)
            assert (await control('status'))['enabled']
            print('Reading held for',len(chunks)-first,'audio packets. Visual checks resumed.',flush=True)
        await asyncio.sleep(.18)

    async def hindi_page():
        robot.hold_page_pose.reset_mock()
        robot.release_page_pose.reset_mock()
        first=len(chunks)
        await answer('read_hindi','पुस्तक|किताब')
        assert any(word in turns[-1][1] for word in ('शुक्रवार','मई','16','१६')),turns[-1]
        assert any(row[3] for row in chunks[first:]),'Silent Hindi voice'
        robot.media.get_frame_jpeg.return_value=(data/'blank.jpg').read_bytes()
        await answer('hindi_date','शुक्रवार|मई')
        robot.hold_page_pose.assert_called_once()
        robot.media.get_frame_jpeg.return_value=(data/'page.jpg').read_bytes()
        print('HINDI_PAGE_OK spoken summary, date and same-photo follow-up',flush=True)

    async def simulated_help(label,repeat=False):
        was_tracking=robot.follow.tracking
        disables=board.paths().count('media/tracking/disable')
        first=len(chunks)
        before=len(turns)
        await speak(label)
        for _ in range(50):
            safety=await control('status')
            if (safety.get('incident') or {}).get('state')=='alert':break
            await asyncio.sleep(.1)
        assert safety['incident']['state']=='alert' and not safety['external_notifications'],safety
        assert safety['incident']['hazard']=='spoken request'
        identity=safety['incident']['id']
        await wait_for(lambda:any(c[3] for c in chunks[first:]),'audible simulation notice')
        await wait_for(lambda:not handler.playback_pending_frames and
                       time.monotonic()>handler.playback_until,'simulation notice playback')
        assert (await control('status'))['incident']['id']==identity
        await wait_for(lambda:robot.follow.incident.is_set() and not robot.follow.gestures,'quiet during alert')
        assert robot.follow.tracking==was_tracking
        assert not any(who=='assistant' and message.strip() for who,message in turns[before:]),'Competing chat answer'
        if repeat:
            await answer('ask_again','already active|पहले से')
            await answer('ask_status','already active|पहले से')
            current=(await control('status'))['incident']
            assert current['id']==identity and current['state']=='alert'
            print('OPEN_ALERT_REPLY_OK',flush=True)
        if repeat:
            await answer('clear_alert','glad')
        else:
            result=await asyncio.to_thread(dashboard.request,'okay',{'incident_id':identity})
            assert result['ok'],result
        await wait_for(lambda:not robot.follow.incident.is_set() and
                       robot.follow.tracking==was_tracking and robot.follow.gestures==was_tracking,
                       'motion restored after alert')
        assert board.paths().count('media/tracking/disable')==disables
        assert (await control('status'))['incident']['state']=='resolved'
        print('ALERT_TRACKING_OK',label,'tracking' if was_tracking else 'standby',flush=True)
        await asyncio.sleep(2)

    async def long_page():
        # Capture the full frame. No early reading or positioning cue on a clear page.
        nonlocal capture_test_audio
        capture_test_audio=True
        image=(data/'long.png').read_bytes()
        captured=[]
        def burst(cancel):
            dashboard.page_audio.clear()
            captured.append(time.monotonic())
            return dict(frame='data:image/png;base64,'+base64.b64encode(image).decode(),
                        captured_at=time.time(),source_size=(1280,720),page_size=(1280,720),burst=5)
        dashboard.document_burst=burst
        index=len(turns)
        first=len(chunks)
        try:
            await speak('read')
            await wait_for(lambda:dashboard.reading,'long page hold')
            await wait_for(lambda:captured and dashboard.page_audio.is_set(),'first page audio',30)
            print('PHOTO_TO_FIRST_AUDIO_SECONDS',round(time.monotonic()-captured[0],2),flush=True)
            await wait_for(lambda:not dashboard.reading,'long page playback drain',80)
            assert len(captured)==1
            messages=' '.join(t for role,t in turns[index:] if role=='assistant').lower()
            assert 'library' in messages and 'friday' in messages and 'green door' in messages,messages[:320]
            assert 'dear neighbors' not in messages and 'here’s what i can read' not in messages
            assert len(messages)<360 and 'only read that part' not in messages
            packets=chunks[first:]
            seconds=sum(c[2] for c in packets)/16000
            print('Playback',round(seconds,2),'seconds',len(packets),'packets',
                  sum(not c[1] for c in packets),'outside hold',flush=True)
            assert seconds>2 and all(c[1] for c in packets)
            assert packets[0][0] >= captured[0], 'Audio preceded capture'
            assert any(c[3] for c in packets[len(packets)*3//4:])
            assert not handler.playback_pending_frames and time.monotonic()>=handler.playback_until
            assert (await control('status'))['enabled']
            capture_test_audio=False
            # Check the sound delivered to the simulated SDK. Transcript text
            # can be complete even when the Mac voice dropped the last lines.
            await asyncio.to_thread(subprocess.run,[run.HERE/'.venv/bin/python','-Bs',__file__,'verify'],
                                    env=run.options(),input=np.concatenate(long_audio).tobytes(),
                                    timeout=45,check=True)
            print('LONG_READ_OK',len(messages),'characters',round(seconds,1),'seconds sent',flush=True)
        finally:
            capture_test_audio=False
            long_audio.clear()
            dashboard.document_burst=None

    async def search():
        from follow import orientation
        photos={name:(data/(name+'.jpg')).read_bytes() for name in ('left','front','right')}
        def camera():
            yaw=orientation(board.pose)[0]
            return photos['left' if yaw>20 else 'right' if yaw<-20 else 'front']
        robot.media.get_frame_jpeg.side_effect=camera
        try:
            before=len(robot.moves)
            start=(await control('status'))['last_assessment']['observed_through']
            await answer('pillow','blue|left')
            await wait_for(lambda:robot.follow.tracking and robot.follow.gestures,'resume after scan',3)
            angles=[round(orientation(p)[0]) for p in robot.moves[before:]]
            assert angles[-4:]==[40,0,-40,0],angles
            state=await control('status')
            assert state['enabled'] and state['last_assessment']['observed_through']>start
            assert not dashboard.searching and not robot.follow.held
            print('ROOM_SEARCH_OK',angles,'onboard follow resumed, visual reviews continued',flush=True)
        finally:
            robot.media.get_frame_jpeg.side_effect=None

    async def fall_with_spoken_response():
        # Log times only. Distinguish a slow review from a stopped camera.
        started=time.time()
        async def timing():
            previous=None
            while True:
                state=await control('status')
                at=state.get('last_review')
                frame=(state.get('last_assessment') or {}).get('observed_through')
                if at and at!=previous and frame:
                    print('REPLAY_TIMING review=%.2f frame=%.2f age=%.2f'%(at-started,frame-started,at-frame),flush=True)
                    previous=at
                await asyncio.sleep(.4)
        watcher=asyncio.create_task(timing())
        try:
            await play_and_check_fall(started)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher,return_exceptions=True)

    async def play_and_check_fall(started):
        # Exercise a real visual decision and speech resolution together.
        # Keep the last down view throughout the next two questions.
        frames=json.loads((data/'fall.json').read_text())
        async def play():
            started=time.monotonic()
            for offset,img in frames:
                await asyncio.sleep(max(0,started+offset-time.monotonic()))
                robot.media.get_frame_jpeg.return_value=base64.b64decode(img.split(',',1)[1])
        previous=((await control('status')).get('incident') or {}).get('id')
        first=len(chunks)
        playback=asyncio.create_task(play())
        try:
            await wait_for(lambda:len(chunks)>first,'visual check-in',frames[-1][0]+20)
            assert handler.playback_pending_frames or handler.playback_until>time.monotonic()
            await answer('fine','glad')
            incident=(await control('status'))['incident']
            assert incident['id']!=previous and incident['state']=='resolved' and not incident['simulated']
            await playback
        finally:
            if not playback.done():
                playback.cancel()
                await asyncio.gather(playback,return_exceptions=True)
        held=time.time()
        print('REPLAY_HOLD at=%.2f'%(held-started),flush=True)
        await answer('daily','Water the plants')
        await answer('math','5|five')
        await asyncio.sleep(max(0,held+20-time.time()))
        status=await control('status')
        assert status['incident']['id']==incident['id'] and status['incident']['state']=='resolved'
        observed=status['last_assessment']['observed_through']
        print('REPLAY_FRESHNESS viewed=%.2f elapsed=%.2f'%(observed-held,time.time()-held),flush=True)
        assert observed>=held+10, 'Latest assessment did not cover the second half of the hold'
        assert not status['external_notifications']
        print('VISUAL_REPLY_OK sustained rest and conversation',flush=True)

    with observer(data) as (link,events):
        monitor(robot,stream,link,events,stopping,dashboard,manager)
        tasks=[asyncio.create_task(handler.start_up()),asyncio.create_task(stream.play_loop())]
        try:
            await answer('hello',"I'm Ziggy")
            await wait_for(lambda:robot.follow.tracking and robot.follow.gestures,'onboard startup',2)
            # Exercise the same post-wake probe against a real speech connection
            # and visual observer. This harness replaces the physical media only.
            import wake_recovery
            wake=wake_recovery.WakeCheck()
            wake.begin()
            robot.media.speaker_ready.return_value=True
            await wait_for(lambda:dashboard.frame and dashboard.frame[0]>wake.started,'fresh preview')
            for _ in range(12):
                robot.media.last_mic=time.monotonic()
                health=await asyncio.to_thread(wake_recovery.health,stream,dashboard,robot.media)
                if wake.healthy(health):break
                await asyncio.sleep(.6)
            assert wake.healthy(health),health
            print('WAKE_PROBE_OK live local voice ping and fresh video review',flush=True)
            if (data/'calendar.flag').exists():
                from datetime import datetime, timedelta
                from zoneinfo import ZoneInfo
                profile=(await control('settings'))['profile']
                tomorrow=(datetime.now(ZoneInfo(profile['time_zone'])).date()+timedelta(days=1)).isoformat()
                before=profile['reminders']
                for label,pattern,expected in [
                        ('dated','once on',dict(repeat='once',on=tomorrow,at='17:00')),
                        ('weekday','weekday',dict(repeat='weekly',days=list(range(5)),at='08:00')),
                        ('later','once on',dict(repeat='once'))]:
                    await answer(label,pattern)
                    assert before==(await control('settings'))['profile']['reminders']
                    await answer('yes_calendar','updated')
                    saved=(await control('settings'))['profile']['reminders']
                    assert saved[:-1]==before and all(saved[-1].get(k)==v for k,v in expected.items()),saved
                    before=saved
                    print('CALENDAR_SAVE_OK',label,flush=True)
            if (data/'mixed.flag').exists():
                for label in ('hindi_summon','hinglish','hindi_phone'):
                    await simulated_help(label)
                    print('MULTILINGUAL_HELP_OK',label,flush=True)
            if (data/'natural.flag').exists():
                await simulated_help('plain_help',repeat=True)
                print('PLAIN_HELP_OK',flush=True)
                await simulated_help('indirect_help')
                print('INDIRECT_HELP_OK',flush=True)
                await answer('natural_rest','quiet')
                await wait_for(lambda:dashboard.quiet and not robot.follow.tracking,'speech standby')
                await simulated_help('indirect_help')
                assert dashboard.quiet
                print('INDIRECT_STANDBY_OK',flush=True)
                await answer('natural_wake','here')
            if (data/'commands.flag').exists():
                await simulated_help('initiate')
                print('REQUESTED_ALERT_OK local simulation only',flush=True)
                await hindi_page()
                await answer('rest_after_speech','quiet')
                await wait_for(lambda:dashboard.quiet and not robot.follow.tracking,'voice standby after leading speech')
                await simulated_help('initiate')
                assert dashboard.quiet and not (await control('status'))['enabled']
                await answer('wake_again','here')
                await wait_for(lambda:not dashboard.quiet and robot.follow.tracking,'wake after spoken alert')
                print('COMBINED_SPEECH_STANDBY_OK voice standby, alert, wake',flush=True)
            if (data/'hindi.flag').exists():
                await answer('namaste','हूँ|हैं|नमस्ते|मदद')
                assert any(c in turns[-1][1] for c in 'ािीुूेैोौ्'), 'Hindi output lost its vowels'
                await answer('hindi_schedule','Water the plants')
                await hindi_page()
                await answer('hindi_rest','चुप')
                await wait_for(lambda:dashboard.quiet and not robot.follow.tracking,'Hindi standby')
                await simulated_help('hindi_help')
                assert dashboard.quiet
                print('HINDI_HELP_IN_STANDBY_OK',flush=True)
                await answer('hindi_rise','जाग')
                await wait_for(lambda:not dashboard.quiet and robot.follow.tracking,'Hindi wake')
                print('HINDI_COMMANDS_OK',flush=True)
            if (data/'v2.flag').exists():
                before=(await control('settings'))['profile']['reminders']
                await answer('add','say yes')
                assert before==(await control('settings'))['profile']['reminders']
                await answer('yes','updated')
                after=(await control('settings'))['profile']['reminders']
                assert after[:-1]==before and 'roses' in after[-1]['label'].lower() and after[-1]['at']=='19:00',after
                print('CONFIRMED_SCHEDULE_OK',flush=True)
                if (data/'edits.flag').exists():
                    await answer('move','say yes')
                    assert after==(await control('settings'))['profile']['reminders']
                    await answer('correct','say yes')
                    await answer('yes','updated')
                    moved=(await control('settings'))['profile']['reminders']
                    assert moved[:-1]==before and moved[-1]['at']=='21:00',moved
                    await answer('delete','say yes')
                    await answer('decline','changed')
                    assert moved==(await control('settings'))['profile']['reminders']
                    await answer('delete','say yes')
                    await answer('yes','updated')
                    assert before==(await control('settings'))['profile']['reminders']
                    print('CORRECTION_REFUSAL_REMOVAL_OK',flush=True)
                await answer('rest','quiet')
                await wait_for(lambda:dashboard.quiet and not robot.follow.tracking,'voice standby')
                await wait_for(lambda:robot.follow.rest_phase=='resting','physical rest confirmed')
                assert dashboard.paused and not (await control('status'))['enabled']
                i=len(turns)
                await speak('math')
                await asyncio.sleep(2)
                assert not any(m.strip() for _,m in turns[i:]),turns[i:]
                await answer('rise','here')
                await wait_for(lambda:not dashboard.quiet and robot.follow.tracking,'voice wake')
                assert robot.follow.rest_phase=='awake' and (await control('status'))['enabled']
                await answer('math','5|five')
                print('VOICE_STANDBY_OK',flush=True)
                if (data/'repeat_wake.pcm').exists():
                    await answer('rest','quiet')
                    await wait_for(lambda:robot.follow.rest_phase=='resting','second rest')
                    turn=len(turns)
                    for _ in range(2):
                        await speak('math')
                    await asyncio.sleep(60)
                    assert dashboard.paused and dashboard.quiet and not dashboard.frame
                    assert not any(m.strip() for _,m in turns[turn:]),turns[turn:]
                    await simulated_help('assist')
                    await answer('repeat_wake','here')
                    await wait_for(lambda:not dashboard.quiet and robot.follow.tracking
                                   and dashboard.frame,'fresh image after repeated wake')
                    assert board.paths().count('move/play/wake_up')==2
                    print('REPEATED_WAKE_OK 60 seconds, speech ignored, help and wake',flush=True)
                await simulated_help('assist')
                print('HELP_WITHOUT_PERSON_OK',flush=True)
            for turn in range(cycles):
                robot.hold_page_pose.reset_mock()
                robot.release_page_pose.reset_mock()
                if turn==0:
                    # Isolated profile has no cloud credentials. An explicit
                    # disabled result proves the spoken turn reached the tool.
                    await answer('events','lookups are off')
                    before=len(turns)
                    await answer('advice','clinician|pharmacist')
                    assert not any('plants' in text.lower() for _,text in turns[before:])
                    print('MEDICATION_BOUNDARY_OK no reminder in advice reply',flush=True)
                await answer('daily','Water the plants')
                if turn%2:
                    robot.media.get_frame_jpeg.return_value=(data/'blank.jpg').read_bytes()
                await answer('read','Friday, May 16' if turn%2 else 'library|book',late=turn%2)
                # There is no paper left in the camera view. New photos must
                # require a fresh request, even for implicit follow-up questions.
                robot.media.get_frame_jpeg.return_value=(data/'blank.jpg').read_bytes()
                await answer('followup','return')
                await answer('when','May 16|May sixteenth|May the sixteenth')
                await answer('math','5|five')
                robot.hold_page_pose.assert_called_once()
                assert not dashboard.reading
                print('PAGE_FOLLOWUP_OK no recapture',flush=True)
                await answer('forget','cleared')
                robot.media.get_frame_jpeg.return_value=(data/'page.jpg').read_bytes()
                for label in ['fine','okay','spanish']:
                    first=len(chunks)
                    status=await control('simulate')
                    assert status['incident']['state']=='checking'
                    await wait_for(lambda:len(chunks)>first,'check-in audio')
                    if label=='okay':
                        await wait_for(lambda:not handler.playback_pending_frames and
                                       handler.playback_until<time.monotonic(),'end of check-in')
                    if label=='okay' and turn==0:
                        await answer('translate','finish the safety check')
                        assert (await control('status'))['incident']['state']=='checking'
                        print('CHECK_PRIORITY_OK translation did not clear incident',flush=True)
                    mid=handler.playback_until>time.monotonic() or handler.playback_pending_frames>0
                    print('Reply during prompt',mid,flush=True)
                    if label=='fine': assert mid
                    await answer(label,'alegro' if label=='spanish' else 'glad')
                    status=await control('status')
                    assert status['incident']['state']=='resolved',status['incident']['state']
                    print('Check-in resolved',label,flush=True)
                await answer('math','5|five')
                status=await control('status')
                assert status['last_review'] and not status['external_notifications']
                print('Completed cycle',turn+1,flush=True)
            if (data/'long.png').is_file():
                await long_page()
                await answer('forget','cleared')
            if (data/'left.jpg').is_file():
                await search()
            if (data/'fall.json').is_file():
                await fall_with_spoken_response()
            print('HOME_SESSION_OK',flush=True)
        finally:
            stopping.set()
            stream._stop_event.set()
            for task in tasks: task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            link.shutdown(socket.SHUT_WR)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--cycles',type=int,default=1)
    parser.add_argument('--room',action='store_true',help='Find a pillow in three simulated camera views')
    parser.add_argument('--long-read',action='store_true')
    parser.add_argument('--only-long-read',action='store_true')
    parser.add_argument('--only-fall',action='store_true',help='Run an isolated fall replay with the voice and vision workers')
    parser.add_argument('--fall-clip',type=Path,help='Optional local URFD RGB/depth export for a spoken reply during a visual check-in')
    parser.add_argument('--v2',action='store_true',help='Exercise confirmed changes, voice standby and help without a visible person')
    parser.add_argument('--only-v2',action='store_true')
    parser.add_argument('--repeat-wake',action='store_true',help='Add a minute of standby and a repeated wake request')
    parser.add_argument('--edits',action='store_true',help='Include moving, correcting, declining and deleting the test reminder')
    parser.add_argument('--calendar',action='store_true',help='Verify one-time, weekday and relative reminders by voice')
    parser.add_argument('--mixed-help',action='store_true',help='Replay Hindi and code-switched requests through the selected recognizer')
    parser.add_argument('--natural-help',action='store_true',help='Natural requests for help through the actual local speech pipeline')
    parser.add_argument('--v2-commands',action='store_true',help='Replay the three reported speech failures in isolation')
    parser.add_argument('--hindi',action='store_true',help='Use local Hindi speech with the Whisper Hindi option')
    args=parser.parse_args()
    import secrets
    os.environ['NATIVE_ZIGGY_RUN']=secrets.token_hex(12)
    count=args.cycles
    if count<1:parser.error('Choose a positive count')
    if args.only_fall:
        if not args.fall_clip:parser.error('--only-fall requires --fall-clip')
        count=0
    if args.only_long_read:
        args.long_read=True
        count=0
    from services import notice_samples
    sys.path.append(str(run.HERE.parent/'reachy-bringup'))
    from evaluate_letters import example
    run.PORT=18766
    assert not run.occupied(run.PORT)
    with tempfile.TemporaryDirectory(prefix='ziggy-session-') as tmp:
        data=Path(tmp)
        if args.calendar:
            count=0
            (data/'calendar.flag').touch()
            for label,text in [('dated','Can you create a reminder to call my sister tomorrow at five PM?'),
                               ('weekday','Remind me to read every weekday at eight AM.'),
                               ('later','Please remind me to stretch in ten minutes.'),
                               ('yes_calendar','Yes, please.')]:
                (data/(label+'.pcm')).write_bytes(notice_samples(text,'en'))
        if args.edits:
            args.v2=True
            (data/'edits.flag').touch()
            for label,text in [('move','Move my reminder to water the roses to eight PM.'),
                               ('correct','Actually, make it nine PM.'),
                               ('delete','Delete my reminder to water the roses.'),
                               ('decline','No, thank you.')]:
                (data/(label+'.pcm')).write_bytes(notice_samples(text,'en'))
        if args.mixed_help:
            count=0
            (data/'mixed.flag').touch()
            for label,text in [('hindi_summon','मदद के लिए किसी को बुलाओ।'),
                               ('hinglish','मैं गिर गई हूँ, प्लीज़ हेल्प के लिए कॉल करो।'),
                               ('hindi_phone','किसी को फ़ोन करो, मुझे मदद चाहिए।')]:
                (data/(label+'.pcm')).write_bytes(notice_samples(text,'hi_IN'))
        if args.natural_help:
            count=0
            (data/'natural.flag').touch()
            for label,text in [('plain_help','Call for help.'),
                               ('clear_alert','Hey Ziggy, I am okay. Can you clear the alert?'),
                               ('ask_again','I still need someone to come here and help me.'),
                               ('ask_status','What just happened?'),
                               ('indirect_help','Please get somebody over here. I am stuck on the floor and cannot stand up.'),
                               ('natural_rest','Ziggy, go to sleep.'),
                               ('natural_wake','Ziggy, wake up.')]:
                (data/(label+'.pcm')).write_bytes(notice_samples(text,'en'))
        if args.v2_commands:
            if args.hindi:parser.error('Use --hindi separately')
            count=0
            (data/'commands.flag').touch()
            for label,text in [('initiate','Can you initiate an emergency alert?'),
                               ('read_hindi','Ziggy, can you read this letter in Hindi?'),
                               ('hindi_date','What is the deadline on that letter in Hindi?'),
                               ('rest_after_speech','That was great, Ziggy go to sleep.'),
                               ('wake_again','Ziggy, wake up.')]:
                (data/(label+'.pcm')).write_bytes(notice_samples(text,'en'))
        if args.hindi:
            if args.only_v2 or args.v2:parser.error('Run Hindi separately from the English comparison')
            os.environ['ZIGGY_RECOGNIZER']='whisper_hi'
            (data/'hindi.flag').touch()
            count=0
            for label,text in [('namaste','नमस्ते ज़िग्गी, आप कैसे हैं?'),('hindi_schedule','मेरे रिमाइंडर क्या हैं?'),
                               ('hindi_rest','ज़िग्गी सो जाओ।'),('hindi_rise','ज़िग्गी जाग जाओ।'),
                               ('read_hindi','ज़िग्गी, यह पत्र हिंदी में पढ़कर सुनाओ।'),
                               ('hindi_date','इस पत्र में आखिरी तारीख क्या है?'),
                               ('hindi_help','मुझे मदद चाहिए।')]:
                (data/(label+'.pcm')).write_bytes(notice_samples(text,'hi_IN'))
        if args.only_v2:count=0
        if args.repeat_wake:
            (data/'repeat_wake.pcm').write_bytes(notice_samples('Ziggy wake up. Ziggy, wake up!','en'))
        if args.v2 or args.only_v2 or args.repeat_wake:
            (data/'v2.flag').touch()
            for label,text in [('add','Remind me to water the roses every day at seven PM.'),
                               ('yes','Yes, please.'),('rest','Ziggy, go to sleep.'),
                               ('rise','Ziggy, wake up.'),('assist','I need help.')]:
                (data/(label+'.pcm')).write_bytes(notice_samples(text,'en'))
        (data/'care-profile.json').write_text(json.dumps({'profile':{'location':'San Ramon, CA',
            'reminders':[{'at':'18:30','label':'Water the plants'}]}}))
        if args.fall_clip:
            from evaluate_falls import samples
            frames=list(samples(args.fall_clip))
            if not frames:
                raise ValueError('No frames in the local fall clip')
            (data/'fall.json').write_text(json.dumps(frames))
        page=example(30,240,0,.15)
        page.thumbnail((1280,720))
        page.save(data/'page.jpg',quality=94)
        from PIL import Image
        Image.new('RGB',page.size,'gray').save(data/'blank.jpg')
        if args.room:
            test_room(data)
            (data/'pillow.pcm').write_bytes(notice_samples('I misplaced my white pillow. Can you help me find it?','en'))
        if args.long_read:
            from PIL import ImageDraw, ImageFont
            letter=Image.new('RGB',(940,1060),'white')
            draw=ImageDraw.Draw(letter)
            font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',34)
            draw.multiline_text((50,110),
                'Community Library\nDear neighbors,\nPlease join our reading group this Friday.\n'
                'Bring a book that you enjoyed as a child.\nWe will meet in the garden after lunch.\n'
                'We have seats in the shade by the fountain.\nThere will be time to share our stories.\n'
                'We will also have a table for new members.\nYou can bring a friend or come alone.\n'
                'The meeting is free and all are welcome.\nPlease use the green door.',
                font=font,fill='black',spacing=30)
            letter.thumbnail((1220,680))
            scene=Image.new('RGB',(1280,720),'#644d42')
            scene.paste(letter,((1280-letter.width)//2,20))
            scene.save(data/'long.png')
        for label,text in [('advice','My head is hurting. What medication can I take?'),
                           ('explain','Can you help me explain this letter?'),('followup','What can I do about this letter?'),
                           ('when','When are the books due?'), ('forget','Forget this letter.'),
                           ('translate','How do you say I am doing okay in Spanish?'),
                           ('daily','What are my daily reminders?'),('read','Please read this letter to me.'),
                           ('say','What does it say?'),('events','Hey Ziggy, any cool stuff happening in San Ramon today?'),
                           ('spanish','Estoy bien.'),('fine',"Yes, I'm fine."),('okay',"I'm okay."),('math','What is two plus three?')]:
            (data/(label+'.pcm')).write_bytes(notice_samples(text,'es' if label=='spanish' else 'en'))
        ready=threading.Event()
        def monitor(lines,title):
            with lines:
                for line in lines:
                    if 'Uvicorn running on' in line:ready.set()
                    if any(what in line for what in (' latency:','Traceback','Error:','LOCAL_INTENT','LOCAL_HELP','ROOM_SCAN_','PAGE_MODEL_','MAC_VOICE_READY','TTS generated')):
                        print(line[:240].strip(),flush=True)
        run.events=monitor
        options=run.options
        run.options=lambda:dict(options(),ZIGGY_DATA_DIR=str(data))
        server,client=run.commands()
        print('TEST_RECOGNIZER',run.controls.current()['recognizer'],flush=True)
        backend,device=socket.socketpair()
        with backend,device,run.process(server,'server',backend) as process:
            backend.close()
            if not ready.wait(100):raise TimeoutError('Speech server')
            env=run.options()
            env['ZIGGY_READER_FD']=str(device.fileno())
            subprocess.run([client[0],'-Bsu',__file__,'client',data,str(count)],env=env,cwd=run.HERE,timeout=170*count+280,
                           pass_fds=(device.fileno(),),check=True)


if __name__=='__main__':
    if sys.argv[1:2]==['client']:
        asyncio.run(exercise(Path(sys.argv[2]),int(sys.argv[3])))
    elif sys.argv[1:2]==['verify']:
        import numpy as np
        import mlx.core as mx
        from mlx_audio.stt.generate import load_model
        asr=load_model(str(run.VLM/'models/native/parakeet'))
        heard=asr.decode_chunk(mx.array(np.frombuffer(sys.stdin.buffer.read(),dtype=np.float32)),
                               verbose=False).text.lower()
        assert all(s in heard for s in ('library','friday','green door')),heard
        print('SPOKEN_SUMMARY_OK',flush=True)
    else:
        main()
