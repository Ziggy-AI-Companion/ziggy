"""Monitoring owns head support only for the lifetime of its local socket."""
import math
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'vlm'))
import reachy_device
from reachy_posture import AntennaPositionUnconfirmed, MonitoringHead, SpeakerYawDrift, NEUTRAL, REST, AWAKE_ANTENNAS, REST_ANTENNAS


class PostureSessionTests(unittest.TestCase):
    def setUp(self):
        sensor = patch.object(reachy_device,'request',return_value=None)
        sensor.start();self.addCleanup(sensor.stop)
        self.head = MagicMock()
        self.head.owns_motors = False
        self.head.follow_yaw = None
        app = FastAPI()
        self.closed = MagicMock()
        with patch.object(reachy_device, 'MonitoringHead', return_value=self.head):
            reachy_device.register(app, preferences=lambda: SimpleNamespace(gestures=True,face_speaker=True), on_monitor_close=self.closed)
        host = patch.object(reachy_device, 'HOST', '10.77.0.2')
        host.start()
        self.addCleanup(host.stop)
        self.client = TestClient(app)
        self.headers = {'Origin': 'http://127.0.0.1:8767'}

    def socket(self, owner=None):
        query = f'?monitor_id={owner}' if owner else ''
        return self.client.websocket_connect('/api/reachy/monitor-head'+query, headers=self.headers)

    def test_only_owner_can_release_then_another_session_can_start(self):
        for _ in range(2):
            with self.socket() as owner:
                self.assertEqual(owner.receive_json()['state'], 'upright')
                with self.socket() as visitor:
                    self.assertIn('Another monitoring session', visitor.receive_json()['error'])
                owner.send_text('stop')
                self.assertEqual(owner.receive_json()['state'], 'resting')
        self.assertEqual(self.head.raise_head.call_count, 2)
        self.assertEqual(self.head.rest.call_count, 2)

    def test_disconnected_tab_releases_motors(self):
        with self.socket('monitoring') as ws:
            self.assertEqual(ws.receive_json()['state'], 'upright')
            self.assertEqual(self.client.app.state.reachy_monitor_id, 'monitoring')
            with self.socket('visitor') as visitor:
                self.assertIn('error', visitor.receive_json())
            self.closed.assert_not_called()
            self.assertEqual(self.client.app.state.reachy_monitor_id, 'monitoring')
        self.head.rest.assert_called_once()
        self.closed.assert_called_once()
        self.assertIsNone(self.client.app.state.reachy_monitor_id)

    def test_one_off_room_action_never_changes_safety_ownership(self):
        with self.socket() as ws:
            self.assertEqual(ws.receive_json()['state'], 'upright')
            self.assertIsNone(self.client.app.state.reachy_monitor_id)
            ws.send_text('stop')
            self.assertEqual(ws.receive_json()['state'], 'resting')
        self.closed.assert_not_called()

    def test_tab_closed_while_waking_rests_after_the_motors_finish(self):
        started = threading.Event()
        release = threading.Event()
        calls = []
        def raising():
            started.set()
            self.assertTrue(release.wait(2))
            calls.append('awake')
        self.head.raise_head.side_effect = raising
        self.head.rest.side_effect = lambda: calls.append('rest')
        with self.socket('monitoring'):
            self.assertTrue(started.wait(1))
            threading.Timer(.12, release.set).start()
        self.assertEqual(calls, ['awake', 'rest'])
        self.assertIsNone(self.client.app.state.reachy_monitor_id)

    def test_optional_gesture_can_fail_while_camera_stays_upright(self):
        self.head.antenna_cue.side_effect = AntennaPositionUnconfirmed('gesture incomplete')
        with self.socket('monitoring') as ws:
            self.assertEqual(ws.receive_json()['state'], 'upright')
            ws.send_text('cue')
            self.assertEqual(ws.receive_json()['event'], 'declined')
            self.head.check.assert_called_once()
            self.closed.assert_not_called()
            self.head.check.side_effect = RuntimeError('monitoring posture lost')
            ws.send_text('cue')
            self.assertIn('posture lost', ws.receive_json()['error'])
        self.closed.assert_called_once()

    def test_speaker_yaw_drift_recenters_and_preserves_monitor_ownership(self):
        self.head.follow.side_effect = SpeakerYawDrift('Tracking position shifted')
        with self.socket('monitor') as ws:
            self.assertEqual(ws.receive_json()['state'], 'upright')
            ws.send_text('follow/10/room')
            self.assertEqual(ws.receive_json()['event'], 'follow_centering')
            self.assertEqual(ws.receive_json()['event'], 'follow_centered')
            self.assertEqual(ws.receive_json()['view'], 'front')
            self.head.center_after_follow.assert_called_once()
            self.assertEqual(self.client.app.state.reachy_monitor_id, 'monitor')
            self.head.rest.assert_not_called()
            ws.send_text('stop')
            self.assertEqual(ws.receive_json()['state'], 'resting')

    def test_nod_drift_recovers_without_closing_monitor_or_repeating_gesture(self):
        # Model the failure seen during a conversation, including actual
        # MonitoringHead.expression and the websocket teardown policy.
        state = dict(control_mode='enabled',head_pose=NEUTRAL.copy(),target_head_pose=NEUTRAL.copy())
        actual = MonitoringHead(MagicMock(side_effect=AssertionError('no hardware')))
        actual.target=NEUTRAL.copy()
        actual.owns_motors=True
        actual.state=lambda: state
        actual.available=lambda: True
        moves=[]
        def move(pose,antennas,duration):
            actual.target=pose.copy()
            state['target_head_pose']=pose.copy()
            state['head_pose']=pose.copy()
            moves.append(duration)
            if duration==.35:
                state['head_pose']['pitch']=math.radians(5.2)
            return dict(state,antennas_position=antennas)
        actual.move=move
        self.head.expression.side_effect=actual.expression
        self.head.center_after_follow.side_effect=actual.center_after_follow
        with self.socket('video') as ws:
            self.assertEqual(ws.receive_json()['state'],'upright')
            ws.send_text('reply_cue')
            self.assertEqual(ws.receive_json()['event'],'follow_centering')
            self.assertEqual(ws.receive_json()['event'],'follow_centered')
            self.assertTrue(ws.receive_json()['gestures_paused'])
            self.assertEqual(moves,[.30,.35,.55])
            self.assertEqual(state['head_pose'],NEUTRAL)
            ws.send_text('happy_cue')
            self.assertEqual(ws.receive_json()['event'],'declined')
            self.head.expression.assert_called_once()
            self.assertEqual(self.client.app.state.reachy_monitor_id,'video')
            self.closed.assert_not_called()
            self.head.rest.assert_not_called()
            ws.send_text('stop')
            self.assertEqual(ws.receive_json()['state'],'resting')
        self.closed.assert_called_once()

    def test_failed_recovery_still_releases_monitor(self):
        self.head.expression.side_effect=SpeakerYawDrift('shift')
        self.head.center_after_follow.side_effect=RuntimeError('lost support')
        with self.socket('video') as ws:
            ws.receive_json()
            ws.send_text('listen_cue')
            self.assertEqual(ws.receive_json()['event'], 'follow_centering')
            self.assertIn('lost support',ws.receive_json()['error'])
            self.head.rest.assert_called_once()
        self.closed.assert_called_once()

    def test_failed_raise_rests_before_reporting_failure(self):
        self.head.raise_head.side_effect = RuntimeError('posture not confirmed')
        with self.socket() as ws:
            self.assertIn('not confirmed', ws.receive_json()['error'])
        self.head.rest.assert_called_once()

    def test_ethernet_loss_during_stop_disarms_before_retrying_rest(self):
        recovered = threading.Event()
        self.head.raise_head.side_effect = lambda:setattr(self.head,'owns_motors',True)
        def rest():
            if self.head.rest.call_count == 1:
                raise OSError('Ethernet unavailable')
            self.head.owns_motors = False
            recovered.set()
        self.head.rest.side_effect = rest
        with self.client:
            with self.socket('monitor') as ws:
                self.assertEqual(ws.receive_json()['state'], 'upright')
                ws.send_text('stop')
                self.assertIn('could not confirm rest', ws.receive_json()['error'])
            self.closed.assert_called_once()
            self.assertIsNone(self.client.app.state.reachy_monitor_id)
            self.assertTrue(recovered.wait(8))
        self.assertEqual(self.head.rest.call_count, 2)


