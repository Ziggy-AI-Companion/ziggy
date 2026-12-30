"""Run Reachy's installed 1.16 HTTP routes, face tracking, gesture composition
and Conversation App manager in memory. No robot, model download, audio or camera.
Run with client-env/bin/python -Bs check_onboard.py in this folder.
"""
import os
from types import SimpleNamespace
import threading
import time
from unittest.mock import MagicMock, patch

import run

os.environ.update(run.options())

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from reachy_mini import ReachyMini
from reachy_mini.daemon.app.dependencies import get_daemon, get_backend
from reachy_mini.daemon.app.routers import media, move, state, daemon, motors
from reachy_mini.daemon.backend.abstract import Backend
from reachy_mini.daemon.robot_app_lock import RobotAppLock
from reachy_mini.io.protocol import MotorControlMode
from reachy_mini.kinematics.analytical_kinematics import AnalyticalKinematics
from reachy_mini.motion.goto import GotoMove
from reachy_mini.utils import create_head_pose
from reachy_mini.vision.look_at import default_head_to_camera_transform
from client import wired_robot
from follow import orientation
from front_clearance import PoseStream, RELIEF
from services import movement_manager


def main():
    # Never construct a device transport, a real camera pipeline or a motor port.
    b = Backend.__new__(Backend)
    b.ready = threading.Event()
    b.ready.set()
    b._tracking_lock = threading.Lock()
    b._tracking_alpha, b._tracking_lost_timeout = .15, 2.
    b._tracking_enabled = False
    b._tracking_requested_weight = 0.
    b._tracker = None
    b._active_move_depth = 0
    b._media_server = MagicMock()
    b._speech_offsets = (0.,)*6
    b.clear_tracking_aim()
    b.current_head_pose = b.target_head_pose = np.eye(4)
    b.target_body_yaw = 0.
    b.target_antenna_joint_positions = np.radians([-10.,10.])
    b.get_present_head_joint_positions = lambda: np.zeros(7)
    b.get_present_antenna_joint_positions = lambda: b.target_antenna_joint_positions
    b._play_move_lock = threading.RLock()
    b._on_wake_up_callback = None
    b.fake_mode = MotorControlMode.Enabled
    b.get_motor_control_mode = lambda: b.fake_mode
    b.set_motor_control_mode = lambda mode: setattr(b,'fake_mode',mode)
    b.play_sound = MagicMock()
    async def fake_target(head, antennas=None, **kwargs):
        b.target_head_pose=b.current_head_pose=head.copy()
        if antennas is not None:
            b.target_antenna_joint_positions=antennas
    b.goto_target=fake_target
    b.head_kinematics = MagicMock()
    b.head_kinematics.ik.return_value = np.zeros(7)
    app = FastAPI()
    device = SimpleNamespace(backend=b, robot_app_lock=RobotAppLock())
    app.dependency_overrides[get_backend] = lambda:b
    app.dependency_overrides[get_daemon] = lambda:device
    for router in (media.router, move.router, state.router, daemon.router, motors.router):
        app.include_router(router, prefix='/api')
    commands=[]
    with TestClient(app) as client, patch('reachy_mini.daemon.backend.abstract.FaceTracker') as tracker:
        def send(route, body=None):
            response = (client.get('/api/'+route) if body is None else
                        client.post('/api/'+route, json=body))
            response.raise_for_status()
            if body is not None:
                commands.append(route)
            return response.json()

        with patch.object(ReachyMini,'__init__',return_value=None):
            robot=wired_robot()
        robot.follow.api=send
        robot.lock_level_motion()
        robot.start_conversation_motion()
        manager=movement_manager(robot)
        f=robot.follow
        f.sync(lambda:True, lambda:False, 1.)
        assert b._tracking_enabled and b._tracking_requested_weight==1 and f.gestures
        assert b._media_server.enable_wobbling.called
        current=len(commands)
        for _ in range(100):
            manager._issue_control_command(np.eye(4),(-.15,.15),0.)
        assert len(commands)==current and not f.fault
        print('Stock manager ticks did not write any targets')
        # Inject a synthetic face detection *after* the camera detector. Keep
        # the SDK's projection, easing, speech offsets and IK call intact.
        b.T_head_cam = default_head_to_camera_transform()
        tracker.return_value.latest.return_value = SimpleNamespace(
            center=(.35,-.25),roll=0.,width=1280,height=720,
            camera_matrix=np.array([[850.,0.,640.],[0.,850.,360.],[0.,0.,1.]]),
            distortion=np.zeros(5),timestamp=time.monotonic())
        for _ in range(14):
            b.step_head_tracking()
        assert b.get_tracked_face().detected
        b.update_target_head_joints_from_ik()
        gaze=b.head_kinematics.ik.call_args.args[0].copy()
        assert abs(orientation(gaze)[0])>2., orientation(gaze)
        speak=b._media_server.enable_wobbling.call_args.args[0]
        speak((0.,0.,0.,.02,-.02,.01))
        b.update_target_head_joints_from_ik()
        view=b.head_kinematics.ik.call_args.args[0].copy()
        assert not np.allclose(view,gaze)
        print('Reachy calculated a new gaze and added a speech gesture')
        b.current_head_pose=view.copy()
        robot.hold_page_pose()
        assert not b._tracking_enabled and not any(b._speech_offsets)
        assert not f.fault and f.held
        assert robot.wait_for_stillness(lambda:False)
        count=len(commands)
        for i in range(100):
            manager._issue_control_command(np.eye(4),(.2,-.2),0.)
            robot.acknowledge_speech()
            f.sync(lambda:True,lambda:True,2.+i)
            b.step_head_tracking()
            b.update_target_head_joints_from_ik()
            np.testing.assert_allclose(b.head_kinematics.ik.call_args.args[0],view,atol=1e-6)
        assert len(commands)==count
        print('Page hold preserved view through 100 playback ticks with zero new targets')
        robot.release_page_pose()
        f.sync(lambda:False,lambda:False,103.)
        assert not b._tracking_enabled
        f.sync(lambda:True,lambda:False,104.)
        assert b._tracking_enabled and f.gestures
        # No transport. Send the real SDK task into the Pi's interpolation
        # and kinematics code, from the tilted entry seen during room search.
        b.current_head_pose=create_head_pose(roll=21.9,pitch=-.46,yaw=-7.65,degrees=True)
        ik=AnalyticalKinematics()
        requested=[]
        def perform(task):
            target=np.asarray(task.head).reshape(4,4)
            requested.append(round(orientation(target)[0]))
            assert task.antennas is None and not b._tracking_enabled
            legs=GotoMove(b.current_head_pose,target,b.target_antenna_joint_positions,
                          None,0.,task.body_yaw,task.duration,task.method)
            for t in np.linspace(0,task.duration,101):
                head,ears,base=legs.evaluate(t)
                np.testing.assert_allclose(ears,b.target_antenna_joint_positions)
                assert orientation(head)[1]<4. and np.isfinite(ik.ik(head,body_yaw=base)).all()
            b.current_head_pose=head
            return len(requested)
        robot.client=MagicMock()
        robot.client.send_task_request.side_effect=perform
        robot.hold_page_pose()
        assert robot.prepare_scan(lambda:False)
        for side in ('left','front','right','front'):
            assert robot.scan_to(side,lambda:False)
        assert requested==[0,40,0,-40,0] and robot.client.wait_for_task_completion.call_count==5
        robot.release_page_pose()
        f.sync(lambda:True,lambda:False,105.)
        assert b._tracking_enabled and f.gestures and not f.fault
        print('Five native tasks, 505 interpolated poses, centered and tracking again')

        # Pass a downward observation through the real daemon routes. The
        # controller must clear the old aim and resume full tracking immediately
        # without ever starting a second process that drives the motors.
        from reachy_mini.io.protocol import HeadPoseMsg
        f.feedback = PoseStream(robot.client)
        def tick(when):
            robot.client._last_head_pose = HeadPoseMsg(head_pose=b.current_head_pose.tolist())
            f.sync(lambda:True, lambda:True, when)
            assert not f.fault, f.fault

        obs = tracker.return_value.latest.return_value
        obs.center = (.12, .75)
        b.current_head_pose = create_head_pose(pitch=16.3, yaw=21, roll=2, degrees=True)
        b.step_head_tracking()
        assert b._tracking_aim is not None
        current = len(commands)
        tick(106.)
        assert b._tracking_aim is None and f.gestures
        assert b._tracking_requested_weight == 1.
        assert commands[current:].count('move/set_target') == 1
        assert b._tracking_enabled
        b.update_target_head_joints_from_ik()
        b.current_head_pose = b.head_kinematics.ik.call_args.args[0].copy()
        np.testing.assert_allclose(orientation(b.current_head_pose), (21, RELIEF, 2), atol=1e-5)
        current = len(commands)
        # Replay 51s of a low or missing face on the controller clock.
        # No throttled weight, Mac re-aiming or extra start/stop requests.
        for i in range(1, 256):
            obs.center = (.12, .75) if i<=130 else None
            obs.timestamp = time.monotonic()
            b.step_head_tracking()
            b.current_head_pose = create_head_pose(pitch=17, yaw=35, degrees=True)
            tick(106. + i*.2)
            assert b._tracking_enabled and b._tracking_requested_weight==1. and f.gestures
        assert len(commands) == current
        b.current_head_pose=np.eye(4)
        headings=[]
        for x in (.72,-.72):
            obs.center=(x, -.4)
            for i in range(20):
                obs.timestamp=time.monotonic()
                b.step_head_tracking()
            b.update_target_head_joints_from_ik()
            headings.append(orientation(b.head_kinematics.ik.call_args.args[0])[0])
        assert headings[0]*headings[1]<0 and min(map(abs,headings))>8,headings
        assert len(commands)==current
        print('Native full tracking after dip, 51s replay, left/right targets',np.round(headings,1))
        # Use the installed daemon's real async tasks, routes, torque changes
        # and pose definitions. Only the physical actuators and sound are fake.
        resumed=[]
        f.after_wake=lambda:resumed.append(b.current_head_pose.copy())
        for rest, phase in ((True,'resting'),(False,'awake')):
            assert f.request_rest(rest)
            until=time.monotonic()+10
            while f.rest_phase!=phase or f.wake_pending:
                tick(time.monotonic())
                assert time.monotonic()<until, f.rest_phase
                time.sleep(.04)
            if rest:
                assert not b._tracking_enabled and not f.gestures and not resumed
                assert b.fake_mode==MotorControlMode.Disabled
        assert len(resumed)==1 and b.fake_mode==MotorControlMode.Enabled
        np.testing.assert_allclose(resumed[0],b.INIT_HEAD_POSE)
        tick(time.monotonic())
        assert b._tracking_enabled and f.gestures
        print('Native sleep and wake verified with the real daemon routes and simulated motors')
        robot.disable_wobbling()
        assert not b._tracking_enabled and not any(b._speech_offsets)
        print('Verified pause, permitted resume and clean shutdown')


if __name__=='__main__':
    main()
