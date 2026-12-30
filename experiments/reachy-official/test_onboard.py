"""Wired control contract. No USB, camera, network, cloud, or motors."""
import unittest
from unittest.mock import patch

import numpy as np

from follow import SpeakerFollow, head_pose, orientation
from onboard import OnboardRobot, MotionError, Handoff


# December 24 sessions. Only elapsed time, target and encoder angles, in degrees.
TILT = [(0.,-7.474,-5.225),(.0587,-7.848,-5.29),(.1171,-8.186,-5.396),
        (.176,-8.052,-5.414),(.2302,-7.729,-5.431),(.2873,-7.393,-5.535),
        (.3408,-7.1,-5.673),(.3974,-7.1,-5.837),(.4552,-7.206,-5.834),
        (.5125,-7.1,-5.834),(.5686,-7.1,-5.815),(.6259,-7.1,-5.79),
        (.6818,-7.1,-5.79),(.744,-7.1,-5.81),(.8056,-7.1,-5.771)]
YAW = [(0.,-13.065,-14.362),(.0623,-11.943,-14.418),(.1247,-10.82,-14.411),
       (.1831,-10.533,-14.417),(.245,-10.533,-14.411),(.3072,-10.533,-14.363),
       (.3667,-10.486,-14.263),(.4237,-10.438,-14.316),(.479,-10.438,-14.322),
       (.5415,-10.438,-14.316),(.5991,-10.438,-14.322),(.6573,-10.437,-14.316),
       (.713,-10.437,-14.311),(.7663,-10.437,-14.311),(.8239,-10.437,-14.374)]


class Daemon:
    def __init__(self):
        self.calls = []
        self.slot = 'free'
        self.pose = head_pose(-12.,-3.)
        self.ears = [-.17,.17]
        self.joints = [0.]*7
        self.reject = None
        self.stuck = False
        self.mode = 'enabled'
        self.running = []

    def __call__(self, path, body=None):
        if path == 'daemon/robot-app-lock-status':
            return dict(state=self.slot)
        if path.startswith('state/full?'):
            return dict(control_mode=self.mode,head_pose=dict(m=self.pose.ravel().tolist()),
                        antennas_position=self.ears,head_joints=self.joints)
        self.calls.append((path,body))
        if path == self.reject:
            return dict(status='ignored')
        if path == 'move/running':
            return self.running
        if path == 'motors/set_mode/enabled':
            self.mode='enabled'
            return {'status':'enabled'}
        if path == 'move/play/goto_sleep':
            self.pose = head_pose(0.,24.)
            self.pose[2,3] = -.044
            self.mode='disabled'
            return {'uuid':'sleep-fixture'}
        if path == 'move/play/wake_up':
            assert self.mode=='enabled'
            self.pose=np.eye(4)
            return {'uuid':'wake-fixture'}
        if path == 'move/set_target':
            if 'target_antennas' in body:
                self.ears = body['target_antennas']
            if 'target_head_pose' in body:
                self.pose = np.array(body['target_head_pose']['m']).reshape(4,4)
        return dict(status='ok',enabled=path.endswith('/enable'))

    def paths(self):
        return [x[0] for x in self.calls]


class SDK:
    def __init__(self, host):
        self.sdk_targets = []
        self.moves = []
        self.asleep = False

    def set_target(self, **kwargs):
        self.sdk_targets.append(kwargs)

    def goto_target(self, head, **kwargs):
        self.moves.append(head)
        if not self.follow.api.stuck:
            self.follow.api.pose = head

    def goto_sleep(self):
        self.asleep = True


