"""Feed five generated sheets through an in-memory SDK-style camera and Gemma.

Run with vlm/.venv/bin/python. Never connect to a robot, speaker or service.
"""
import base64
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import run
sys.path.append(str(run.VLM))


def check_motion_loop():
    """Real Conversation App manager, in-memory actuators, no connection to Reachy."""
    from unittest.mock import patch
    from services import movement_manager
    from test_follow import Robot
    from follow import SpeakerFollow, orientation
    import numpy as np
    now=100.
    robot=Robot()
    robot.follow=SpeakerFollow(lambda:now)
    with patch('follow.time.sleep'):
        assert robot.start_conversation_motion()
    manager=movement_manager(robot)
    def tick():
        nonlocal now
        now+=.01
        manager._update_primary_motion(now)
        head,ears,base=manager._get_primary_pose(now)
        manager._issue_control_command(head,manager._calculate_blended_antennas(ears),base)
        return orientation(robot.measured)
    with patch('client.time.monotonic',side_effect=lambda:now):
        robot.follow.speech()
        for i in range(180):
            if i%25==0:
                robot.follow.observe(now,(.09,.46))
            tick()
        assert orientation(robot.measured)[0]>26
        robot.acknowledge_speech()
        samples=[]
        for i in range(180):
            if i%25==0:
                robot.follow.observe(now,(.5,.46))
            samples.append(tick())
        assert min(p for y,p,r in samples)<-1
        assert max(abs(r) for y,p,r in samples)>2
        assert abs(samples[-1][1])<.5
        robot.hold_page_pose()
        manager.clear_move_queue()
        n=len(robot.sent)
        robot.acknowledge_speech()
        for _ in range(150):
            tick()
        assert len(robot.sent)==n
        robot.release_page_pose()
        for i in range(430):
            if i%25==0:
                robot.follow.observe(now,(.96,.45))
            tick()
        assert orientation(robot.measured)[0]<-26 and not robot.follow.status()['fault']
    print('SDK_MOTION_HANDOFF_OK',file=sys.stderr)


