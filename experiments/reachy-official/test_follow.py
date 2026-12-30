"""Offline speaker tracking tests. No camera, microphone, robot or external calls."""
import asyncio
import json
import math
import os
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from client import ReadingPose
from dashboard import Dashboard, attach
from follow import HeadFeedback, SpeakerFollow, bearing, choose_face, head_pose, watch


class Recorder:
    def __init__(self):
        self.measured = np.eye(4)
        self.sent = []

    def set_target(self, head, antennas, body_yaw):
        self.sent.append((head, antennas, body_yaw))
        if head is not None:
            self.measured = head.copy()

    def stop_head_tracking(self):
        pass

    def disable_wobbling(self):
        pass

    def get_current_joint_positions(self):
        return ([0.]*7, [.1, -.1])

    def get_current_head_pose(self):
        return self.measured


class Robot(ReadingPose, Recorder):
    pass


def angles(pose):
    return np.degrees([math.atan2(pose[1,0], pose[0,0]), math.asin(-pose[2,0])])


class FollowTest(unittest.TestCase):
    def setUp(self):
        self.now = 100.
        self.robot = Robot()
        self.follow = self.robot.follow = SpeakerFollow(lambda: self.now)
        self.follow.enable(True)
        self.follow.speech()

    def run_ticks(self, ticks, face=None):
        output = []
        for i in range(ticks):
            self.now += .01
            if face is not None and i % 50 == 0:
                self.follow.observe(self.now, face)
            # Simulate an untrusted gesture during speech, with a large translation.
            bad = np.eye(4)
            bad[2,3] = -.055
            self.robot.set_target(bad, [.15, -.15], .7)
            output.append(angles(self.robot.measured))
        return np.array(output)

    def test_missing_sdk_gesture_helpers_keep_following_and_limits(self):
        self.robot.media = MagicMock()
        self.robot.media.get_output_audio_samplerate.return_value = -1
        with patch('native_motion.ReachyGaze',side_effect=ImportError):
            self.robot.use_reachy_motion()
        self.assertIsNone(self.robot.media.speech_motion)
        self.assertFalse(self.follow.status()['sdk_gaze'])
        out = self.run_ticks(280,face=(.03,.97))
        self.assertGreater(out[-1,0],25)
        self.assertLessEqual(out[:,0].max(),34.001)
        self.assertLessEqual(out[:,1].max(),4.001)
        self.assertFalse(self.follow.status()['fault'])

    def test_floor_target_hits_cap_once_ears_still_work_and_side_follow_continues(self):
        out = self.run_ticks(1200, (.5, .99))
        self.assertAlmostEqual(out[-1,1], 4)
        self.assertTrue((np.diff(out[:,1]) >= -1e-9).all())
        self.assertTrue((np.diff(out[:,1]) <= .06001).all())
        self.assertEqual(sum(h is not None for h,_,_ in self.robot.sent[100:]), 0)
        self.assertEqual([ears for _,ears,_ in self.robot.sent if ears is not None], [[.15, -.15]])
        self.follow.speech()
        out = self.run_ticks(250, (.01, .98))
        self.assertTrue((abs(np.diff(out[:,0])) <= .18001).all())
        np.testing.assert_allclose(out[-1], [34., 4.])
        out = self.run_ticks(500, (.99, .02))
        np.testing.assert_allclose(out[-1], [-34., -18.])
        for h,_,base in self.robot.sent:
            self.assertIn(base, (None,0.))
            if h is not None:
                self.assertEqual(h[2,1], 0.)
                self.assertEqual(tuple(h[:3,3]), (0., 0., 0.))
                yaw,pitch = angles(h)
                self.assertLessEqual(abs(yaw), 34.0001)
                self.assertTrue(-18.0001 <= pitch <= 4.0001)

    def test_missing_face_stops_new_steps_and_stale_camera_returns_to_level(self):
        out = self.run_ticks(10, (.02, .95))
        self.now += .01
        self.follow.observe(self.now, None)
        self.follow.observe(self.now-.01, (0., 1.))
        np.testing.assert_allclose(self.run_ticks(65)[-1], out[-1])
        np.testing.assert_array_equal(self.run_ticks(200)[-1], [0., 0.])
        self.follow.observe(self.now-1., (0., 1.))
        self.follow.observe(self.now+1., (0., 1.))
        np.testing.assert_array_equal(self.run_ticks(10)[-1], [0., 0.])

    def test_no_jitter_near_center_and_no_follow_without_speech_or_when_disabled(self):
        self.assertFalse(self.run_ticks(100, (.51,.52)).any())
        self.now += 22.
        self.assertFalse(self.run_ticks(100, (.1,.95)).any())
        self.follow.speech()
        self.assertTrue(self.run_ticks(100, (.1,.95)).any())
        self.follow.enable(False)
        self.follow.speech()
        np.testing.assert_array_equal(self.run_ticks(200, (.1,.95))[-1], [0.,0.])

    def test_lateral_only_rejects_tilt_and_keeps_measured_position_stop(self):
        self.follow.enable(False)
        self.assertTrue(self.follow.enable(True, horizontal_only=True))
        self.follow.speech()
        self.assertFalse(self.follow.enable(True, horizontal_only=False))
        self.assertEqual(self.follow.status()['down_travel'], 0.)
        for face, expected in [((0.,0.), 34.), ((1.,1.), -34.)]:
            result = self.run_ticks(500, face)
            self.assertAlmostEqual(result[-1,0], expected)
            self.assertFalse(result[:,1].any())
        self.robot.measured[2,0] = -math.sin(math.radians(6))
        self.run_ticks(1)
        self.assertTrue(self.follow.status()['fault'])
        self.assertFalse(self.follow.enable(True, horizontal_only=True))
        self.assertFalse(self.follow.enable(True, horizontal_only=False))

    def test_reader_discards_pre_capture_and_pending_targets(self):
        self.run_ticks(200, (0.,1.))
        held=self.robot.measured.copy()
        self.robot.hold_page_pose()
        n = len(self.robot.sent)
        self.robot.start_head_tracking()
        self.robot.enable_wobbling()
        self.follow.speech()
        self.run_ticks(60, (.1,.95))
        np.testing.assert_array_equal(self.robot.measured,held)
        self.assertEqual(n, len(self.robot.sent))
        self.robot.release_page_pose()
        self.follow.speech()
        self.follow.observe(self.now-.1, (0.,1.))
        np.testing.assert_allclose(self.run_ticks(250)[-1], [0.,0.],atol=1e-6)
        self.assertTrue(self.run_ticks(50, (.1,.95)).any())

    def test_feedback_failure_stops_tracking_and_latches(self):
        for failure in ('invalid', 'overshoot', 'dropped', 'unavailable', 'stuck'):
            with self.subTest(failure=failure):
                self.robot.follow = self.follow = SpeakerFollow(lambda: self.now)
                self.follow.enable(True)
                self.follow.speech()
                pose = np.eye(4)
                if failure == 'invalid':
                    pose[0,0] = np.nan
                elif failure == 'overshoot':
                    pose[2,0] = -math.sin(math.radians(6))
                    pose[2,2] = math.cos(math.radians(6))
                elif failure == 'dropped':
                    pose[2,3] = -.012
                with patch.object(self.robot, 'get_current_head_pose', return_value=pose,
                                  side_effect=TimeoutError if failure=='unavailable' else None):
                    out = self.run_ticks(200, (.5,1.))
                self.assertTrue(self.follow.status()['fault'])
                if failure == 'stuck':
                    self.assertLess(out[:,1].max(), 1.6)
                self.assertFalse(self.follow.enable(True))
                # A failure inhibits subsequent writes, including a blind snap home.
                sent=len(self.robot.sent)
                self.run_ticks(50,(.01,.99))
                self.assertEqual(len(self.robot.sent),sent)

    def test_multi_person_requires_direction_and_clear_match(self):
        pair = [(.2,.5), (.8,.5)]
        self.assertIsNone(choose_face(pair, lambda: None))
        self.assertIsNone(choose_face(pair, lambda: 0))
        self.assertIsNone(choose_face([(.49,.4),(.52,.6)], lambda: 0))
        self.assertIsNone(choose_face([(math.nan,.3)], lambda: 0))
        self.assertEqual(choose_face(pair, lambda: 25), pair[0])
        self.assertEqual(choose_face(pair, lambda: -25), pair[1])
        self.assertEqual(choose_face([pair[0]], lambda: self.fail('No audio request')), pair[0])
        with patch('follow.http.client.HTTPConnection') as connection, patch('follow.time.sleep'):
            reply = connection.return_value.getresponse.return_value
            reply.status = 200
            reply.read.side_effect = [b'{"angle":1.1,"speech_detected":true}',
                                      b'{"angle":1.12,"speech_detected":true}',
                                      b'{"angle":1.1,"speech_detected":false}']
            self.assertAlmostEqual(bearing('mock'), 26.4, delta=.1)
            self.assertIsNone(bearing('mock'))

    def test_repeatable_upright_offset_reduces_downward_travel_without_a_false_stop(self):
        follow = SpeakerFollow(lambda: self.now)
        neutral = head_pose(-1.52, 2.03)
        neutral[:3,3] = [-.0031, .0006, -.0024]
        with patch('follow.time.sleep'):
            self.assertTrue(follow.reference_level(lambda: neutral))
        self.assertAlmostEqual(follow.status()['down_travel'], 1.47)
        self.assertTrue(follow.enable(True))
        follow.speech()
        yaw = pitch = 0.
        for i in range(400):
            self.now += .01
            if i % 50 == 0:
                follow.observe(self.now, (.05,.98))
            measured = head_pose(yaw-1.52, pitch+2.03)
            yaw,pitch = angles(follow.pose(lambda: measured))
            self.assertLessEqual(pitch+2.03, 3.501)
        self.assertAlmostEqual(yaw, 34)
        self.assertAlmostEqual(pitch, 1.47)
        self.assertFalse(follow.status()['fault'])
        # Even if the relative error is small, enforce absolute tilt.
        excess = head_pose(yaw-1.52,4.)
        excess[2,0] = -math.sin(math.radians(4.1))
        np.testing.assert_array_equal(follow.pose(lambda: excess), np.eye(4))
        self.assertTrue(follow.status()['fault'])
        self.assertFalse(follow.reference_level(lambda: neutral))
        self.assertFalse(follow.enable(True))

    def test_slow_upward_feedback_preserves_side_follow_and_protected_floor_limit(self):
        follow=SpeakerFollow(lambda:self.now)
        with patch('follow.time.sleep'):
            self.assertTrue(follow.reference_level(lambda:head_pose(0,2.08)))
        follow.enable(True)
        follow.speech()
        yaw=pitch=actual=0.
        for i in range(800):
            self.now+=.01
            if i%25==0:
                follow.observe(self.now,(.1 if i<275 else .9,.16 if i<250 else .99))
            actual+=max(-.012,min(.012,pitch-actual))
            measured=head_pose(yaw,2.08+actual)
            yaw,pitch=angles(follow.pose(lambda:measured))
            self.assertLessEqual(abs(pitch-actual),.851)
            self.assertLessEqual(pitch+2.08,3.501)
            if i==240:
                self.assertLess(pitch,-2.)
                self.assertGreater(yaw,15.)
        self.assertLess(yaw,-15.)
        self.assertAlmostEqual(pitch,1.42)
        self.assertFalse(follow.status()['fault'])

    def test_recorded_return_after_greeting_keeps_following_without_recalibration(self):
        # 24 Dec. Saved target at the stop, reference inferred from 1.37°
        # travel and actual pitch from Reachy's state. No motor connection.
        f = SpeakerFollow(lambda:self.now)
        with patch('follow.time.sleep'):
            self.assertTrue(f.reference_level(lambda:head_pose(-1.16,2.13,-.7)))
        f.enable(True)
        f._pitch=-.9883
        f._roll=-1.794
        yaw=0.
        pitch=f._pitch
        roll=f._roll
        series=[]
        for tick in range(110):
            self.now+=.01
            # Encoder stays steady near absolute zero. The old logic
            # misclassified this as missing travel after 450 ms.
            actual=head_pose(yaw-1.16,.24 if tick%2 else .22,roll-.7)
            from follow import orientation
            yaw,pitch,roll=orientation(f.pose(lambda:actual))
            series.append(pitch)
        self.assertFalse(f.status()['fault'])
        self.assertAlmostEqual(pitch,0.)
        self.assertTrue(all(-1.0<=p<=0. for p in series))
        self.assertLessEqual(np.max(abs(np.diff(series))),.06001)
        self.assertAlmostEqual(f.status()['down_travel'],1.37)
        f.speech()
        for tick in range(160):
            self.now+=.01
            if tick%25==0:f.observe(self.now,(.07,.46))
            # Keep reporting the actual upright reading while turning. Do not
            # assume the hardware conveniently returns to its calibration bias.
            yaw,pitch,roll=orientation(f.pose(lambda:head_pose(yaw-1.16,.24,roll-.7)))
        self.assertGreater(yaw,24.)
        self.assertFalse(f.status()['fault'])
        f.pose(lambda:head_pose(yaw-1.16,4.0,roll-.7))
        self.assertFalse(f.status()['fault'])
        unsafe=head_pose(yaw-1.16,4.,roll-.7)
        unsafe[2,0]=-math.sin(math.radians(4.1))
        f.pose(lambda:unsafe)
        self.assertTrue(f.status()['fault'])

    def test_stalled_return_away_from_neutral_still_inhibits_motion(self):
        f = SpeakerFollow(lambda:self.now)
        with patch('follow.time.sleep'):
            self.assertTrue(f.reference_level(lambda:head_pose(0,2.13)))
        f.enable(True)
        f._pitch=-5.
        for _ in range(120):
            self.now+=.01
            f.pose(lambda:head_pose(0,-2.87))
        self.assertTrue(f.status()['fault'])
        self.assertEqual(f.status()['fault_reason'],'No progress on tilt')

    def test_centered_greeting_with_changed_encoder_zero_then_follow_and_scan(self):
        # The last greeting sample was +1.54 yaw, +1.44 pitch, +1.15 roll.
        # Vary the unrecorded yaw at wake on both sides of the old stop.
        from follow import orientation
        for sign in (-1.,1.):
            robot=Robot()
            f=robot.follow=SpeakerFollow(lambda:self.now)
            with patch('follow.time.sleep'):
                self.assertTrue(f.reference_level(lambda:head_pose(-sign*.8,2.047)))
            f.enable(True)
            def feedback():
                return head_pose(f._yaw+sign*1.54, f._pitch+1.44, f._roll+sign*1.15)
            for _ in range(130):
                self.now+=.01
                f.pose(feedback,accent=(0.,sign*.3,0.))
            self.assertFalse(f.status()['fault'],f.status()['fault_reason'])
            self.assertAlmostEqual(f._yaw,0.)
            self.assertAlmostEqual(f._level_yaw,-sign*.8)
            f.speech()
            for x in (.04,.96):
                for i in range(460):
                    self.now+=.01
                    if i%25==0:
                        f.observe(self.now,(x,.46))
                    f.pose(feedback)
                self.assertFalse(f.status()['fault'],f.status()['fault_reason'])
                self.assertGreater((.5-x)*f._yaw,13)
            robot.measured=feedback()
            robot.hold_page_pose()
            def advance(dt):
                self.now+=dt
                y,p,r=orientation(robot._page_pose[0])
                robot.measured=head_pose(y+sign*1.54,p+1.44,r+sign*1.15)
            with patch('client.time.sleep',side_effect=advance),patch('client.time.monotonic',side_effect=lambda:self.now):
                self.assertTrue(robot.prepare_scan(lambda:False))
                for view in ('left','right','front'):
                    self.assertTrue(robot.scan_to(view,lambda:False),view)
                robot.release_page_pose()
            self.assertFalse(f.status()['fault'])
            self.assertAlmostEqual(f._down_travel,1.453)

    def test_a_real_stall_after_centering_latches_even_with_the_new_zero(self):
        for axis,goal in [('yaw',head_pose(-30,0)),('roll',head_pose(0,0,6))]:
            f=SpeakerFollow(lambda:self.now)
            with patch('follow.time.sleep'):
                self.assertTrue(f.reference_level(lambda:head_pose(-.8,0)))
            f.enable(True)
            for _ in range(150):
                self.now+=.01
                f.pose(lambda:head_pose(1.54,0,1.15),native=goal)
                if f.status()['fault']:
                    break
            self.assertEqual(f.status()['fault_reason'],'No progress on '+axis)
            self.assertFalse(f.enable(True))
            self.assertLessEqual(abs(f._yaw),3.001)
            self.assertLessEqual(abs(f._roll),1.501)
            self.assertIn('yaw_command',f.status()['tilt_trace'][-1])

    def test_partial_rest_offset_after_greeting_allows_tracking_and_a_level_sweep(self):
        # Reconstruct the stopped head from the wake allowance, last command
        # and the measured range after the greeting. No live motor access.
        from follow import orientation
        f=self.robot.follow=SpeakerFollow(lambda:self.now)
        self.robot.measured=head_pose(0,2.14)
        with patch('follow.time.sleep'):
            self.assertTrue(self.robot.start_conversation_motion())
        f._pitch=-.225
        for i in range(125):
            self.now+=.01
            self.robot.measured=head_pose(0,1.11+(.06 if i%2 else -.06))
            self.robot.set_target(np.eye(4),[-.17,.17],0.)
        self.assertFalse(f.status()['fault'])
        self.assertAlmostEqual(f._pitch,0.)
        self.assertAlmostEqual(f.status()['down_travel'],1.36)
        self.assertAlmostEqual(f._level_pitch,2.14)
        self.assertTrue(all(orientation(h)[1]<=0 for h,_,_ in self.robot.sent if h is not None))
        f.speech()
        for i in range(220):
            self.now+=.01
            if i%20==0:
                f.observe(self.now,(.03,.46))
            self.robot.measured=head_pose(f._yaw,1.11)
            self.robot.set_target(np.eye(4),[-.17,.17],0.)
        self.assertGreater(f._yaw,28.)
        self.assertFalse(f.status()['fault'])
        self.robot.hold_page_pose()
        def advance(dt):
            self.now+=dt
            yaw,pitch,roll=orientation(self.robot._page_pose[0])
            self.robot.measured=head_pose(yaw,pitch+1.11,roll)
        with patch('client.time.sleep',side_effect=advance),patch('client.time.monotonic',side_effect=lambda:self.now):
            self.assertTrue(self.robot.prepare_scan(lambda:False))
            for view in ('left','right','front'):
                self.assertTrue(self.robot.scan_to(view,lambda:False))
            self.robot.release_page_pose()
        self.assertFalse(f.status()['fault'])
        self.assertAlmostEqual(f.status()['down_travel'],1.36)
        self.assertTrue(f.listening())

    def test_turns_with_greeting_and_three_changing_encoder_offsets(self):
        import random
        rng=random.Random(23)
        for index,baseline in enumerate([rng.uniform(0,2.56) for _ in range(100)]):
            rest=rng.uniform(0,baseline)
            duration=rng.randint(12,85)
            f=SpeakerFollow(lambda:self.now)
            with patch('follow.time.sleep'):
                self.assertTrue(f.reference_level(lambda:head_pose(-.8,baseline,-.22)))
            f.enable(True)
            source=SimpleNamespace()
            packet=HeadFeedback(source,lambda:self.now)
            yaw=pitch=roll=left=0.
            for i in range(820):
                self.now+=.01
                if i==260:
                    f.speech()
                if i>=260 and i%20==0:
                    f.observe(self.now,(.05 if i<490 else .95,.46 if i<660 else .98))
                if i%2==0:
                    yaw+=.33*(f._yaw-yaw)
                    pitch+=.30*(f._pitch-pitch)
                    roll+=.38*(f._roll-roll)
                    fraction=min(1.,i/duration)
                    measured=head_pose(yaw-.8+2.34*fraction+rng.uniform(-.05,.05),
                                       pitch+baseline+(rest-baseline)*fraction+rng.uniform(-.07,.07),
                                       roll-.22+1.37*fraction+rng.uniform(-.05,.05))
                    source._last_head_pose=SimpleNamespace(head_pose=measured)
                accent=(max(0.,1.35*math.sin(i*.07)),2*math.sin(i*.09),1.5*math.sin(i*.06))
                f.pose(packet,accent=accent if 0<i<160 else (0.,0.,0.))
                self.assertLessEqual(f._pitch+baseline,3.501)
                left=max(left,f._yaw)
            self.assertFalse(f.status()['fault'],(index,f.status()['fault_reason']))
            self.assertGreater(left,24.)
            self.assertLess(f._yaw,-15.)

    def test_noisy_stalled_head_is_not_progress_during_gestures(self):
        for axis in ('yaw','roll'):
            f=SpeakerFollow(lambda:self.now)
            with patch('follow.time.sleep'):
                self.assertTrue(f.reference_level(lambda:head_pose(0,0)))
            f.enable(True)
            for i in range(110):
                self.now+=.01
                noise=.055*math.sin(i*.7)
                goal=head_pose(10 if axis=='yaw' else 0,0,5 if axis=='roll' else 0)
                f.pose(lambda:head_pose(noise,0,-noise),native=goal)
            self.assertEqual(f.status()['fault_reason'],'No progress on '+axis)
            self.assertFalse(f.enable(True))

    def test_settling_at_level_does_not_excuse_a_frozen_downward_move(self):
        f=SpeakerFollow(lambda:self.now)
        with patch('follow.time.sleep'):
            self.assertTrue(f.reference_level(lambda:head_pose(0,2.14)))
        f.enable(True)
        f._pitch=-.225
        for _ in range(100):
            self.now+=.01
            f.pose(lambda:head_pose(0,1.11))
        self.assertFalse(f.status()['fault'])
        f.speech()
        for i in range(110):
            self.now+=.01
            if i%10==0:
                f.observe(self.now,(.1,.97))
            f.pose(lambda:head_pose(f._yaw,1.11))
        self.assertTrue(f.status()['fault'])
        self.assertEqual(f.status()['fault_reason'],'No progress on tilt')
        self.assertFalse(f.enable(True))
        self.assertLessEqual(f._pitch,.701)

    def test_cached_packet_cannot_prove_a_safe_rest_or_start_a_sweep(self):
        source=SimpleNamespace(_last_head_pose=SimpleNamespace(head_pose=head_pose(0,2.14)))
        feedback=HeadFeedback(source,lambda:self.now)
        self.robot._motion_feedback=feedback
        def refresh(dt):
            self.now+=dt
            source._last_head_pose=SimpleNamespace(head_pose=head_pose(0,2.14))
        self.follow.enable(False)
        with patch('follow.time.sleep',side_effect=refresh):
            self.assertTrue(self.robot.start_conversation_motion())
        source._last_head_pose=SimpleNamespace(head_pose=head_pose(0,1.11))
        self.follow._pitch=-.225
        for _ in range(40):
            self.now+=.01
            self.robot.set_target(np.eye(4),None,None)
        status=self.follow.status()
        self.assertEqual(status['fault_reason'],'Stale head position')
        self.assertGreater(status['tilt_trace'][-1]['age_ms'],100)
        self.assertAlmostEqual(status['tilt_pacing_origin'],2.14)
        self.robot.hold_page_pose()
        writes=len(self.robot.sent)
        refresh(.05)
        self.assertFalse(self.robot.prepare_scan(lambda:False))
        self.assertFalse(self.robot.scan_to('left',lambda:False))
        self.assertEqual(len(self.robot.sent),writes)
        self.assertFalse(self.follow.enable(True))

    def test_fresh_level_feedback_followed_by_downward_travel_keeps_wake_budget(self):
        f=SpeakerFollow(lambda:self.now)
        packet=SimpleNamespace()
        def update(dt,pitch):
            self.now+=dt
            packet._last_head_pose=SimpleNamespace(head_pose=head_pose(f._yaw,pitch))
        feedback=HeadFeedback(packet,lambda:self.now)
        with patch('follow.time.sleep',side_effect=lambda dt:update(dt,2.14)):
            self.assertTrue(f.reference_level(feedback))
        f.enable(True)
        f._pitch=-.225
        for i in range(100):
            if i%2==0:
                update(.01,1.11)
            else:
                self.now+=.01
            f.pose(feedback)
        self.assertAlmostEqual(f.status()['tilt_pacing_origin'],1.11)
        f.speech()
        for i in range(150):
            update(.01,1.11+f._pitch)
            if i%25==0:
                f.observe(self.now,(.08,.94))
            f.pose(feedback)
            self.assertLessEqual(f._pitch+2.14,3.501)
        self.assertFalse(f.status()['fault'])
        self.assertAlmostEqual(f._pitch,1.36)
        self.assertGreater(f._yaw,22)
        unsafe=head_pose(f._yaw,0)
        unsafe[:3,:3]=head_pose(f._yaw,2.1)[:3,:3] @ head_pose(0,2.1)[:3,:3]
        packet._last_head_pose=SimpleNamespace(head_pose=unsafe)
        f.pose(feedback)
        self.assertEqual(f.status()['fault_reason'],'Unexpected tilt')

    def test_a_single_cached_reading_cannot_enable_tracking(self):
        f=SpeakerFollow(lambda:self.now)
        source=SimpleNamespace(_last_head_pose=SimpleNamespace(head_pose=head_pose(0,0)))
        with patch('follow.time.sleep'):
            self.assertFalse(f.reference_level(HeadFeedback(source,lambda:self.now)))
        self.assertTrue(f.status()['fault'])
        self.assertFalse(f.enable(True))

    def test_unsettled_measurements_hold_then_stop_without_resuming(self):
        f=SpeakerFollow(lambda:self.now)
        with patch('follow.time.sleep'):
            self.assertTrue(f.reference_level(lambda:head_pose(0,2.14)))
        f.enable(True)
        f._pitch=-.225
        f.speech()
        for i in range(115):
            self.now+=.01
            if not i%20:
                f.observe(self.now,(0.,.99))
            f.pose(lambda:head_pose(0,1.33 if i%2 else .96))
            self.assertEqual((f._yaw,f._pitch),(0.,-.225))
        self.assertEqual(f.status()['fault_reason'],'Unstable upright position')
        self.assertFalse(f.enable(True))

    def test_gesture_and_follow_with_a_shifting_upright_reading(self):
        # A greeting is still in progress while the wake offset settles.
        # Both fixed and changing sensor offsets, with delay and measurement noise.
        for baseline in (0.,1.2,2.14,2.5):
            for rest in (0.,.24,1.11,1.6,2.14):
                if rest>baseline:
                    continue
                with self.subTest(wake=baseline,rest=rest):
                    f=SpeakerFollow(lambda:self.now)
                    with patch('follow.time.sleep'):
                        self.assertTrue(f.reference_level(lambda:head_pose(0,baseline)))
                    f.enable(True)
                    source=SimpleNamespace()
                    feedback=HeadFeedback(source,lambda:self.now)
                    yaw=pitch=roll=0.
                    reached_left=False
                    for i in range(820):
                        self.now+=.01
                        if i==260:
                            f.speech()
                        if i>=260 and i%20==0:
                            f.observe(self.now,(.05 if i<490 else .95, .46 if i<660 else .98))
                        if i%2==0:
                            yaw+=.33*(f._yaw-yaw)
                            pitch+=.30*(f._pitch-pitch)
                            roll+=.38*(f._roll-roll)
                            offset=baseline+(rest-baseline)*min(1,i/80)
                            pose=head_pose(yaw,pitch+offset+.05*math.sin(i),roll)
                            source._last_head_pose=SimpleNamespace(head_pose=pose)
                        accent=(max(0,1.35*math.sin(i*.07)),2*math.sin(i*.09),1.5*math.sin(i*.06))
                        f.pose(feedback,accent=accent if 0<i<160 else (0.,0.,0.))
                        self.assertLessEqual(f._pitch+baseline,3.501)
                        reached_left|=f._yaw>24
                    self.assertFalse(f.status()['fault'],f.status())
                    self.assertTrue(reached_left)
                    self.assertLess(f._yaw,-15.)
                    self.assertGreater(f._pitch,0)

    def test_no_antenna_writes_when_only_head_tracking_changes(self):
        with patch('follow.time.sleep'):
            r=Robot()
            r.follow=SpeakerFollow(lambda:self.now)
            self.assertTrue(r.start_conversation_motion())
        r.follow.speech()
        for i in range(300):
            self.now+=.01
            if i%20==0:r.follow.observe(self.now,(.12,.46))
            r.set_target(np.eye(4),[-.1745+(i%2)*.0005,.1745],0.)
        ears=[a for _,a,_ in r.sent if a is not None]
        self.assertEqual(ears,[[-.1745,.1745]])
        self.assertGreater(angles(r.measured)[0],30.)
        r.hold_page_pose()
        self.assertEqual(r.sent[-1][1],ears[-1])
        n=len(r.sent)
        r.acknowledge_speech()
        r.set_target(np.eye(4),[-.37,.37],0.)
        self.assertEqual(n,len(r.sent))

    def test_no_reference_from_moving_tilted_or_stalled_robot(self):
        with patch('follow.time.sleep'):
            for samples in ([np.eye(4), head_pose(0,1)]*5, [head_pose(0,3)]*10):
                follow = SpeakerFollow()
                self.assertFalse(follow.reference_level(iter(samples).__next__))
                self.assertTrue(follow.status()['fault'])
                self.assertFalse(follow.enable(True))
            follow = SpeakerFollow(lambda: self.now)
            self.assertTrue(follow.reference_level(lambda: head_pose(0,2.03)))
        follow.enable(True)
        follow.speech()
        for i in range(125):
            self.now += .01
            if i%50 == 0:
                follow.observe(self.now, (.5,1.))
            follow.pose(lambda: head_pose(0,2.03))
        self.assertTrue(follow.status()['fault'])

    def test_pending_detection_during_camera_pause_discarded(self):
        ui = Dashboard()
        ui.follow = SpeakerFollow()
        ui.follow.enable(True)
        ui.follow.speech()
        ui.frame = (time.monotonic(), b'mock')
        stop = threading.Event()
        def detect(jpeg):
            ui.paused = True
            stop.set()
            return [(0.,1.)]
        self.addCleanup(stop.set)
        timeout = threading.Timer(1., stop.set)
        self.addCleanup(timeout.cancel)
        timeout.start()
        with patch('follow.visible_faces', side_effect=detect):
            watch(ui, stop, lambda: not ui.paused, lambda: None)
        self.assertFalse(ui.follow.listening())
        self.assertFalse(ui.follow.status()['following'])

    def test_native_follow_outlasts_speech_and_respects_hold_and_off(self):
        with patch('follow.time.sleep'):
            f=self.robot.follow=SpeakerFollow(lambda:self.now)
            self.assertTrue(self.robot.start_conversation_motion())
        stream=MagicMock()
        f.use_stream(stream)
        self.now+=90.
        self.assertTrue(f.listening())
        self.assertFalse(f.needs_preview())
        f.observe(self.now,(.15,.5))
        self.assertIsNotNone(f.tracked_face())
        self.robot.hold_page_pose()
        f.reset()  # external pause must not release a document hold
        for _ in range(40):
            self.now+=.1
            f.speech()
            self.robot.start_head_tracking(weight=1.)
            f.observe(self.now,(.97,.95))
            self.assertFalse(f.listening())
        self.robot.release_page_pose()
        f.observe(self.now-.01,(.97,.95))
        self.assertIsNone(f.tracked_face())
        self.now+=.1
        f.observe(self.now,(.97,.95))
        self.assertIsNotNone(f.tracked_face())
        self.robot.start_head_tracking(weight=0.)
        f.enable(False)
        self.robot.start_head_tracking(weight=1.)
        self.assertFalse(f.listening())
        self.assertFalse(f.status()['enabled'])

    def test_camera_tap_detaches_on_pause_and_drops_in_flight_sample(self):
        from follow import watch_stream
        stream=MagicMock()
        allowed=True
        f=self.follow
        f.use_stream(stream)
        self.now+=.1
        f.observe(self.now,(.10,.35))
        self.assertIsNotNone(f.tracked_face())
        def read():
            nonlocal allowed
            allowed=False
            self.now+=.1
            return self.now,[],320,180
        stream.read.side_effect=read
        stop=MagicMock()
        stop.wait.side_effect=[False,False,True]
        stop.is_set.return_value=False
        with patch.object(f,'observe') as observe:
            watch_stream(f,stream,stop,lambda:allowed,lambda:None)
            observe.assert_not_called()
        stream.start.assert_called_once()
        stream.stop.assert_called_once()
        self.assertIsNone(f.tracked_face())

    def test_native_tracking_failure_uses_preview_without_overriding_off(self):
        stream=MagicMock()
        stream.read.side_effect=OSError('missing feed')
        self.follow.use_stream(stream)
        stop=MagicMock()
        stop.wait.side_effect=[False,True]
        watch(SimpleNamespace(follow=self.follow),stop,lambda:True,lambda:None)
        stream.stop.assert_called_once()
        self.assertFalse(self.follow.status()['native_camera'])
        self.assertFalse(self.follow.listening())
        self.follow.speech()
        self.assertTrue(self.follow.needs_preview())
        self.follow.enable(False)
        self.assertFalse(self.follow.needs_preview())

    def test_speech_drives_follow_and_incident_preempts_it_with_no_new_camera(self):
        from services import monitor
        stop = threading.Event()
        self.addCleanup(stop.set)
        send_incident = threading.Event()
        received = threading.Event()
        def feed():
            if send_incident.wait(3):
                yield json.dumps(dict(kind='incident', id='demo', state='checking'))
                received.set()
                stop.wait(3)
        ui = Dashboard()
        ui.follow = SpeakerFollow()
        ui.follow.enable(True)
        robot, stream = MagicMock(), MagicMock()
        stream._asyncio_loop = None
        stream._mic_muted = False
        stream.handler.playback_pending_frames = 0
        stream.handler.playback_until = 0.
        robot.media.get_frame_jpeg.return_value = b'camera'
        with patch.dict(os.environ), patch('follow.visible_faces', return_value=[(.2,.97)]):
            os.environ.pop('ZIGGY_READER_FD', None)
            monitor(robot, stream, MagicMock(), feed(), stop, ui, MagicMock())
            activity = stream.handler.set_activity_observer.call_args.args[0]
            try:
                stream._mic_muted = True
                activity('user_speech_started')
                self.assertFalse(ui.follow.listening())
                stream._mic_muted = False
                stream.handler.playback_pending_frames = 1
                activity('user_speech_started')
                self.assertFalse(ui.follow.listening())
                stream.handler.playback_pending_frames = 0
                activity('user_speech_started')
                end = time.monotonic() + 2
                while not ui.follow.status()['following'] and time.monotonic() < end:
                    time.sleep(.01)
                self.assertTrue(ui.follow.status()['following'])
                send_incident.set()
                self.assertTrue(received.wait(1))
                self.assertFalse(ui.follow.status()['following'])
                activity('user_speech_stopped')
                self.assertFalse(ui.follow.listening())
                stream._dispatch_activity.assert_called_with('user_speech_stopped')
                robot.media.get_frame.assert_not_called()
            finally:
                stop.set()
                send_incident.set()

    def test_dashboard_requires_local_origin_and_can_always_disable(self):
        from fastapi import FastAPI, HTTPException
        from starlette.requests import Request
        app, ui = FastAPI(), Dashboard()
        ui.follow = SpeakerFollow()
        attach(app, ui)
        post = next(route.endpoint for route in app.routes if route.path=='/native/control')
        def send(body, origin=b'http://127.0.0.1:8770'):
            async def receive():
                return {'type':'http.request', 'body':body}
            return asyncio.run(post(Request(dict(type='http', headers=[
                (b'host',b'127.0.0.1:8770'),(b'origin',origin),
                (b'content-type',b'application/json')]), receive)))
        on = b'{"action":"follow","enabled":true}'
        with self.assertRaises(HTTPException):
            send(on, b'https://example.org')
        with self.assertRaises(HTTPException):
            send(b'{"action":"follow","enabled":"true"}')
        self.assertFalse(ui.follow.status()['enabled'])
        self.assertEqual(send(on).status_code, 200)
        self.assertTrue(ui.follow.status()['enabled'])
        self.assertFalse(ui.follow.status()['horizontal_only'])
        with self.assertRaises(HTTPException):
            send(b'{"action":"follow","enabled":true,"horizontal_only":"false"}')
        ui.reading = True
        self.assertEqual(send(b'{"action":"follow","enabled":false}').status_code, 200)
        self.assertFalse(ui.follow.status()['enabled'])
        with self.assertRaises(HTTPException):
            send(on)