class Robot(OnboardRobot, SDK):
    # The offline interpreter does not require Reachy's client packages.
    @staticmethod
    def _scan_pose(view):
        return head_pose({'left':40.,'right':-40.,'front':0.}[view],0.)


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.robot = Robot(host='invalid')
        self.f = self.robot.follow
        self.board = self.f.api = Daemon()
        self.robot.lock_level_motion()
        self.robot.start_conversation_motion()
        self.board.calls.clear()
        self.tick()

    def tick(self, now=0., allowed=True):
        self.f.sync(lambda:allowed, lambda:True, now)

    def test_wake_while_lowering_is_queued_once_without_motor_conflict(self):
        wake=[]
        self.f.after_wake=lambda:wake.append(self.f.rest_phase)
        self.assertTrue(self.f.request_rest(True))
        self.tick(1,False)
        self.board.running=[{'uuid':'sleep-fixture'}]
        self.assertEqual(self.f.rest_phase,'lowering')
        self.assertFalse(self.f.tracking or self.f.gestures)
        for t in (2,3,4):
            self.assertTrue(self.f.request_rest(False))
            self.tick(t,False)
        self.assertNotIn('move/play/wake_up',self.board.paths())
        self.board.running=[]
        for t in (5,6,7,8):
            self.tick(t,False)
        self.assertEqual(wake,['awake'])
        self.tick(9)
        self.assertTrue(self.f.tracking and self.f.gestures)
        for path in ('move/play/goto_sleep','move/play/wake_up','motors/set_mode/enabled'):
            self.assertEqual(self.board.paths().count(path),1)
        self.assertNotIn('move/set_target',self.board.paths())

    def test_rest_idempotent_and_follow_off_survives_wake(self):
        self.f.enable(False)
        self.f.request_rest(True)
        self.tick(1,False)
        self.tick(2,False)
        self.assertEqual(self.f.rest_phase,'resting')
        self.f.request_rest(True)
        self.tick(92,False)
        self.assertEqual(self.board.paths().count('move/play/goto_sleep'),1)
        self.f.request_rest(False)
        for t in (93,94,95,96):
            self.tick(t)
        self.assertFalse(self.f.tracking or self.f.wanted or self.f.fault)

    def test_rest_lost_ownership_and_unverified_wake_do_not_resume(self):
        self.f.request_rest(True)
        self.tick(1,False)
        self.tick(2,False)
        self.board.slot='other'
        self.f.request_rest(False)
        self.tick(3,False)
        self.assertTrue(self.f.handoff)
        self.assertNotIn('motors/set_mode/enabled',self.board.paths())

    def test_rest_does_not_override_letter_or_confirm_unfinished_motion(self):
        self.f.hold()
        self.assertFalse(self.f.request_rest(True))
        self.f.release()
        self.f.request_rest(True)
        self.tick(1,False)
        self.board.mode='enabled'
        self.tick(2,False)
        self.assertEqual(self.f.rest_phase,'lowering')
        self.tick(15,False)
        self.assertTrue(self.f.fault)
        self.assertFalse(self.f.tracking)

    def test_onboard_only_through_both_recorded_failures(self):
        self.assertEqual(self.board.calls,[('media/tracking/enable',{'weight':1.}),
                                           ('media/wobbling/enable',{})])
        for name,ref,lead,samples in [('yaw',-.825,3.,YAW), ('tilt',2.11,.85,TILT)]:
            # The former controller stopped. Replay the same physical positions
            # while the Conversation App emits a new pose every tick.
            old = SpeakerFollow()
            with self.assertRaisesRegex(ValueError,'No progress on '+name):
                for t,sent,measured in samples:
                    old._paced(name,sent,sent,measured-ref,lead,6.,.01,t)
            for t,sent,measured in samples:
                self.board.pose = head_pose(measured if name=='yaw' else 0.,
                                            measured if name=='tilt' else 0.)
                self.robot.set_target(head=head_pose(sent,0.),antennas=[.2,-.2],body_yaw=0.)
                self.tick(t)
        self.assertTrue(self.f.status()['following'])
        self.assertFalse(self.f.status()['fault'])
        self.assertEqual(len(self.board.calls),2)
        self.assertFalse(self.robot.sdk_targets)

    def test_freeze_both_axes_ears_and_talk_until_reader_releases(self):
        self.robot.acknowledge_speech()
        self.tick(.1)
        original = self.board.pose.copy()
        self.robot.hold_page_pose()
        np.testing.assert_array_equal(self.board.pose,original)
        self.assertEqual(self.board.paths()[-3:],['media/wobbling/disable','move/set_target','media/tracking/disable'])
        self.assertFalse(self.f.tracking or self.f.gestures)
        held = list(self.board.calls)
        for i in range(6):
            self.robot.acknowledge_speech()
            self.robot.set_target(head=np.eye(4),antennas=[1.,1.])
            self.robot.goto_target(head=np.eye(4))
            self.robot.set_target_head_pose(np.eye(4))
            self.robot.set_target_body_yaw(.5)
            self.robot.set_target_antenna_joint_positions([.3,.3])
            self.robot.start_head_tracking()
            self.robot.hold_page_pose()
            self.tick(i+1)
        self.assertTrue(self.robot.wait_for_stillness(lambda:False))
        self.assertEqual(self.board.calls,held)
        self.assertFalse(self.robot.moves or self.robot.sdk_targets)
        self.robot.release_page_pose()
        self.tick(9.,False)
        self.assertEqual(self.board.calls,held)
        self.tick(10.)
        self.assertEqual(self.board.paths()[-2:],['media/tracking/enable','media/wobbling/enable'])

    def test_no_automatic_follow_if_stopped_while_reading(self):
        self.robot.hold_page_pose()
        self.f.enable(False)
        self.robot.release_page_pose()
        self.tick(1.)
        self.assertFalse(self.f.tracking)
        self.assertTrue(self.f.gestures)
        self.assertFalse(self.f.enable(True,horizontal_only=True))

    def test_one_brief_antenna_acknowledgement_without_head_stream(self):
        self.robot.acknowledge_speech()
        for i in range(200):
            self.tick(i*.08)
        self.assertEqual(self.board.paths().count('move/set_target'),2)
        for path,body in self.board.calls[2:]:
            self.assertEqual(list(body),['target_antennas'])
        np.testing.assert_allclose(np.degrees(self.board.ears),[-10.,10.])

    def test_open_alert_preserves_gaze_without_overriding_user_or_page(self):
        before=list(self.board.paths())
        for i in range(3):
            self.f.set_incident(True)
            self.robot.acknowledge_speech()
            self.tick(i+1)
            self.assertTrue(self.f.tracking and self.f.face)
            self.assertFalse(self.f.gestures or self.f.cue.is_set())
        self.f.set_incident(False)
        self.tick(4)
        self.assertEqual(self.board.paths(),before+['media/wobbling/disable','media/wobbling/enable'])
        self.assertTrue(self.f.tracking and self.f.gestures)
        self.robot.hold_page_pose()
        self.f.set_incident(True)
        self.tick(5)
        self.assertFalse(self.f.tracking or self.f.gestures)
        self.robot.release_page_pose()
        self.tick(6)
        self.assertTrue(self.f.tracking and not self.f.gestures)
        self.f.enable(False)
        self.tick(7)
        self.f.set_incident(False)
        self.tick(8)
        self.assertFalse(self.f.wanted or self.f.tracking)

    def test_mute_standby_and_paused_video_preempt_and_resume(self):
        for i in range(3):
            self.tick(i+1,False)
            self.assertFalse(self.f.tracking or self.f.gestures)
            self.tick(i+1.5)
            self.assertTrue(self.f.tracking and self.f.gestures)

    def test_no_commands_to_other_owner_including_shutdown(self):
        self.board.slot = 'remote_session'
        before = list(self.board.calls)
        self.tick(2.)
        self.assertTrue(self.f.fault)
        self.robot.disable_wobbling()
        self.assertEqual(self.board.calls,before)
        with self.assertRaises(Handoff):
            self.robot.goto_sleep()

    def test_failed_pin_does_not_capture_or_resume(self):
        self.board.reject='move/set_target'
        with self.assertRaises(MotionError):
            self.robot.hold_page_pose()
        self.assertFalse(self.f.tracking or self.f.gestures)
        self.robot.release_page_pose()
        self.tick(1.)
        self.assertFalse(self.f.tracking)

    def test_move_rejected_or_invalid_feedback_never_retried(self):
        self.board.reject = 'media/tracking/disable'
        with self.assertRaises(MotionError):
            self.robot.hold_page_pose()
        self.assertTrue(self.f.fault)
        self.assertFalse(self.f.enable(True))

    def test_stationary_check_requires_head_and_both_ears(self):
        self.robot.hold_page_pose()
        for field in ('joints','ears'):
            def move():
                a=getattr(self.board,field)
                a[-1] += .01
            count=iter([False]*7+[True])
            with patch('onboard.time.sleep',side_effect=lambda _:move()):
                self.assertFalse(self.robot.wait_for_stillness(lambda:next(count)))

    def test_refuses_different_pose_after_burst_even_when_quiet_again(self):
        self.robot.hold_page_pose()
        with patch('onboard.time.sleep'):
            self.assertTrue(self.robot.wait_for_stillness(lambda:False))
            self.board.joints[3] += .03
            self.assertFalse(self.robot.wait_for_stillness(lambda:False))

    def test_room_search_uses_level_sdk_moves_and_stops_on_stall(self):
        self.robot.hold_page_pose()
        with patch('onboard.time.sleep'):
            self.assertTrue(self.robot.prepare_scan(lambda:False))
            self.assertTrue(self.robot.scan_to('left',lambda:False))
            self.assertAlmostEqual(orientation(self.board.pose)[0],40.)
            self.assertTrue(all(orientation(p)[1]==0 for p in self.robot.moves))
            self.board.stuck = True
            self.assertFalse(self.robot.scan_to('right',lambda:False))
            self.assertTrue(self.f.fault)
            count = len(self.robot.moves)
            self.assertFalse(self.robot.scan_to('front',lambda:False))
            self.assertEqual(len(self.robot.moves),count)

    def test_tilted_entry_and_small_undertravel_resume_native_follow(self):
        from math import cos,sin,radians
        r=radians(21.9)
        self.board.pose=head_pose(-7.65,-.46) @ np.array(
            [[1,0,0,0],[0,cos(r),-sin(r),0],[0,sin(r),cos(r),0],[0,0,0,1]])
        self.robot.hold_page_pose()
        def short(head,**kwargs):
            self.robot.moves.append(head)
            self.board.pose=head_pose(orientation(head)[0]-4.55,0.)
        with patch('onboard.time.sleep'),patch.object(SDK,'goto_target',side_effect=short):
            self.assertTrue(self.robot.prepare_scan(lambda:False))
            for side in ('left','front','right','front'):
                self.assertTrue(self.robot.scan_to(side,lambda:False))
        self.assertEqual([round(orientation(p)[0]) for p in self.robot.moves],[0,40,0,-40,0])
        self.robot.release_page_pose()
        self.tick(3.)
        self.assertTrue(self.f.tracking and self.f.gestures and not self.f.fault)

    def test_a_partial_turn_cannot_be_claimed_as_a_side_or_disable_follow(self):
        self.board.pose=np.eye(4)
        self.robot.hold_page_pose()
        def partial(**kwargs):
            self.board.pose=head_pose(9.,0.)
        with patch('onboard.time.sleep'),patch.object(SDK,'goto_target',side_effect=partial):
            self.assertTrue(self.robot.prepare_scan(lambda:False))
            self.assertFalse(self.robot.scan_to('left',lambda:False))
        self.robot.release_page_pose()
        self.tick(3.)
        self.assertTrue(self.f.tracking and self.f.gestures and not self.f.fault)

    def test_search_handoff_sends_no_more_motor_commands(self):
        self.robot.hold_page_pose()
        with patch('onboard.time.sleep'):
            self.assertTrue(self.robot.prepare_scan(lambda:False))
            count=len(self.robot.moves)
            self.board.slot='remote_session'
            self.assertFalse(self.robot.scan_to('right',lambda:False))
            self.assertTrue(self.f.handoff)
            self.robot.release_page_pose()
            self.tick(3.)
            self.assertFalse(self.f.tracking or self.f.gestures)
            self.assertEqual(count,len(self.robot.moves))

    def test_disable_follow_during_search_persists(self):
        self.robot.hold_page_pose()
        with patch('onboard.time.sleep'):
            self.assertTrue(self.robot.prepare_scan(lambda:False))
            self.f.enable(False)
            self.assertTrue(self.robot.scan_to('left',lambda:False))
            self.assertTrue(self.robot.scan_to('front',lambda:False))
        self.robot.release_page_pose()
        self.tick(3.)
        self.assertFalse(self.f.wanted or self.f.tracking)
        self.assertTrue(self.f.gestures)

    def test_close_and_sleep_cannot_resume_tracking(self):
        self.robot.goto_sleep()
        self.assertTrue(self.robot.asleep and self.f.closed)
        self.tick(2.)
        self.assertFalse(self.f.tracking or self.f.gestures)

    def test_no_motion_when_starting_muted(self):
        self.board.calls.clear()
        self.f.tracking=self.f.gestures=False
        self.tick(1.,False)
        self.assertEqual(self.board.calls,[])

    def test_tracker_denial_visible_without_mac_fallback(self):
        self.f.enable(False)
        self.tick(1.)
        self.board.reject = 'media/tracking/enable'
        self.f.enable(True)
        self.tick(2.)
        self.assertTrue(self.f.fault)
        self.assertFalse(self.f.tracking or self.f.gestures)
        self.assertFalse(self.robot.sdk_targets)
