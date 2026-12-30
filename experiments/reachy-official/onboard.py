"""Reachy Mini Wireless runs gaze and audio gestures on its own controller.

The Mac only changes modes. A page or a room scan takes exclusive camera
ownership. No Mac face detector, per-frame motor targets or automatic fallback
to the former tracking loop. Uses the stock 1.16 media and move endpoints.
"""
import http.client
import json
import threading
import time

import numpy as np

from follow import orientation, SEARCH_SIDE
from front_clearance import (FrontClearance, PoseStream,
                             RELEASE_BELOW, angles, shallow_pose)


class MotionError(RuntimeError):
    pass


class Handoff(MotionError):
    pass


class RobotAPI:
    """Use acknowledged commands on the direct Ethernet link, never a proxy."""
    def __init__(self, host):
        self.host = host

    def __call__(self, route, body=None):
        link = http.client.HTTPConnection(self.host, 8000, timeout=2.)
        try:
            data = None if body is None else json.dumps(body, allow_nan=False).encode()
            link.request('GET' if data is None else 'POST', '/api/'+route,
                         body=data, headers={'Content-Type': 'application/json'})
            response = link.getresponse()
            if response.status != 200:
                raise MotionError('Reachy did not acknowledge '+route)
            return json.loads(response.read(65536))
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise MotionError('Reachy connection unavailable') from exc
        finally:
            link.close()


