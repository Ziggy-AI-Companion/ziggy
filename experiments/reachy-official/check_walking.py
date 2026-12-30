"""Replay a local clip into the real tracker and an in-memory motor recorder.

No robot, dashboard, microphone, speech cues or external services. The camera
doesn't turn with the simulated head, so this tests which commands we send
and when, not whether a physical robot would keep a person in view.
"""
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import run


def play(path):
    import cv2
    cap=cv2.VideoCapture(str(path))
    fps=cap.get(cv2.CAP_PROP_FPS)
    assert cap.isOpened() and 1<=fps<=120
    cmd=[run.HERE/'client-env/bin/python','-Bsu',__file__,'--memory-camera',str(fps)]
    try:
        with subprocess.Popen(cmd,env=run.options(),stdin=subprocess.PIPE) as sink:
            while True:
                ok,frame=cap.read()
                if not ok:
                    break
                sink.stdin.write(cv2.resize(frame,(1280,720)).tobytes())
            sink.stdin.close()
            assert sink.wait(timeout=12)==0
    finally:
        cap.release()


def simulate(fps):
    from reachy_mini.media.webrtc_client_gstreamer import Gst
    from reachy_mini.media.camera_constants import ReachyMiniWirelessCamSpecs
    from reachy_mini.media.camera_utils import intrinsics_for_size
    from follow import orientation,watch
    from services import movement_manager
    from test_follow import Robot
    Gst.init(None)
    specs=ReachyMiniWirelessCamSpecs()
    w,h,_,crop=specs.default_resolution.value
    assert (w,h)==(1280,720)
    pipe=Gst.parse_launch('appsrc is-live=true do-timestamp=true format=time name=input ! '
                          'video/x-raw,format=BGR,width=1280,height=720,framerate=30/1 ! '
                          'queue ! appsink max-buffers=1 drop=true sync=false name=video')
    src,sink=pipe.get_by_name('input'),pipe.get_by_name('video')
    camera=SimpleNamespace(resolution=(w,h),D=specs.D,K=intrinsics_for_size(specs.K,crop,(w,h)),
                           _appsink_video=sink)
    robot=Robot()
    robot.media=SimpleNamespace(camera=camera,get_output_audio_samplerate=lambda:16000)
    manager=movement_manager(robot)
    stop=threading.Event()
    worker=threading.Thread(target=watch,args=(robot,stop,lambda:True,lambda:None),daemon=True)
    pipe.set_state(Gst.State.PLAYING)
    try:
        def push(data):
            src.emit('push-buffer',Gst.Buffer.new_wrapped(data))
        push(bytes(w*h*3))
        assert sink.try_pull_sample(2*Gst.SECOND) is not None
        robot.use_reachy_motion()
        assert robot.follow.status()['native_camera']
        assert robot.start_conversation_motion()
        manager.set_head_tracking(True)
        manager.start()
        worker.start()
        started=time.monotonic()
        frames=0
        targets=set()
        first_turn=None
        positions=[]
        while data:=sys.stdin.buffer.read(w*h*3):
            assert len(data)==w*h*3
            time.sleep(max(0.,started+frames/fps-time.monotonic()))
            push(data)
            frames+=1
            face=robot.follow.tracked_face()
            if face:
                targets.add(face[2])
            pos=orientation(robot.measured)
            positions.append(pos)
            if first_turn is None and abs(pos[0])>1:
                first_turn=round(time.monotonic()-started,3)
            assert not robot.follow.status()['fault'],robot.follow.status()['fault_reason']
        assert robot.follow.status()['native_camera'] and worker.is_alive()
        assert len(targets)>2 and first_turn is not None
        yaw=[p[0] for p in positions]
        print(json.dumps(dict(frames=frames,seconds=round(frames/fps,2),target_frames=len(targets),
                              first_turn_seconds=first_turn,lowest_yaw=round(min(yaw),2),
                              highest_yaw=round(max(yaw),2),speech_events=0)))
    finally:
        stop.set()
        if worker.ident is not None:
            worker.join(timeout=2)
            manager.stop(reset_to_neutral=False)
        pipe.set_state(Gst.State.NULL)


if __name__=='__main__':
    if sys.argv[1]=='--memory-camera':
        simulate(float(sys.argv[2]))
    else:
        play(Path(sys.argv[1]))