class CenterTests(unittest.TestCase):
    def test_follow_pitch_is_bounded_and_gestures_return_to_the_same_direction(self):
        head=MonitoringHead(MagicMock())
        head.owns_motors=True
        state={'control_mode':'enabled','head_pose':NEUTRAL.copy()}
        targets=[]
        def moved(pose,antennas,duration):
            targets.append((pose.copy(),list(antennas)))
            head.target=pose.copy()
            state['head_pose']=pose.copy()
            return {**state,'antennas_position':list(antennas)}
        with (patch.object(head,'state',return_value=state),patch.object(head,'available',return_value=True),
              patch.object(head,'move',side_effect=moved)):
            head.follow(12,18,-20)
            self.assertAlmostEqual(math.degrees(head.follow_pitch),-5)
            head.follow(12,18,-20)
            self.assertAlmostEqual(math.degrees(head.follow_pitch),-8)
            for listening in (True,False):
                original=head.target.copy()
                head.expression(listening)
                self.assertEqual(original,head.target)
                self.assertNotEqual(targets[-2][0]['roll'],original['roll'])
                self.assertNotEqual(targets[-2][1],list(AWAKE_ANTENNAS))
                self.assertEqual(targets[-1][1],list(AWAKE_ANTENNAS))
            for _ in range(5):head.follow(-12,27,8)
            self.assertAlmostEqual(math.degrees(head.follow_pitch),12)
            head.check()

    def test_speaker_step_is_bounded_and_watchdog_permits_only_its_verified_yaw(self):
        head=MonitoringHead(MagicMock())
        head.owns_motors=True
        latest=dict(control_mode='enabled',head_pose=NEUTRAL.copy())
        def moved(pose,antennas,duration):
            latest['head_pose']=pose.copy()
            return latest
        with (patch.object(head,'state',return_value=latest),patch.object(head,'available',return_value=True),
              patch.object(head,'move',side_effect=moved)):
            self.assertEqual(head.follow(40,18),12)
            self.assertEqual(head.follow(40,18),18)
            self.assertEqual(head.follow(-12,18),6)
            head.check()
            latest['head_pose']=dict(NEUTRAL,yaw=math.radians(-20))
            with self.assertRaises(SpeakerYawDrift):head.check()
            latest['control_mode']='disabled'
            with self.assertRaises(RuntimeError):head.check()
    def test_follow_returns_directly_to_front_with_verified_fallback(self):
        head = MonitoringHead(MagicMock())
        head.owns_motors = True
        head.follow_yaw = math.radians(10)
        state = dict(control_mode='enabled', head_pose=dict(NEUTRAL, yaw=math.radians(1)))
        with (patch.object(head, 'state', return_value=state), patch.object(head, 'available', return_value=True),
              patch.object(head, 'move', return_value=state) as move, patch.object(head, 'center') as calibrate):
            self.assertEqual(head.center_after_follow(), state['head_pose'])
            self.assertIsNone(head.follow_yaw)
            calibrate.assert_not_called()
            state['head_pose']['yaw'] = math.radians(8)
            head.center_after_follow()
            calibrate.assert_called_once()
            self.assertEqual(move.call_count, 3)

    def test_short_speaker_step_corrects_a_measured_undershoot(self):
        head = MonitoringHead(MagicMock())
        head.owns_motors = True
        def state(degrees):
            return dict(control_mode='enabled', head_pose=dict(NEUTRAL, yaw=math.radians(degrees)))
        with (patch.object(head, 'state', return_value=state(0)), patch.object(head, 'available', return_value=True),
              patch.object(head, 'move', side_effect=[state(6), state(11)]) as move):
            self.assertEqual(head.follow(12, 18), 11)
            self.assertAlmostEqual(move.call_args.args[0]['yaw'], math.radians(18))
            self.assertEqual(move.call_count, 2)

    def test_missed_antenna_gesture_attempts_neutral_return(self):
        head = MonitoringHead(MagicMock())
        head.owns_motors = True
        head.target = NEUTRAL.copy()
        with patch.object(head, 'move', return_value={'antennas_position':AWAKE_ANTENNAS}) as move:
            with self.assertRaises(AntennaPositionUnconfirmed):
                head.antenna_cue()
        self.assertEqual(move.call_count, 2)
        self.assertEqual(move.call_args.args[:2], (NEUTRAL, AWAKE_ANTENNAS))

    def test_uses_feedback_from_both_axes_and_repeats_final_approach(self):
        head = MonitoringHead(MagicMock())
        head.owns_motors = True
        level = dict(control_mode='enabled', head_pose=NEUTRAL)
        off_center = dict(control_mode='enabled', head_pose=dict(NEUTRAL, yaw=-.052, pitch=.035))
        with (patch.object(head, 'available', return_value=True),
              patch.object(head, 'state', return_value=level),
              patch.object(head, 'move', side_effect=[level, off_center, level, level]) as move):
            self.assertEqual(head.center(), NEUTRAL)
        attempts = move.call_args_list
        self.assertEqual(attempts[0].args[0], attempts[2].args[0])
        self.assertEqual(attempts[3].args[0]['yaw'], .052)
        self.assertEqual(attempts[3].args[0]['pitch'], -.035)

    def test_support_loss_is_not_recoverable_drift(self):
        head = MonitoringHead(MagicMock())
        for axis,value in [('pitch',math.radians(17)),('roll',math.radians(7)),('z',-.02),('yaw',float('nan'))]:
            with self.assertRaises(RuntimeError):
                head.require_support({'control_mode':'enabled','head_pose':dict(NEUTRAL,**{axis:value})})
        with self.assertRaises(RuntimeError):
            head.require_support({'control_mode':'disabled','head_pose':NEUTRAL})

    def test_startup_can_verify_normal_room_view_after_fine_attempts(self):
        head = MonitoringHead(MagicMock())
        head.owns_motors=True
        state = dict(control_mode='enabled',head_pose=dict(NEUTRAL,yaw=math.radians(1),pitch=math.radians(-1)))
        with (patch.object(head,'state',return_value=state),patch.object(head,'available',return_value=True),
              patch.object(head,'move',return_value=state) as move):
            self.assertEqual(head.center(),state['head_pose'])
            self.assertEqual(move.call_count,8)

    def test_unresponsive_joint_stops_after_bounded_attempts(self):
        head = MonitoringHead(MagicMock())
        head.owns_motors = True
        stuck = dict(control_mode='enabled', head_pose=dict(NEUTRAL, yaw=-.35))
        with (patch.object(head, 'available', return_value=True),
              patch.object(head, 'state', return_value=stuck),
              patch.object(head, 'move', return_value=stuck) as move):
            with self.assertRaisesRegex(RuntimeError, 'could not verify'):
                head.center()
        self.assertEqual(move.call_count, 8)
        for settle in move.call_args_list[1::2]:
            self.assertLessEqual(abs(settle.args[0]['yaw']), math.radians(8))