def check_wireless_motion():
    """Run the installed face tracker, gesture callbacks and conversation manager."""
    from unittest.mock import patch
    from gi.repository import GLib
    import numpy as np
    from follow import SpeakerFollow, orientation, DOWN, SEARCH_SIDE
    from services import movement_manager
    from test_follow import Robot
    from reachy_mini.media.camera_constants import ReachyMiniWirelessCamSpecs
    from reachy_mini.media.camera_utils import intrinsics_for_size
    from reachy_mini.vision.face_detector import Face
    from reachy_mini_conversation_app.moves import REST_ANTENNAS
    specs=ReachyMiniWirelessCamSpecs()
    w,h,_,crop=specs.default_resolution.value
    camera=SimpleNamespace(resolution=(w,h),D=specs.D,
                           K=intrinsics_for_size(specs.K,crop,(w,h)))
    now=101.
    robot=Robot()
    robot.media=SimpleNamespace(camera=camera,get_output_audio_samplerate=lambda:16000)
    robot.follow=SpeakerFollow(lambda:now)
    # Virtual calibration fixture. The real detector and video tap are
    # exercised separately with a running GStreamer pipeline below.
    with patch('native_motion.FaceStream',return_value=object()):
        robot.use_reachy_motion()
    with patch('follow.time.sleep'):
        assert robot.start_conversation_motion()
    with patch('client.time.monotonic',side_effect=lambda:now):
        manager=movement_manager(robot)
        manager.set_head_tracking(True)
        def landmarks(x,y):
            u,v=x*319,y*179
            return ([Face((u-12,v-14,24,28),(u-6,v-3),(u+6,v-3),(u,v),.96)],320,180)
        def advance(count, face=None, speaking=False):
            nonlocal now
            poses=[]
            for n in range(count):
                now+=.01
                manager._poll_signals(now)
                if n%25==0 and face is False:
                    robot.follow.observe(now,None,detections=([],320,180))
                elif n%25==0 and face is not None:
                    robot.follow.observe(now,face,detections=landmarks(*face))
                if speaking and n%2==0:
                    # Numeric loudness fixture, never connected to an audio output.
                    robot.media.speech_motion.feed(np.full(320,.2,dtype=np.float32))
                    GLib.MainContext.default().iteration(False)
                manager._update_primary_motion(now)
                head,ears,base=manager._get_primary_pose(now)
                manager._issue_control_command(head,manager._calculate_blended_antennas(ears),base)
                assert not robot.follow.status()['fault'],robot.follow.status()
                assert robot.follow.status()['sdk_gaze']
                poses.append(orientation(robot.measured))
            values=np.array(poses)
            assert max(values[:,1])<=DOWN and max(abs(values[:,0]))<=SEARCH_SIDE+.001
            return values
        advance(300)
        assert manager._head_tracking
        assert len(robot.sent)==1 and tuple(robot.sent[0][1])==REST_ANTENNAS
        robot.acknowledge_speech()
        gestures=advance(160,speaking=True)
        assert min(gestures[:,1])<-.15 and max(abs(gestures[:,2]))>.25
        advance(300)
        targets=[a for _,a,_ in robot.sent if a is not None]
        assert len(targets)>2 and all(right<-.15 and left>.15 for right,left in targets)
        assert np.allclose(targets[-1],REST_ANTENNAS,atol=.0021)
        sent=len(robot.sent)
        advance(100)
        assert len(robot.sent)==sent
        assert robot.follow.listening() and not robot.follow.needs_preview()
        left=advance(250,(.13,.5))
        assert left[-1,0]>30.
        assert robot.get_tracked_face(wait=False).detected
        # Reachy's selector rejects a one-frame jump to another person.
        advance(5,(.81,.5))
        assert not robot.get_tracked_face(wait=False).detected
        advance(30,(.14,.5))
        assert robot.get_tracked_face(wait=False).detected
        manager.set_speaking(True)
        robot.acknowledge_speech()
        held=advance(90,(.80,.5),True)
        assert robot.follow.status()['speaking_hold'] and min(held[:,0])>28
        assert max(abs(held[:,2]))>.2
        # Queue one last playback callback. A page must cancel that too.
        robot.media.speech_motion.feed(np.full(320,.2,dtype=np.float32))
        robot.hold_page_pose()
        manager.clear_move_queue()
        manager.set_speaking(False)
        n=len(robot.sent)
        robot.acknowledge_speech()
        advance(150,(.95,.95),True)
        assert len(robot.sent)==n
        assert robot.media.speech_motion.offset(now)==(0.,0.,0.)
        robot.release_page_pose()
        right=advance(480,(.88,.5))
        assert right[-1,0]<-30.
        manager.set_speaking(True)
        advance(20)
        assert robot.follow.status()['speaking_hold']
        manager.set_speaking(False)
        advance(1)
        assert not robot.follow.status()['speaking_hold']
        down=advance(350,(.5,.98))
        assert 0 < down[-1,1] <= robot.follow.status()['down_travel']
        assert not robot.follow.status()['fault']
        robot.follow.enable(False)
        manager.set_speaking(True)
        manager.set_speaking(False)
        advance(280,(.9,.8))
        assert not robot.follow.status()['enabled']
        assert np.allclose(robot.measured,np.eye(4))
        # A moving face with simulated camera feedback, more than 20 silent
        # seconds after enabling. Include a short loss and a full departure.
        assert robot.follow.enable(True)
        advance(2100)
        swings=[]
        for i,azimuth in enumerate(np.r_[np.linspace(0,25,45),np.linspace(25,-25,90)]):
            yaw=orientation(robot.measured)[0]
            x=.5+np.tan(np.deg2rad(yaw-azimuth))*camera.K[0,0]/w
            swings.append(advance(7,False if i in (24,25,26) else (x,.5))[-1,0])
        assert max(swings)>18 and swings[-1]<-18,(max(swings),swings[-1])
        advance(400,False)
        assert np.allclose(robot.measured,np.eye(4))
        print('SILENT_WALK_AND_REACQUISITION_OK',round(max(swings),1),
              round(min(swings),1),'degrees',file=sys.stderr)
        robot.disable_wobbling()
        print('REACHY_FACE_TRACKER_SPEECH_FREEZE_OK',file=sys.stderr)
        print('WIRELESS_SDK_OK',w,h,'idle sends',1,'yaw',round(left[-1,0],1),
              round(right[-1,0],1),'max tilt',round(down[:,1].max(),2),
              'antenna rest',REST_ANTENNAS,file=sys.stderr)