class ConversationMotionTest(unittest.TestCase):
    """Run the outgoing SDK command path against a responding head without a robot."""
    def setUp(self):
        self.now=10.
        self.robot=Robot()
        self.robot.follow=SpeakerFollow(lambda:self.now)
        with patch('follow.time.sleep'):
            self.assertTrue(self.robot.start_conversation_motion())
        self.follow=self.robot.follow

    def ticks(self,n,*,face=None,native=None):
        from follow import orientation
        rotations=[]
        for i in range(n):
            self.now+=.01
            if face is not None and i%25==0:
                self.follow.observe(self.now,face)
            self.robot.set_target(native if native is not None else np.eye(4),[-.17,.17],0.)
            rotations.append(orientation(self.robot.measured))
        return np.array(rotations)

    def test_auto_follow_then_speak_then_quiet_without_claiming_idle_motion(self):
        self.assertTrue(self.follow.status()['enabled'])
        self.assertFalse(self.follow.status()['horizontal_only'])
        self.assertFalse(self.ticks(50,face=(.15,.1)).any())
        self.follow.speech()
        out=self.ticks(300,face=(.04,.12))
        self.assertGreater(out[-1,0],30)
        self.assertLess(out[-1,1],-10)
        self.assertLess(self.ticks(420,face=(.96,.5))[-1,0],-30)
        self.follow.reset()
        self.ticks(330)
        with patch('client.time.monotonic',side_effect=lambda:self.now):
            self.robot.acknowledge_speech()
            out=self.ticks(240)
        self.assertLess(out[:,1].min(),-1.)
        self.assertGreater(abs(out[:,2]).max(),2.)
        ears=[a for _,a,_ in self.robot.sent if a is not None]
        self.assertTrue(any(a!=[-.17,.17] for a in ears))
        np.testing.assert_allclose(out[-1],[0,0,0],atol=1e-5)
        self.assertFalse(self.ticks(50).any())
        np.testing.assert_allclose(ears[-1],[-.17,.17],atol=math.radians(.12))
        self.assertFalse(self.follow.status()['fault'])

    def test_sdk_looks_and_tilt_share_the_downward_guard(self):
        self.robot.goto_target(head_pose(30,-7,5),duration=3)
        out=self.ticks(220)
        self.assertGreater(out[-1,0],29)
        self.assertGreater(out[-1,2],4.)
        self.assertLess(out[-1,1],-6)
        down=head_pose(-32,0,0)
        # Equivalent to an untrusted, very steep SDK gesture including translation.
        pitch=math.radians(35)
        down[:3,:3]=down[:3,:3] @ np.array([[math.cos(pitch),0,math.sin(pitch)],
                                            [0,1,0],[-math.sin(pitch),0,math.cos(pitch)]])
        down[2,3]=-.045
        out=self.ticks(700,native=down)
        self.assertTrue((out[:,1]<=self.follow.status()['down_travel']+1e-6).all())
        self.assertTrue((abs(out[out[:,1]>.01,2])<.26).all())
        self.assertAlmostEqual(out[-1,0],-32)
        self.assertTrue(all(h is None or not h[:3,3].any() for h,_,_ in self.robot.sent))
        self.assertFalse(self.follow.status()['fault'])

    def test_stop_follow_is_respected_after_a_page_and_fresh_speech(self):
        self.follow.enable(False)
        self.robot.hold_page_pose()
        self.robot.release_page_pose()
        self.follow.speech()
        self.assertFalse(self.ticks(100,face=(.2,.13)).any())
        self.assertFalse(self.follow.status()['enabled'])

    def test_page_does_not_reframe_and_resumes_on_new_samples(self):
        self.follow.speech()
        self.ticks(180,face=(.03,.16))
        before=self.robot.measured.copy()
        self.robot.hold_page_pose()
        n=len(self.robot.sent)
        np.testing.assert_array_equal(before,self.robot.measured)
        self.robot.acknowledge_speech()
        self.ticks(100,face=(.99,.99),native=head_pose(-30,4))
        self.robot.goto_target(head_pose(-35,4))
        self.assertEqual(len(self.robot.sent),n)
        self.robot.release_page_pose()
        after=self.ticks(450,face=(.94,.45))
        self.assertLess(after[-1,0],-28)
        self.assertLessEqual(np.max(abs(np.diff(after[:,0]))),.181)
        self.assertFalse(self.follow.status()['fault'])

    def test_center_for_search_is_paced_from_a_real_follow_pose(self):
        self.follow.speech()
        self.ticks(160,face=(.05,.2))
        self.robot.hold_page_pose()
        before=len(self.robot.sent)-1
        def advance(dt):
            self.now+=dt
        with patch('client.time.sleep',side_effect=advance),patch('client.time.monotonic',side_effect=lambda:self.now):
            self.assertTrue(self.robot.prepare_scan(lambda:False))
            for view in ('left','right','front'):
                self.assertTrue(self.robot.scan_to(view,lambda:False))
            self.robot.release_page_pose()
        out=np.array([angles(h) for h,_,_ in self.robot.sent[before:]])
        self.assertLessEqual(abs(np.diff(out[:,0])).max(),.541)
        self.assertAlmostEqual(out[:,0].max(),40.)
        self.assertAlmostEqual(out[:,0].min(),-40.)
        self.assertFalse(self.follow.status()['fault'])
        self.assertTrue(self.follow.listening())