class RestTests(unittest.TestCase):
    def test_missing_or_nonfinite_joint_feedback_never_releases_torque(self):
        for z,antennas in [(float('nan'), REST_ANTENNAS), (REST['z'], []), (REST['z'], [float('nan'),REST_ANTENNAS[1]])]:
            with self.subTest(z=z,antennas=antennas):
                request = MagicMock(return_value=None)
                head = MonitoringHead(request)
                head.owns_motors = True
                result = {'control_mode':'enabled','head_pose':dict(REST,z=z),'antennas_position':antennas}
                with patch.object(head,'state',return_value=result), patch.object(head,'move',return_value=result):
                    with self.assertRaisesRegex(RuntimeError,'Rest position'):
                        head.rest()
                self.assertTrue(head.owns_motors)
                self.assertFalse(any('/set_mode/' in c.args[0] for c in request.call_args_list))

    def test_no_torque_release_until_measured_rest(self):
        request = MagicMock(side_effect=lambda path: None if path.endswith("current-app-status") else [])
        head = MonitoringHead(request)
        head.owns_motors = True
        bad_pose = dict(control_mode='enabled', head_pose=NEUTRAL, antennas_position=REST_ANTENNAS)
        with patch.object(head, 'state', return_value=bad_pose), patch.object(head, 'available', return_value=True), patch.object(head, 'move', return_value=bad_pose):
            with self.assertRaisesRegex(RuntimeError, 'Rest position'):
                head.rest()
        self.assertTrue(all('/set_mode/' not in call.args[0] for call in request.call_args_list))

    def test_other_robot_app_keeps_ownership(self):
        for lock, available in [('held', True), ('free', False)]:
            request = MagicMock(side_effect=[{'state':'running','backend_status':{'ready':True}}, {'state':lock}])
            head = MonitoringHead(request)
            with patch.object(head, 'available', return_value=available), patch.object(head, 'state') as read_state:
                with self.assertRaisesRegex(RuntimeError, 'Another controller'):
                    head.raise_head()
            read_state.assert_not_called()
            self.assertFalse(head.owns_motors)
            self.assertTrue(all(len(c.args) == 1 for c in request.call_args_list))

    def test_wake_after_service_stops_starts_it_once_before_moving(self):
        states = iter(['stopping', 'stopped', 'stopped', 'running'])
        writes = []
        def robot(path, body=None):
            if body is not None:
                writes.append(path)
            elif path == '/api/daemon/status':
                value = next(states)
                return {'state':value, 'backend_status':{'ready':value=='running'}}
            elif path.endswith('lock-status'):
                return {'state':'free'}
            elif path.endswith('/running'):
                return []
            else:
                self.fail(path)
        head = MonitoringHead(robot)
        with (patch('reachy_posture.time.sleep'), patch.object(head, 'available', return_value=True),
              patch.object(head, 'state', side_effect=[{'control_mode':'disabled','head_pose':REST}, {'head_pose':NEUTRAL}]),
              patch.object(head, 'center') as center):
            head.raise_head()
        self.assertEqual(writes, ['/api/daemon/start?wake_up=false', '/api/motors/set_mode/enabled', '/api/move/play/wake_up'])
        center.assert_called_once_with(raising=True)

    def test_cheerful_gesture_yields_to_safety_and_restores_prior_target(self):
        for interrupt, count in [(False,3), (True,2)]:
            head = MonitoringHead(MagicMock())
            head.owns_motors = True
            head.target = dict(NEUTRAL, yaw=math.radians(7))
            def measured(pose, antennas, duration):
                return {'control_mode':'enabled','head_pose':pose,'antennas_position':antennas}
            with (patch.object(head,'check'), patch.object(head,'available',return_value=True),
                  patch.object(head,'move',side_effect=measured) as move):
                head.expression(False, cheerful=True, interrupted=lambda: interrupt)
                self.assertEqual(move.call_count, count)
                self.assertEqual(move.call_args.args[:2], (head.target, AWAKE_ANTENNAS))