def check_wireless_feedback():
    """Pass fresh and repeated poses through the installed SDK's actual decoder cache."""
    from unittest.mock import patch
    from reachy_mini.io.ws_client import WSClient
    from reachy_mini.io.protocol import HeadPoseMsg
    from follow import HeadFeedback,SpeakerFollow,head_pose
    from test_follow import Robot
    source=SimpleNamespace(head_pose_received=threading.Event())
    robot=Robot()
    now=20.
    f=robot.follow=SpeakerFollow(lambda:now)
    robot._motion_feedback=HeadFeedback(source,lambda:now)

    def sample(pitch):
        pose=head_pose(f._yaw,pitch,f._roll).tolist()
        WSClient._dispatch(source,HeadPoseMsg(head_pose=pose))

    def upright(dt):
        nonlocal now
        now+=dt
        sample(2.14)

    with patch('follow.time.sleep',side_effect=upright):
        assert robot.start_conversation_motion()
    # Use a 100 Hz controller, 50 Hz sensor packets, and the last observed
    # post-greeting range. The readings in this check are simulated.
    f._pitch=-.225
    for i in range(400):
        now+=.01
        if i%2==0:
            sample(1.11+(.06 if i%4 else -.06))
        if i==120:
            f.speech()
        if i>=120 and i%20==0:
            f.observe(now,(.04,.46))
        robot.set_target(head=head_pose(0,0))
        assert not f.status()['fault'],f.status()
    assert f._yaw>30 and f._pitch==0 and f.status()['down_travel']==1.36
    # A cached pose is not a continuous stream even when its angles are reasonable.
    for _ in range(28):
        now+=.01
        robot.set_target(head=head_pose(0,0))
    assert f.status()['fault_reason']=='Stale head position',f.status()
    print('SDK_FEEDBACK_OK fresh packets, tracking, stale stop',file=sys.stderr)