class OnboardControl:
    """Serialize mode changes and camera holds off the speech and video threads."""
    def __init__(self, request):
        self.api = request
        self.lock = threading.RLock()
        self.wanted = False
        self.tracking = self.gestures = False
        self.held = self.closed = False
        self.face = False
        self.fault = None
        self.handoff = False
        self.pause = True
        self.scan = False
        self.pose = None
        self.cue = threading.Event()
        self.incident = threading.Event()
        self.return_at = None
        self.still_sample = None
        self.next_face = 0.
        self.clearance = FrontClearance()
        self.feedback = None
        self.waiting_pose = False
        self.rest_requested = False
        self.rest_phase = 'awake'
        self.rest_move = None
        self.rest_deadline = self.rest_poll = 0.
        self.after_wake = None
        self.on_rest_failed = None
        self.wake_pending = False

    def status(self):
        # The UI and safety observer never wait for a network operation.
        return dict(controller='reachy', enabled=self.wanted, active=self.tracking,
                    gestures=self.gestures, held=self.held, searching=self.scan, fault=bool(self.fault),
                    fault_reason=self.fault, following=self.tracking and self.face,
                    paused=self.pause or self.waiting_pose, horizontal_only=False,
                    down_guard=True,
                    down_interventions=self.clearance.hits, rest_phase=self.rest_phase)

    def enable(self, enabled, *, horizontal_only=False):
        # The onboard API has a single tracking weight, no pitch-only switch.
        if horizontal_only or self.closed or (enabled and self.fault):
            return False
        self.wanted = enabled
        return True

    def reset(self):
        self.pause = True
        self.cue.clear()

    def set_incident(self, active):
        # Called on the safety receiver. Never wait here for a motor or
        # network operation. An alert owns speech priority, not the camera.
        if active:
            self.incident.set()
            self.cue.clear()
        else:
            self.incident.clear()

    def _free(self):
        if self.api('daemon/robot-app-lock-status').get('state') != 'free':
            raise Handoff('Another app is using Reachy')

    def _send(self, route, **body):
        self._free()
        reply = self.api(route, body)
        if not isinstance(reply, dict) or reply.get('status') != 'ok':
            raise MotionError('Reachy declined '+route)
        return reply

    def _sensors(self):
        state = self.api('state/full?use_pose_matrix=true&with_head_joints=true')
        mode = state.get('control_mode')
        if mode not in ('enabled','disabled'):
            raise MotionError('Unknown motor mode')
        pose = np.asarray(state['head_pose']['m'], dtype=float).reshape(4, 4)
        joints = np.array([*state['head_joints'], *state['antennas_position']], dtype=float)
        if (joints.shape != (9,) or not np.isfinite(joints).all()
                or not np.isfinite(pose).all()
                or np.max(np.abs(pose[:3,:3].T @ pose[:3,:3]-np.eye(3))) > .02
                or np.linalg.det(pose[:3,:3]) < .98):
            raise MotionError('Invalid motor readings')
        return pose, joints, mode

    def _state(self):
        pose, joints, mode = self._sensors()
        if mode != 'enabled':
            raise MotionError('Motors unavailable')
        return pose, joints

    def request_rest(self, quiet):
        # Called from the audio/UI threads. Never wait for or interrupt a move
        # here, even if the user asks to wake during the native sleep motion.
        if self.closed or self.held or self.fault:
            return False
        self.cue.clear()
        self.wake_pending = not quiet
        self.rest_requested = quiet
        return True

    def _rest_step(self, now):
        """Advance one controller-owned transition. Only the motion thread calls this."""
        if not self.rest_requested and self.rest_phase=='awake' and not self.wake_pending:
            return False
        self.pause = True
        self.cue.clear()
        self.return_at = None
        if self.rest_move:
            if now > self.rest_deadline:
                raise MotionError('Reachy did not finish its rest transition')
            if now < self.rest_poll:
                return True
            self.rest_poll = now+.12
            self._free()
            running = self.api('move/running')
            if not isinstance(running,list) or any(m.get('uuid')!=self.rest_move for m in running):
                raise MotionError('Unexpected motion during rest')
            if running:
                return True
            pose, _, mode = self._sensors()
            sleeping = self.rest_phase=='lowering'
            # Completion of the asynchronous move alone does not prove success.
            if sleeping:
                if mode!='disabled' or pose[2,3] >= -.025:
                    return True
                self.rest_phase='resting'
                print('REACHY_REST_CONFIRMED',flush=True)
            else:
                if mode!='enabled' or abs(pose[2,3])>.015 or abs(angles(pose)[1])>10:
                    return True
                self.rest_phase='awake'
                self.clearance.interrupted()
                self.waiting_pose=False
                print('REACHY_AWAKE_CONFIRMED',flush=True)
            self.rest_move=None
            return True
        if self.rest_requested == (self.rest_phase=='resting'):
            if not self.rest_requested and self.wake_pending:
                self.wake_pending=False
                if self.after_wake:
                    self.after_wake()
            return True
        self._free()
        if self.api('move/running') != []:
            raise MotionError('Another movement is active')
        pose, _, mode = self._sensors()
        sleeping=self.rest_requested
        if sleeping:
            self._disable(force=True)
            self.clearance.interrupted()
            if mode=='disabled' and pose[2,3]<-.025:
                self.rest_phase='resting'
                return True
            if mode!='enabled':
                raise MotionError('Unexpected position with motors disabled')
        else:
            if mode!='disabled' or pose[2,3]>=-.025:
                raise MotionError('Rest position changed outside Ziggy')
            self._free()
            self.api('motors/set_mode/enabled',{})
            if self._sensors()[2]!='enabled':
                raise MotionError('Motor activation not confirmed')
        self._free()
        route='move/play/goto_sleep' if sleeping else 'move/play/wake_up'
        ticket=self.api(route,{})
        if not isinstance(ticket,dict) or not ticket.get('uuid'):
            raise MotionError('Rest transition was not accepted')
        self.rest_phase='lowering' if sleeping else 'waking'
        self.rest_move=ticket['uuid']
        self.rest_deadline=now+12.
        self.rest_poll=now+.15
        return True

    def _disable(self, *, force=False):
        # Always try both stops, even if one request failed. Never interfere
        # with a phone or managed app that has taken ownership.
        failure = None
        for field, path in (('gestures','wobbling'), ('tracking','tracking')):
            if force or getattr(self, field):
                try:
                    reply = self._send('media/'+path+'/disable')
                    if path == 'tracking' and reply.get('enabled') is not False:
                        raise MotionError('Tracker pause unconfirmed')
                    setattr(self, field, False)
                except Handoff:
                    raise
                except MotionError as exc:
                    failure = exc
        self.face = False
        if failure:
            raise failure

    def _fail(self, exc):
        self.fault = str(exc) if isinstance(exc, MotionError) else 'Invalid Reachy response'
        if self.rest_requested or self.wake_pending or self.rest_move:
            self.rest_phase='unconfirmed'
            if self.on_rest_failed:
                self.on_rest_failed()
        self.wanted = False
        self.cue.clear()
        self.return_at = None
        self.handoff = isinstance(exc, Handoff)
        if self.handoff:
            self.tracking = self.gestures = self.face = False
        else:
            try:
                self._disable(force=True)
            except (MotionError, KeyError, TypeError, ValueError, AttributeError):
                pass
        print('REACHY_MOTION_STOPPED', self.fault, flush=True)

    def prepare(self):
        # A former session may have left a tracker running. Quiesce before
        # the stock wake-up. A busy phone is never disconnected by Ziggy.
        with self.lock:
            self._disable(force=True)

    def _pin(self):
        # Disabling the tracker clears its aim, revealing the old base target.
        # Set one stationary target from the live pose BEFORE clearing that aim.
        # Also freeze both antennas and cancel any delayed acknowledgement.
        self.cue.clear()
        self.return_at = None
        self._send('media/wobbling/disable')
        self.gestures = False
        pose, joints = self._state()
        # A freeze can race a descent. Never make a deep dip the new base
        # target. Capture still has to wait for physical stillness afterwards.
        self.clearance.interrupted()
        if pose[2,3] < -.025:
            raise MotionError('Head still parked')
        pitch = angles(pose)[1]
        if pitch >= RELEASE_BELOW:
            pose = shallow_pose(pose)
        self._send('move/set_target', target_head_pose={'m': pose.ravel().tolist()},
                   target_antennas=joints[-2:].tolist())
        self.pose = pose
        if self._send('media/tracking/disable').get('enabled') is not False:
            raise MotionError('Tracker pause unconfirmed')
        self.tracking = self.face = False
        self.still_sample = None

    def hold(self):
        with self.lock:
            if self.closed:
                raise MotionError('Session closed')
            if self.rest_requested or self.rest_phase!='awake':
                raise MotionError('Reachy is resting')
            if self.held:
                return
            self.held = True
            self.scan = False
            try:
                self._free()
                self._pin()
                print('REACHY_ONBOARD_HOLD', flush=True)
            except (MotionError, KeyError, TypeError, ValueError, AttributeError) as exc:
                self._fail(exc)
                raise MotionError('Unable to confirm a stationary camera') from exc

    def release(self, closing=False):
        with self.lock:
            self.closed |= closing
            self.cue.clear()
            self.held = self.scan = False
            self.pose = self.still_sample = None
            self.clearance.interrupted()
            # Only the monitor can restart motion, after it rechecks mute,
            # monitoring, active incidents, user preference and phone ownership.

    def _antenna(self, now):
        # One small acknowledgment, then rest. No periodic idle writes.
        # Only the antenna channels are specified. The head stays with Reachy.
        if self.return_at is not None and now >= self.return_at:
            self._send('move/set_target', target_antennas=np.radians([-10.,10.]).tolist())
            self.return_at = None
        elif self.cue.is_set() and self.return_at is None:
            self.cue.clear()
            self._send('move/set_target', target_antennas=np.radians([-15.,15.]).tolist())
            self.return_at = now+.40

    def _track(self):
        # One setting only. Never blend down native tracking to manage pitch.
        if self._send('media/tracking/enable', weight=1.).get('enabled') is not True:
            raise MotionError('Onboard face tracker unavailable')
        self.tracking = True

    def _relieve(self, pose, allowed):
        """Discard a steep aim once and immediately return control to Reachy.

        At full tracking weight, a normal pose request only sets the reserve
        target. The stock stop clears the stale aim and exposes that target.
        Re-enable in this same call, without waiting for a face or a timer.
        Leave speech gestures, antennas and the body yaw channel alone.
        """
        target = shallow_pose(pose)
        self._send('move/set_target', target_head_pose={'m': target.ravel().tolist()})
        if self.tracking:
            if self._send('media/tracking/disable').get('enabled') is not False:
                raise MotionError('Tracker reset unconfirmed')
            self.tracking = self.face = False
            if self.wanted and allowed() and not self.rest_requested:
                self._track()
        print('REACHY_PITCH_CORRECTION', round(angles(pose)[1], 1), flush=True)

    def _check_tilt(self, now, allowed):
        # The real client uses its existing stream. A direct state read also
        # supports the controller-only harness which has no websocket.
        sample = self.feedback(now) if self.feedback else (self._state()[0], now)
        guard = self.clearance
        if sample is None:
            if not self.waiting_pose:
                print('REACHY_POSE_WAIT', flush=True)
                self.waiting_pose = True
                if self.tracking or self.gestures:
                    self._pin()
                guard.interrupted()
            return False
        self.waiting_pose = False
        pose, stamp = sample
        _, pitch, _ = angles(pose)
        # Never make a parked pose an active target. The daemon, and only
        # the daemon, performs wake / sleep outside the conversation monitor.
        if pose[2,3] < -.025:
            raise MotionError('Head still parked')
        if guard.needs_correction(pitch, stamp, pose[2,3]):
            self._relieve(pose, allowed)
            return False
        return True

    def sync(self, allowed, face, now):
        with self.lock:
            if self.closed or self.held or self.fault:
                return
            try:
                if self._rest_step(now):
                    return
                self.pause = not allowed()
                if self.pause:
                    if self.tracking or self.gestures:
                        self._pin()
                    self.cue.clear()
                    self.clearance.interrupted()
                    return
                if self.tracking and not self.wanted:
                    self._pin()
                if not self._check_tilt(now, allowed):
                    return
                if self.wanted and not self.tracking:
                    self._track()
                    print('REACHY_ONBOARD_TRACKING', flush=True)
                # Keep Reachy's native gaze lock through the whole check-in.
                # Suppress speech wobble, without pinning the head or clearing
                # the tracker's reference pose as a page capture would.
                quiet = self.incident.is_set()
                if quiet and self.gestures:
                    self._send('media/wobbling/disable')
                    self.gestures = False
                elif not quiet and not self.gestures:
                    self._send('media/wobbling/enable')
                    self.gestures = True
                if now >= self.next_face:
                    self._free()
                    self.face = self.tracking and face()
                    self.next_face = now+.4
                if not quiet:
                    self._antenna(now)
            except (MotionError, KeyError, TypeError, ValueError, AttributeError) as exc:
                self._fail(exc)

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.wanted = False
            self.cue.clear()
            if self.handoff:
                return
            try:
                if not self.held and (self.tracking or self.gestures):
                    self._pin()
                else:
                    self._disable(force=True)
            except (MotionError, KeyError, TypeError, ValueError, AttributeError) as exc:
                self._fail(exc)



