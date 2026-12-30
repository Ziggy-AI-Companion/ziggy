"""Controller tests with measured poses. No network, motors, camera or audio."""
from types import SimpleNamespace
import unittest

import numpy as np

from front_clearance import (FrontClearance, PoseStream, RELIEF,
                             angles, shallow_pose)
from test_onboard import Daemon, Robot


def measured(pitch, yaw=0., roll=0., mm=0.):
    # Unlike the legacy controller's head_pose(), preserve the full angle.
    m = np.eye(4)
    for axis, a in [(2, yaw), (1, pitch), (0, roll)]:
        i, j = (axis+1) % 3, (axis+2) % 3
        c, s = np.cos(np.radians(a)), np.sin(np.radians(a))
        r = np.eye(4)
        r[i,i], r[j,j], r[i,j], r[j,i] = c, c, -s, s
        m = m @ r
    m[2,3] = mm/1000.
    return m


class FeedbackTests(unittest.TestCase):
    def test_both_supervised_starts_and_opposite_travel(self):
        for start, end, z in [(2.38, 10.12, .006), (-6.75, 15.78, 0.)]:
            decision = FrontClearance()
            # Ease to a stop at the final sample as the supervised test did.
            for i, t in enumerate(np.linspace(0., 1., 200)):
                p = start + (end-start) * (3*t*t - 2*t*t*t)
                self.assertFalse(decision.risk(p, i*.02, z))
            self.assertTrue(decision.risk(16.1, 4., z))
        self.assertFalse(FrontClearance().risk(-38., 0., -.006))

    def test_a_fast_nod_trips_early_only_on_the_way_down(self):
        g = FrontClearance()
        self.assertFalse(g.risk(-18.22, .00))
        self.assertFalse(g.risk(7., .02))
        self.assertTrue(g.risk(10., .04))
        self.assertFalse(g.risk(9.5, .06))
        g.interrupted()
        self.assertFalse(g.risk(13., .08))
        self.assertTrue(g.risk(16., .09))

    def test_extra_margin_when_lowering_and_nodding_together(self):
        for height, expected in ((.006,False), (.004,True), (.008,False)):
            g = FrontClearance()
            self.assertFalse(g.risk(10.6, .02, .006))
            self.assertEqual(g.risk(11.6, .04, height), expected)
            self.assertFalse(g.risk(11.6, .06, -.004))

    def test_december_fast_dip_and_cached_packets(self):
        # Relative time and pitch only, from the 35.2 degree dip.
        g=FrontClearance()
        trace=[(-332,-12.683),(-311,-8.989),(-299,-4.981),(-276,-.106),(-255,4.629),
               (-243,8.983),(-211,13.034),(-189,17.093),(-166,21.142),(-143,24.706)]
        for ms,pitch in trace:
            if g.risk(pitch,ms/1000):
                break
            self.assertFalse(g.risk(pitch,ms/1000))
        self.assertEqual(ms,-276)
        self.assertFalse(FrontClearance().risk(-.1,0.))

    def test_heading_bank_and_translation_survive_relief(self):
        for yaw, roll in [(-54.67,-16.04),(63.98,15.31),(0.,0.)]:
            m = measured(19.4,yaw,roll,6.)
            m[:2,3] = [.002,-.003]
            target = shallow_pose(m)
            np.testing.assert_allclose(angles(target), [yaw,RELIEF,roll], atol=1e-6)
            np.testing.assert_equal(target[:,3], m[:,3])
        up = measured(-12.)
        np.testing.assert_equal(shallow_pose(up), up)

    def test_a_cached_pose_before_wake_is_not_a_live_sample(self):
        client = SimpleNamespace(_last_head_pose=SimpleNamespace(head_pose=measured(29.,mm=-44)))
        stream = PoseStream(client)
        self.assertIsNone(stream(0.))
        client._last_head_pose = SimpleNamespace(head_pose=measured(3.))
        self.assertEqual(stream(.05)[1], .05)
        self.assertEqual(stream(.15)[1], .05)
        self.assertIsNone(stream(.26))


class Board(Daemon):
    def __call__(self, path, body=None):
        if path=='media/tracking/face':
            raise AssertionError('Face position cannot gate tracking')
        if path=='media/tracking/enable':
            assert body['weight']==1., 'No reduced tracking mode'
        return super().__call__(path,body)