def client_check():
    from contextlib import redirect_stdout
    from unittest.mock import MagicMock
    from reachy_mini.media.webrtc_client_gstreamer import Gst
    from document_camera import capture
    from services import movement_manager
    Gst.init(None)
    check_motion_loop()
    check_wireless_motion()
    # The deliberately triggered stop prints a diagnostic. Keep stdout
    # reserved for the serialized image stream below.
    with redirect_stdout(sys.stderr):
        check_wireless_feedback()
    robot=MagicMock()
    manager=movement_manager(robot)
    for delay in (1,10,60,3600):
        manager._update_primary_motion(manager._now()+delay)
        assert not manager.get_status()['breathing_active']
    print('QUIET_IDLE_OK',file=sys.stderr)
    stream_checked=False
    for line in sys.stdin.buffer:
        w,h,encoded=json.loads(line)
        bgr=base64.b64decode(encoded)
        assert len(bgr)==w*h*3
        # The preview is always 720p. The upstream image may contain more detail.
        pipeline=Gst.parse_launch(
            'appsrc is-live=true do-timestamp=true format=time name=input ! '
            f'video/x-raw,format=BGR,width={w},height={h},framerate=10/1 ! '
            'queue ! videoconvert ! videoscale ! video/x-raw,width=1280,height=720 ! '
            'videorate ! appsink max-buffers=1 drop=true sync=false name=video')
        src=pipeline.get_by_name('input')
        sink=pipeline.get_by_name('video')
        pipeline.set_state(Gst.State.PLAYING)
        stop=threading.Event()
        def feed():
            while not stop.wait(.085):
                src.emit('push-buffer',Gst.Buffer.new_wrapped(bgr))
        producer=threading.Thread(target=feed,daemon=True)
        producer.start()
        try:
            assert sink.try_pull_sample(3*Gst.SECOND) is not None
            camera=SimpleNamespace(_appsink_video=sink)
            if w==1280 and h==720 and not stream_checked:
                from native_motion import FaceStream
                tracker=FaceStream(camera)
                tracker.start()
                try:
                    # A previously decoded sample can predate the new tap.
                    for _ in range(4):
                        assert sink.try_pull_sample(Gst.SECOND) is not None
                        sample=tracker.read()
                        if sample: break
                    assert sample and not sample[1] and sample[2:]==(320,180)
                finally:
                    tracker.stop()
                assert tracker.read() is None
                stream_checked=True
                print('REACHY_YUNET_SHARED_STREAM_OK',file=sys.stderr)
            result=capture(camera,lambda:False)
            assert result and result['source_size']==(w,h) and result['burst']>=3
            assert sink.try_pull_sample(Gst.SECOND) is not None
            print(json.dumps(result),flush=True)
        finally:
            stop.set()
            producer.join()
            pipeline.set_state(Gst.State.NULL)


def model_check():
    from session_controls import paths
    from mlx_vlm import load,stream_generate
    from page_reader import transcribe
    model,processor=load(str(paths()['gemma12']))
    for i,photo in enumerate(json.load(sys.stdin),1):
        answer=transcribe(model,processor,stream_generate,photo,'en_US',lambda:False)
        assert all(s in answer.lower() for s in ('library','blue book','may 16')),answer
        assert 'thank you' not in answer.lower() and 'return' in answer.lower(),answer
        print('Confirmed synthetic summary',i,flush=True)
    print('BURST_READING_OK',flush=True)


def main():
    from test_document_camera import sheet
    from page_reader import decode_photo
    import tempfile
    server,client=run.commands()
    photos=[]
    env=run.options()
    with tempfile.TemporaryDirectory() as tmp:
        env['ZIGGY_DATA_DIR']=tmp
        with subprocess.Popen([client[0],'-Bsu',__file__,'client'],env=env,
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE) as media:
            for w,h,a in [(1280,720,0),(1280,720,3),(1280,720,-4),(1920,1080,2),(3840,2592,-2)]:
                image=sheet(w,h,a)
                encoded=base64.b64encode(image.tobytes()).decode()
                media.stdin.write((json.dumps([w,h,encoded])+'\n').encode())
                media.stdin.flush()
                frame=json.loads(media.stdout.readline())
                raw=frame['frame'].split(',')[1]
                decoded=decode_photo(raw)
                assert decoded.size==(w,h) and frame['page_size']==[w,h]
                if h==720:
                    import numpy as np
                    assert frame['frame'].startswith('data:image/png;base64,')
                    np.testing.assert_array_equal(np.asarray(decoded),image[:,:,::-1])
                print(frame['source_size'],'to',decoded.size,'pixels',flush=True)
                photos.append(raw)
            media.stdin.close()
            assert media.wait(20)==0
        if sys.argv[1:]==['--camera-only']:
            print('CAPTURE_OK',flush=True)
            return
        subprocess.run([server[0],'-Bs',__file__,'model'],env=env,check=True,
                       input=json.dumps(photos).encode(),timeout=130)


if __name__=='__main__':
    if sys.argv[1:]==['client']:
        client_check()
    elif sys.argv[1:]==['model']:
        model_check()
    else:
        main()