class OnboardRobot:
    """Mixin for the production SDK client. Conversation never streams head poses."""
    onboard = True

    def __init__(self, *args, **kwargs):
        self.follow = OnboardControl(RobotAPI(kwargs['host']))
        self._lifecycle = True
        super().__init__(*args, **kwargs)

    def lock_level_motion(self):
        self.follow.prepare()

    def start_conversation_motion(self):
        self._lifecycle = False
        self.follow.enable(True)

    def monitor_motion(self, stopping, allowed):
        if hasattr(self, 'client'):
            self.follow.feedback = PoseStream(self.client)
        def face():
            try:
                return bool(self.get_tracked_face(wait=False).detected)
            except (AssertionError, AttributeError, ConnectionError, TimeoutError):
                return False
        while not stopping.is_set():
            self.follow.sync(allowed, face, time.monotonic())
            if self.follow.handoff:
                stopping.set()
                return
            # Local cached packets only. The daemon publishes them at 50 Hz.
            stopping.wait(.01 if self.follow.feedback else .08)

    def acknowledge_speech(self):
        if (not self.follow.held and not self.follow.pause and not self.follow.fault
                and not self.follow.waiting_pose
                and not self.follow.incident.is_set()):
            self.follow.cue.set()

    def quiet_motion(self):
        self.follow.cue.clear()

    def set_target(self, head=None, antennas=None, body_yaw=None):
        # A second writer, even sending identity at 100 Hz, breaks the native
        # tracker and can reframe the page. Wake/sleep use the SDK lifecycle.
        if self._lifecycle and not self.follow.held:
            return super().set_target(head=head, antennas=antennas, body_yaw=body_yaw)

    # The SDK also exposes direct setters which bypass set_target().
    def set_target_head_pose(self, pose):
        return self.set_target(head=pose)

    def set_target_antenna_joint_positions(self, antennas):
        return self.set_target(antennas=antennas)

    def set_target_body_yaw(self, body_yaw):
        return self.set_target(body_yaw=body_yaw)

    def goto_target(self, *args, **kwargs):
        if self._lifecycle and not self.follow.held:
            return super().goto_target(*args, **kwargs)

    def start_head_tracking(self, weight=1.):
        if weight > 0:
            self.follow.enable(True)

    def stop_head_tracking(self):
        self.follow.enable(False)

    def enable_wobbling(self):
        # The monitor enables speech gestures only when the session permits it.
        pass

    def disable_wobbling(self):
        self.follow.close()

    def goto_sleep(self):
        if self.follow.held:
            raise MotionError('Camera busy')
        self.follow.close()
        if self.follow.handoff:
            raise Handoff('Reachy changed owners')
        self.follow._free()
        self._lifecycle = True
        try:
            return super().goto_sleep()
        finally:
            self._lifecycle = False

    def hold_page_pose(self):
        self.follow.hold()

    def release_page_pose(self, closing=False, stopping=lambda:False):
        self.follow.release(closing or stopping())

    def wait_for_stillness(self, cancelled):
        # Fresh reads from the robot, not repeated copies of an SDK cache.
        f = self.follow
        deadline = time.monotonic()+1.8
        first = None
        quiet = 0
        try:
            while f.held and not f.closed and not cancelled() and time.monotonic() < deadline:
                time.sleep(.075)
                f._free()
                pose, joints = f._state()
                if first is None or np.max(np.abs(joints-first)) >= .006:
                    first, quiet = joints, 0
                else:
                    quiet += 1
                if quiet >= 3 and not cancelled():
                    # A second quiet patch at a new angle is not the same view.
                    if not f.scan and f.still_sample is not None:
                        if np.max(np.abs(joints-f.still_sample)) >= .012:
                            return False
                    f.still_sample = joints.copy()
                    f.pose = pose
                    return True
        except (MotionError, ValueError, TypeError, KeyError, AttributeError) as exc:
            f._fail(exc)
        return False

    def prepare_scan(self, cancelled):
        # The tracker may have stopped mid-gesture. Let the pin settle first.
        return self.wait_for_stillness(cancelled) and self.scan_to('front', cancelled)

    @staticmethod
    def _scan_pose(view):
        from reachy_mini.utils import create_head_pose
        from reachy_mini_conversation_app.tools.move_head import MoveHead
        # Use Reachy's standard poses, without running a Mac animation loop.
        return create_head_pose(*MoveHead.DELTAS[view], degrees=True)

    def scan_to(self, view, cancelled):
        """Send one named pose to Reachy. Only a settled view counts as evidence."""
        f = self.follow
        if (view not in ('front','left','right') or not f.held or f.closed or f.fault
                or f.pose is None or cancelled()):
            return False
        f.scan = True
        try:
            target = self._scan_pose(view)
            goal, down, bank = orientation(target)
            if (not np.isfinite(target).all() or abs(goal)>SEARCH_SIDE+.01
                    or abs(down)>.01 or abs(bank)>.01):
                return False
            f._free()
            current, _ = f._state()
            yaw, pitch, roll = orientation(current)
            # A tilted speaking pose is fine on entry. Level it on the Pi.
            # Never send a sideways turn from an unconfirmed starting pose.
            if view!='front' and (abs(pitch)>8 or abs(roll)>12):
                return False
            travel = max(abs(goal-yaw),abs(pitch),abs(roll))
            if cancelled() or f.closed or not f.held:
                return False
            if travel>2.:
                seconds = max(.45, abs(goal-yaw)/30., abs(pitch)/18., abs(roll)/22.)
                super().goto_target(head=target, body_yaw=0., duration=seconds)
            if not self.wait_for_stillness(cancelled):
                if not cancelled():
                    print('ROOM_SCAN_SETTLE_TIMEOUT',flush=True)
                return False
            actual, pitch, roll = orientation(f.pose)
            # Use real progress, not the first packet after a task or an
            # exact angular match. A true stall still stops all motion.
            remaining = max(abs(goal-actual),abs(pitch),abs(roll))
            if travel>=12. and travel-remaining<2.:
                raise MotionError('Search movement stalled or reversed')
            if pitch>8.:
                raise MotionError('Search did not return to level')
            centered = abs(actual)<=12.
            enough = centered if view=='front' else actual*goal>0 and abs(actual)>=SEARCH_SIDE/2
            print('ROOM_SCAN_POSE',view,round(actual,1),round(pitch,1),round(roll,1),flush=True)
            return enough and abs(pitch)<=8 and abs(roll)<=12 and abs(actual)<=SEARCH_SIDE+8
        except (RuntimeError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            # A busy daemon has not accepted this request. Do not retry it
            # or latch a motor fault. The monitor checks ownership on resume.
            if type(exc).__name__ == 'MoveBusyError':
                print('ROOM_SCAN_BUSY',flush=True)
                return False
            f._fail(exc)
            return False