class ModeTests(unittest.TestCase):
    def setUp(self):
        self.robot = Robot(host='invalid')
        self.f = self.robot.follow
        self.board = self.f.api = Board()
        self.robot.lock_level_motion()
        self.robot.start_conversation_motion()
        self.tick(0.)
        self.board.calls.clear()

    def tick(self, now, allowed=True):
        self.f.sync(lambda:allowed, lambda:True, now)

    def dip(self):
        self.board.pose = measured(16.3, 43., -4., 4.)
        self.tick(.5)
        self.assertTrue(self.f.tracking and self.f.gestures)
        self.assertFalse(self.f.fault)
        self.assertEqual(self.board.paths(),['move/set_target','media/tracking/disable','media/tracking/enable'])
        np.testing.assert_allclose(angles(self.board.pose),[43.,RELIEF,-4.],atol=1e-8)

    def test_nothing_written_during_normal_tracking(self):
        for i, (y,p,r) in enumerate([(63.98,-18.22,15.31),(-54.67,3.,-16.),(10.,11.88,1.)]):
            self.board.pose = measured(p,y,r)
            self.tick(1.+i*.5)
        self.assertEqual(self.board.calls, [])
        self.assertTrue(self.f.tracking and self.f.gestures)

    def test_wide_side_to_side_motion_has_no_angle_or_speed_gate(self):
        for i,yaw in enumerate(np.r_[np.linspace(-64,64,90),np.linspace(64,-64,90)]):
            self.board.pose=measured(4.,yaw,15.*np.sin(i/24.))
            self.tick(1.+i*.02)
        self.assertEqual(self.board.calls,[])
        self.assertTrue(self.f.tracking and self.f.gestures)

    def test_low_or_missing_face_cannot_throttle_native_tracking(self):
        self.dip()
        for i in range(510):
            self.board.pose=measured(16.3,54.*np.sin(i/40.),-4.)
            self.f.sync(lambda:True,lambda:i%3==0,1.+i*.1)
            self.assertTrue(self.f.tracking and self.f.gestures and not self.f.fault)
        self.assertEqual(len(self.board.calls),3)
        self.assertEqual(self.f.status()['down_interventions'],1)

    def test_only_a_new_dip_can_get_a_second_correction(self):
        self.dip()
        for t,p in ((1.,4.),(1.3,18.),(1.6,4.),(2.3,4.),(2.6,17.)):
            self.board.pose=measured(p)
            self.tick(t)
        self.assertEqual(self.f.clearance.hits,2)
        self.assertEqual(self.board.paths().count('move/set_target'),2)
        self.assertTrue(self.f.tracking and self.f.gestures)

    def test_stop_requested_during_correction_wins(self):
        self.board.pose=measured(18.)
        allowed=iter([True,False])
        self.f.sync(lambda:next(allowed),lambda:True,1.)
        self.assertFalse(self.f.tracking)
        self.assertNotIn('media/tracking/enable',self.board.paths())

    def test_page_and_mute_own_the_pause(self):
        self.dip()
        self.robot.hold_page_pose()
        count = len(self.board.calls)
        self.tick(1.)
        self.assertEqual(len(self.board.calls), count)
        self.robot.release_page_pose()
        self.tick(3., False)
        self.assertFalse(self.f.tracking)
        self.tick(4.)
        self.assertEqual(self.board.calls[-2][1]['weight'],1.)
        self.assertTrue(self.f.tracking and self.f.gestures)

    def test_hold_during_a_dip_cannot_lock_in_a_steep_pose(self):
        self.board.pose = measured(19.4)
        self.robot.hold_page_pose()
        self.assertAlmostEqual(angles(self.board.pose)[1], RELIEF)
        self.assertFalse(self.f.gestures or self.f.tracking)

    def test_active_incident_prevents_speech_gestures_on_release(self):
        self.dip()
        self.f.set_incident(True)
        self.tick(1.)
        self.assertTrue(self.f.tracking)
        self.assertFalse(self.f.gestures)
        self.f.set_incident(False)
        self.tick(3.)
        self.assertTrue(self.f.gestures)

    def test_turned_off_tracker_stays_off(self):
        self.dip()
        self.f.enable(False)
        self.tick(1.)
        self.tick(2.)
        self.assertFalse(self.f.tracking)
        self.assertTrue(self.f.gestures)

    def test_lost_telemetry_pauses_once_then_recovers(self):
        client = SimpleNamespace()
        self.f.feedback = PoseStream(client)
        client._last_head_pose = SimpleNamespace(head_pose=measured(5.))
        self.tick(.1)
        self.tick(.35)
        self.assertTrue(self.f.status()['paused'])
        self.assertFalse(self.f.tracking)
        count = len(self.board.calls)
        self.tick(.6)
        self.assertEqual(len(self.board.calls), count)
        client._last_head_pose = SimpleNamespace(head_pose=measured(4.))
        self.tick(.7)
        self.assertTrue(self.f.tracking and self.f.gestures)

    def test_handoff_stops_before_any_write(self):
        self.board.slot = 'busy'
        self.board.pose = measured(18.)
        self.tick(1.)
        self.assertTrue(self.f.handoff)
        self.assertFalse(self.board.calls)

    def test_controller_rejection_is_reported_without_retry_loop(self):
        self.board.reject='move/set_target'
        self.board.pose=measured(19.)
        self.tick(1.)
        self.tick(2.)
        self.assertTrue(self.f.fault)
        self.assertFalse(self.f.tracking or self.f.gestures)
        self.assertEqual(self.board.paths().count('move/set_target'),1)

    def test_parked_and_impossible_samples_never_drive_a_head_target(self):
        for pose in (measured(26., mm=-44.), np.full((4,4), np.nan), np.zeros((4,4))):
            with self.subTest():
                self.setUp()
                self.f.feedback = lambda now: (pose, now)
                self.tick(1.)
                self.assertTrue(self.f.fault)
                self.assertNotIn('move/set_target',self.board.paths())
