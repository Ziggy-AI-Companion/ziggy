"""Local speaker following. The only output is a bounded, absolute head pose."""
import http.client
from collections import deque
import json
import math
import subprocess
import threading
import time

import numpy as np


# Limits in degrees from the SDK upright reference. Positive pitch looks
# down. Only that axis spends the measured clearance above the body.
DOWN, UP, SIDE, ROLL = 4., 18., 34., 8.
SEARCH_SIDE = 40.  # Reachy's standard left and right look directions
YAW_RATE, PITCH_RATE = 18., 6.
MAX_FRAME_AGE = .75
TARGET_LIFETIME = 1.35


class HeadFeedback:
    """Observe distinct 50 Hz SDK packets, including unchanged positions.

    The wired SDK returns a new array from the same cached message on each
    read. A repeated array or a new local call is no proof of a new measurement.
    """
    def __init__(self, client, clock=time.monotonic):
        self.client = client
        self.clock = clock
        self.packet = None
        self.stamp = None

    def __call__(self):
        packet = getattr(self.client, '_last_head_pose', None)
        now = self.clock()
        if packet is None:
            raise ValueError('Missing position')
        if packet is not self.packet:
            self.packet, self.stamp = packet, now
        elif now-self.stamp > .20:
            raise ValueError('Stale head position')
        return np.asarray(packet.head_pose, dtype=float)


def clamp(value, low, high):
    return min(high, max(low, value))


def head_pose(yaw, pitch, roll=0.):
    y = math.radians(clamp(yaw, -SEARCH_SIDE, SEARCH_SIDE))
    p = math.radians(clamp(pitch, -UP, DOWN))
    r = math.radians(clamp(roll, -ROLL, ROLL))
    cy, sy, cp, sp = math.cos(y), math.sin(y), math.cos(p), math.sin(p)
    cr,sr = math.cos(r),math.sin(r)
    return np.array([[cy*cp, cy*sp*sr-sy*cr, cy*sp*cr+sy*sr, 0.],
                     [sy*cp, sy*sp*sr+cy*cr, sy*sp*cr-cy*sr, 0.],
                     [-sp, cp*sr, cp*cr, 0.], [0., 0., 0., 1.]])


def orientation(pose):
    """Read ZYX angles in the robot frame, independent of head translation."""
    r=pose[:3,:3]
    return (math.degrees(math.atan2(r[1,0],r[0,0])),
            math.degrees(math.atan2(-r[2,0],math.hypot(r[2,1],r[2,2]))),
            math.degrees(math.atan2(r[2,1],r[2,2])))


def correction(error, gain, step):
    # Leave the face near the middle without chasing tiny motions.
    outside = max(0., abs(error) - .08)
    return math.copysign(min(step, gain * outside), error) if outside > .01 else 0.


class SpeakerFollow:
    """The camera worker sets goals. Only the existing motor loop advances them."""
    def __init__(self, clock=time.monotonic):
        self._lock = threading.Lock()
        self._clock = clock
        self._enabled = False
        self._fault = False
        self._fault_reason = None
        self._gaze = None
        self.stream = None
        self._reply_anchor = None
        self._camera_held = False
        self._face = None
        self._horizontal_only = False
        self._last_tick = self._after = clock()
        self._yaw = self._pitch = self._roll = 0.
        self._level_pitch = self._level_yaw = self._level_roll = 0.
        self._down_travel = DOWN
        self._referenced = False
        self._goal = (0., 0.)
        self._gesturing = False
        self._lag_since = None
        self._rest_target = None
        self._hold_started = None
        self._rest_samples = deque(maxlen=64)
        self._pace_origin = 0.
        self._center = {}
        self._settling = {}
        self._tilt_trace = deque(maxlen=15)
        self._progress = {}
        self._direct = None
        self._expires = self._listen_until = 0.

    def status(self):
        with self._lock:
            return dict(enabled=self._enabled, fault=self._fault, down=DOWN,
                        fault_reason=self._fault_reason, sdk_gaze=self._gaze is not None,
                        native_camera=self.stream is not None,
                        horizontal_only=self._horizontal_only,
                        down_travel=0. if self._horizontal_only else round(self._down_travel, 2),
                        following=self._enabled and (self._clock() < self._expires or self._reply_anchor is not None),
                        speaking_hold=self._reply_anchor is not None,
                        tilt_reference=round(self._level_pitch,3) if self._referenced else None,
                        tilt_pacing_origin=round(self._pace_origin,3) if self._referenced else None,
                        yaw_reference=round(self._level_yaw,3) if self._referenced else None,
                        roll_reference=round(self._level_roll,3) if self._referenced else None,
                        centered_axes={k:round(v,3) for k,v in self._center.items()},
                        tilt_trace=list(self._tilt_trace) if self._fault else [])

    def use_gaze(self, gaze):
        with self._lock:
            self._gaze = gaze

    def use_stream(self, stream):
        with self._lock:
            self.stream=stream
            self._clear()

    def _reset_gaze(self):
        self._face=None
        if self._gaze is not None and self._gaze.latest is not None:
            self._gaze.reset()

    def enable(self, enabled, *, horizontal_only=False):
        with self._lock:
            if enabled and self._fault:
                return False  # No automatic retries after unexpected motion.
            if enabled:
                if self._enabled and horizontal_only != self._horizontal_only:
                    return False  # Stop following before changing modes.
                self._horizontal_only = horizontal_only
            self._enabled = enabled
            self._clear()
            return True

    def _clear(self):
        self._reset_gaze()
        self._reply_anchor=None
        self._settling.clear()
        self._after = self._clock()
        self._direct = None
        self._gesturing = False
        self._expires = self._listen_until = 0.
        self._goal = (0., 0.)

    def reset(self, *, pinned=False, release_camera=False):
        with self._lock:
            self._clear()
            if release_camera:
                self._camera_held=False
            if pinned:  # A separate command takes the head to neutral.
                self._rest_samples.clear()
                self._rest_target=None
                self._hold_started=None
                self._yaw = self._pitch = self._roll = 0.
                self._lag_since = None
                self._progress.clear()

    def hold(self):
        """Keep the last checked target. Do not swing to center when a page arrives."""
        with self._lock:
            self._clear()
            self._camera_held=True
            self._lag_since = None
            self._rest_samples.clear()
            self._rest_target=None
            self._hold_started=None
            self._progress.clear()
            return head_pose(self._yaw,self._pitch,self._roll)

    def direct(self, head, duration):
        """Route an SDK look request through the same feedback-paced control loop."""
        with self._lock:
            if not self._referenced or self._fault:
                return False
            self._direct=(np.asarray(head,dtype=float).copy(),self._clock()+clamp(duration, .5, 5.))
            return True

    def speech(self):
        with self._lock:
            if self._enabled:
                now = self._clock()
                if now >= self._listen_until and self.stream is None:
                    self._after = now
                    self._reset_gaze()
                self._listen_until = now + 20.

    def listening(self):
        with self._lock:
            return self._enabled and self._reply_anchor is None and self._tracking_window(self._clock())

    def needs_preview(self):
        return self.stream is None and self.listening()

    def _tracking_window(self, now):
        # Only the older preview fallback requires recent speech.
        return not self._camera_held and (self.stream is not None or now<self._listen_until)

    def _expiry(self,stamp):
        expiry=stamp+TARGET_LIFETIME
        return expiry if self.stream is not None else min(expiry,self._listen_until)

    def resume_after_capture(self):
        with self._lock:
            return self._enabled and (self._reply_anchor is not None or self._clock()<self._listen_until)

    def tracked_face(self):
        """Snapshot for the Conversation App's speaking handoff, with no network wait."""
        with self._lock:
            if self._enabled and self._clock()<self._expires:
                return self._face

    def tracking_weight(self, weight):
        """Honor Reachy's pause/resume without toggling the user's Follow switch."""
        with self._lock:
            if not self._enabled or not self._referenced or self._fault or self._camera_held:
                return
            now=self._clock()
            if weight==0 and self._reply_anchor is None:
                # Hold the last protected command, not raw encoder offsets.
                self._reply_anchor=(self._yaw,self._pitch)
            elif weight>0 and self._reply_anchor is not None:
                self._goal=self._reply_anchor
                self._reply_anchor=None
                self._reset_gaze()
                self._after=now
                self._expires=self._expiry(now)

    def observe(self, stamp, center, *, detections=None):
        with self._lock:
            now = self._clock()
            if (not self._enabled or self._reply_anchor is not None or
                    not self._tracking_window(now) or stamp <= self._after
                    or not 0 <= now - stamp <= MAX_FRAME_AGE):
                return
            self._after = stamp
            if self._gaze is not None and detections is not None:
                try:
                    if now>=self._expires:
                        self._reset_gaze()
                    center=self._gaze.track(detections,stamp)
                except (ValueError,RuntimeError,TypeError,ArithmeticError,AttributeError):
                    # Fail back through watch() so the preview worker also
                    # takes over if the SDK's detection interface changes.
                    raise RuntimeError('SDK face tracker unavailable') from None
            if center is None:
                # Don't keep stepping down after a face disappears or becomes ambiguous.
                self._face=None
                self._goal = (self._yaw, self._pitch)
                return
            x, y = center
            if not (0 <= x <= 1 and 0 <= y <= 1):
                return
            self._face=(x,y,stamp)
            # A nod is a temporary offset. Never accumulate the nod into
            # the next face target when the speaker stays centered.
            base_y,base_p = self._goal if self._gesturing and self._expires>now else (self._yaw,self._pitch)
            if self._gaze is not None:
                try:
                    yaw,pitch=self._gaze.target(center,head_pose(base_y,base_p))
                except (ValueError,RuntimeError,TypeError,ArithmeticError,AttributeError):
                    # Missing camera calibration must not take out the voice or
                    # safety worker. Return to the existing normalized target.
                    self._gaze=None
                    print('SDK_GAZE_FALLBACK',flush=True)
            if self._gaze is None:
                yaw=base_y+correction(.5-x,55.,10.)
                pitch=base_p+correction(y-.46,32.,4. if y<.46 else 2.)
            side=SEARCH_SIDE if self._gaze is not None else SIDE
            self._goal=(clamp(yaw,-side,side),0. if self._horizontal_only else
                        clamp(pitch,-UP,self._down_travel))
            self._expires = self._expiry(stamp)

    @staticmethod
    def _angles(pose, side=SEARCH_SIDE):
        if pose.shape != (4, 4) or not np.isfinite(pose).all():
            raise ValueError('Missing position')
        r = pose[:3, :3]
        if (np.max(abs(r.T @ r - np.eye(3))) > .02 or not .98 < np.linalg.det(r) < 1.02
                or np.max(np.abs(pose[:3, 3])) > .008):
            raise ValueError('Position outside tracking envelope')
        yaw,pitch,roll = orientation(pose)
        if not (-UP-2 <= pitch <= DOWN and abs(yaw) <= side+3 and abs(roll)<=ROLL+3):
            raise ValueError('Unexpected tilt')
        return yaw, pitch

    def scan_yaw(self, pose):
        """Use the same verified center for following and for level sweeps."""
        with self._lock:
            if not self._referenced or self._fault:
                raise ValueError('No trustworthy upright reference')
            yaw,pitch=self._angles(np.asarray(pose,dtype=float),SEARCH_SIDE)
            # A small rise while swivelling is harmless. The absolute downward
            # stop above still applies even when the upright reading is offset.
            if (not -4 <= pitch-self._level_pitch <= 1.75 or
                    abs(yaw-self._level_yaw)>SEARCH_SIDE+3 or
                    abs(orientation(np.asarray(pose))[2]-self._level_roll)>4):
                raise ValueError('Unexpected motion during level search')
            return yaw-self._center['yaw']

    def stop_motion(self, reason='Room scan stopped'):
        with self._lock:
            self._fault=True
            self._fault_reason=reason
            self._enabled=False
            self._clear()

    def reference_level(self, feedback):
        """Read the stationary, upright head once before exposing the controls.

        Offsets affect only the comparison with measured travel. Never add them
        to commands or learn from a tracking pose, a stall or a previous fault.
        """
        with self._lock:
            if self._fault or self._enabled or self._referenced or self._pitch or self._yaw:
                return False
        try:
            readings = []
            stamps = set()
            for _ in range(10):
                time.sleep(.04)
                pose = np.asarray(feedback(), dtype=float)
                if isinstance(feedback,HeadFeedback):
                    stamps.add(feedback.stamp)
                yaw, pitch = self._angles(pose)
                if abs(yaw)>3 or abs(pitch)>2.6 or abs(pose[2,1])>.05 or np.max(abs(pose[:3,3]))>.005:
                    raise ValueError('Expected an upright head')
                readings.append((yaw,pitch,orientation(pose)[2]))
            if isinstance(feedback,HeadFeedback) and len(stamps)<7:
                raise ValueError('Stale head position')
            if np.max(np.ptp(readings, axis=0)) > .45:
                raise ValueError('Head still moving')
        except Exception:
            with self._lock:
                self._fault = True
                self._fault_reason = 'Upright check failed'
                self._enabled = False
                self._clear()
            print('SPEAKER_FOLLOW_STOPPED_LEVEL_REFERENCE', flush=True)
            return False
        with self._lock:
            if self._fault or self._enabled or self._referenced or self._pitch or self._yaw:
                return False
            self._level_yaw, self._level_pitch, self._level_roll = map(float, np.median(readings, axis=0))
            self._pace_origin=self._level_pitch
            self._center=dict(yaw=self._level_yaw,roll=self._level_roll)
            # Keep a further half degree of margin below the absolute measured limit.
            self._down_travel = DOWN - max(0., self._level_pitch) - .5
            self._referenced = True
            return True

    def _relative_pitch(self, absolute, stamp):
        """Handle a return from an upward gesture to an already upright pose.

        A level command can settle between optical zero and the wake reading.
        Only adjust the origin for *relative progress* at a verified level
        command. Never change the wake reference, down budget or hard stop.
        """
        relative=absolute-self._pace_origin
        samples=self._rest_samples
        returning=self._pitch<0
        # While speech is active the requested pitch can change every tick.
        # If the measured lift is already ahead of a small upward command,
        # freeze that command and verify the reading before returning to zero.
        # Never reinterpret a downward command or a lagging upward actuator.
        discrepancy=self._pitch-relative if returning else abs(relative)
        # Once stationary, let the sample window finish through small sensor
        # fluctuations. Re-entering the hold at every crossing of .35 degrees
        # would repeatedly pause horizontal tracking without collecting data.
        threshold=.20 if self._hold_started is not None else .35
        eligible=(self._referenced and -1.5<=self._pitch<=0 and discrepancy>threshold
                  and min(-.5,self._pitch-.15)<=absolute<=max(.5,self._level_pitch))
        if not eligible:
            self._rest_target=None
            self._hold_started=None
            samples.clear()
            return relative
        if returning and self._rest_target==0:
            return min(self._pitch,absolute)
        self._rest_target=self._pitch
        if self._hold_started is None:
            self._hold_started=stamp
        elif stamp-self._hold_started>=1.:
            raise ValueError('Unstable upright position')
        # Keep the two confirmations separate. Samples collected during
        # return travel cannot establish the resting position at zero.
        if samples and (samples[-1][2]!=returning or stamp-samples[-1][0]>.10):
            samples.clear()
        if not samples or stamp>samples[-1][0]:
            samples.append((stamp,absolute,returning))
        while samples and stamp-samples[0][0]>.32:
            samples.popleft()
        # No travel is requested while collecting this independent check.
        if len(samples)<7 or stamp-samples[0][0]<.24:
            return relative
        values=[s[1] for s in samples]
        if max(values)-min(values)>.20:
            return relative
        samples.clear()
        self._hold_started=None
        if returning:
            # Finish only the remaining lift-to-zero distance at the usual
            # rate. A positive (downward) command is forbidden on this path.
            self._rest_target=0.
            return min(self._pitch,absolute)
        self._pace_origin=float(np.median(values))
        self._rest_target=None
        return absolute-self._pace_origin

    def _relative_axis(self, axis, command, raw, stamp):
        """Establish a shifted zero only at a steady, centered set point.

        Never learn from a requested turn, from an out-of-range reading or
        from a repeated SDK packet. This origin is only for pacing travel.
        """
        if not self._referenced:
            return raw
        relative=raw-self._center[axis]
        reference,window=(self._level_yaw,3.) if axis=='yaw' else (self._level_roll,1.5)
        if (command!=0. or abs(raw)>window or abs(raw-reference)>window
                or abs(relative)<window*.30):
            self._settling.pop(axis,None)
            return relative
        samples=self._settling.setdefault(axis,deque())
        if samples and stamp-samples[0][0]>=1.:
            raise ValueError('Unstable upright position')
        if not samples or stamp>samples[-1][0]:
            samples.append((stamp,raw))
        # Keep a fixed deadline even if motion or a packet gap spoils a window.
        recent=[s for s in samples if stamp-s[0]<=.32]
        if (len(recent)>=7 and stamp-recent[0][0]>=.24
                and max(b[0]-a[0] for a,b in zip(recent,recent[1:]))<=.10
                and np.ptp([s[1] for s in recent])<=.20):
            self._center[axis]=float(np.median([s[1] for s in recent]))
            del self._settling[axis]
            self._progress.pop(axis,None)
            return raw-self._center[axis]
        return relative

    def _feedback_ok(self, pose, now, goal_pitch, stamp):
        yaw, pitch = self._angles(pose)
        roll=orientation(pose)[2]
        if not self._tilt_trace or now-self._tilt_trace[-1]['time']>=.05:
            self._tilt_trace.append(dict(time=round(now,4),age_ms=round(max(0,now-stamp)*1000),
                                         goal=round(goal_pitch,3),command=round(self._pitch,3),
                                         measured=round(pitch,3),yaw_command=round(self._yaw,3),
                                         yaw_measured=round(yaw,3),roll_command=round(self._roll,3),
                                         roll_measured=round(roll,3)))
        pitch=self._relative_pitch(pitch,stamp)
        self._measured=(self._relative_axis('yaw',self._yaw,yaw,stamp),pitch,
                        self._relative_axis('roll',self._roll,roll,stamp))
        # Independent of the pacing origin, keep checking the original
        # wake reference and actual roll before any downward movement.
        yaw-=self._level_yaw
        roll-=self._level_roll
        self._wake_roll=roll
        # Stop if feedback no longer follows commands, even inside the envelope.
        tolerance = min(1.5, self._down_travel*.70) if self._pitch > 0 else 1.5
        tilt_lag=self._hold_started is None and abs(self._pitch-pitch)>tolerance
        if tilt_lag or abs(self._yaw-yaw) > 5 or abs(self._roll-roll)>3:
            if self._lag_since is None:
                self._lag_since = now
            return now - self._lag_since < .45
        self._lag_since = None
        return True

    def _paced(self, axis, current, goal, measured, lead, rate, dt, now):
        """Keep the next target close to actual travel, including on a slow link."""
        if axis in self._settling:
            return current
        error=current-measured
        if abs(error) < lead*.72:
            self._progress.pop(axis,None)
        else:
            # Capping the lead must not mask a stuck actuator. Require
            # measurable travel in the commanded direction, not just noise.
            sign=math.copysign(1.,error)
            last,anchor,direction,sent=self._progress.setdefault(axis,(now,measured,sign,current))
            # An expressive turn can reverse direction while the encoder
            # offset stays on one side of zero. Count only actual movement
            # matching command travel, never a command change on its own.
            moved=measured-anchor
            followed=(axis!='tilt' and abs(current-sent)>=.20 and abs(moved)>=.14
                      and moved*(current-sent)>0)
            if direction!=sign or sign*moved>=min(.14,lead*.25) or followed:
                self._progress[axis]=(now,measured,sign,current)
            elif now-last>=.45:
                raise ValueError('No progress on '+axis)
        step=clamp(goal-current,-rate*dt,rate*dt)
        # Never chase a noisy measurement or advance further out of bounds.
        return current+clamp(step,min(0.,-lead-error),max(0.,lead-error))

    def _target(self, native, accent, now):
        """Choose one desired pose. Limit the total orientation after blending."""
        y,p=self._goal if now<self._expires else (0.,0.)
        if self._reply_anchor is not None:
            y,p=self._reply_anchor
        r=0.
        if self._referenced:
            if self._direct and now<self._direct[1]:
                native=self._direct[0]
            else:
                self._direct=None
            if native is not None:
                pose=np.asarray(native,dtype=float)
                if pose.shape==(4,4) and np.isfinite(pose).all():
                    a,b,c=orientation(pose)
                    # Intentional SDK looks take priority over the speaker.
                    # Never copy an animation's translation toward the body.
                    if max(abs(a),abs(b),abs(c))>.05:
                        y,p,r=a,b,c
            lift,tilt=accent[:2]
            if len(accent)>2:
                y+=accent[2]
            p-=lift
            r+=tilt
        if self._horizontal_only:
            p=r=0.
        # Flatten the roll BEFORE looking down. Never add a gesture on top
        # of the downward cap. Use the observed resting offset at every yaw.
        if p>0 or self._pitch>0:
            r=0.
        if abs(self._roll)>.25:
            p=min(0.,p)
        return (clamp(y,-SEARCH_SIDE,SEARCH_SIDE),clamp(p,-UP,self._down_travel),
                clamp(r,-ROLL,ROLL))

    def pose(self, feedback, native=None, accent=(0.,0.)):
        """One motor tick. Feedback reads the SDK's in-memory pose."""
        with self._lock:
            now=self._clock()
            dt=clamp(now-self._last_tick,0.,.05)
            self._last_tick=now
            if self._fault:
                return np.eye(4)
            y,p,r=self._target(native,accent,now)
            self._gesturing=any(accent)
            if not any((y,p,r,self._yaw,self._pitch,self._roll,self._rest_target is not None,
                        self._settling,self._progress,self._lag_since is not None)):
                self._progress.clear()
                return np.eye(4)
            try:
                raw=np.asarray(feedback(),dtype=float)
                stamp=feedback.stamp if isinstance(feedback,HeadFeedback) else now
                if not self._feedback_ok(raw,now,p,stamp):
                    raise ValueError('position lag')
                if self._hold_started is not None:
                    # Hold all three axes at the last target. No travel is
                    # expected against a held set point. Sensor freshness,
                    # absolute limits and the one-second deadline still apply.
                    for axis in ('yaw','roll'):
                        if axis in self._progress:
                            since,*origin=self._progress[axis]
                            self._progress[axis]=(since+dt,*origin)
                    return head_pose(self._yaw,self._pitch,self._roll)
                if self._lag_since is not None:
                    p=min(p,self._pitch)
                if self._rest_target is not None:
                    p=self._rest_target
                if self._referenced:
                    actual_y,actual_p,actual_r=self._measured
                    yaw=self._paced('yaw',self._yaw,y,actual_y,3.,YAW_RATE,dt,now)
                    down=max(p,self._pitch)>0
                    lead=min(.70,self._down_travel*.55) if down else .85
                    if max(abs(actual_r),abs(self._wake_roll))>1. or abs(self._roll)>.25:
                        p=min(p,0.)
                    pitch=self._paced('tilt',self._pitch,p,actual_p,lead,
                                      2. if down else PITCH_RATE,dt,now)
                    roll=self._paced('roll',self._roll,r,actual_r,1.5,12.,dt,now)
                else:
                    yaw=self._yaw+clamp(y-self._yaw,-YAW_RATE*dt,YAW_RATE*dt)
                    pitch=self._pitch+clamp(p-self._pitch,-PITCH_RATE*dt,PITCH_RATE*dt)
                    roll=0.
            except Exception as exc:
                self._fault=True
                self._fault_reason=(str(exc) if isinstance(exc,ValueError) and str(exc) in (
                    'Missing position','Stale head position','Unstable upright position',
                    'Position outside tracking envelope','Unexpected tilt',
                    'position lag','No progress on tilt','No progress on yaw','No progress on roll')
                    else 'Invalid head feedback')
                self._enabled=False
                self._clear()
                print('SPEAKER_FOLLOW_STOPPED_POSE_FEEDBACK',self._fault_reason,flush=True)
                return np.eye(4)  # Caller suppresses all motor writes on fault.
            self._yaw,self._pitch,self._roll=yaw,pitch,roll
            return head_pose(yaw,pitch,roll)


def visible_faces(jpeg):
    # Same CPU-only Vision helper as the reader. No new camera or image files.
    from document_reading import executable
    result = subprocess.run([str(executable()), '--speaker-position'], input=jpeg,
                            capture_output=True, check=True, timeout=.5)
    return json.loads(result.stdout)


def bearing(host):
    """Read the wired microphone array only to disambiguate visible faces."""
    angles = []
    for i in range(2):
        if i:
            time.sleep(.11)
        conn = http.client.HTTPConnection(host, 8000, timeout=.12)
        try:
            conn.request('GET', '/api/state/doa')
            response = conn.getresponse()
            if response.status != 200:
                return None
            data = json.loads(response.read(1024))
        finally:
            conn.close()
        if not data or not data.get('speech_detected') or not 0 <= data['angle'] <= math.pi:
            return None
        angles.append(90. - math.degrees(data['angle']))
    if abs(angles[0] - angles[1]) <= 15:
        return sum(angles) / 2


def choose_face(faces, direction):
    if not faces or any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in faces):
        return None
    if len(faces) == 1:
        return faces[0]
    angle = direction()
    if angle is None:
        return None
    # Approximate horizontal offsets. Never steer on sound alone.
    ranked = sorted((abs(math.degrees(math.atan((.5-x)*1.65))-angle), (x,y)) for x,y in faces)
    if ranked[0][0] <= 18 and ranked[1][0] - ranked[0][0] >= 10:
        return ranked[0][1]


def watch(dashboard, stopping, allowed, direction):
    """Use only the newest camera sample. Never block safety, audio or motors."""
    follow = dashboard.follow
    stream=follow.stream
    if stream is not None:
        try:
            watch_stream(follow,stream,stopping,allowed,direction)
            return
        except Exception as exc:
            print('SDK_TRACKER_STREAM_FALLBACK',type(exc).__name__,flush=True)
        finally:
            stream.stop()
            follow.use_stream(None)
    last = 0.
    while not stopping.wait(.05):
        if not allowed():
            follow.reset()
            continue
        if not follow.listening():
            continue
        frame = dashboard.frame
        if not frame or frame[0] <= last:
            continue
        last, jpeg = frame
        del frame
        try:
            if not 0 <= time.monotonic() - last <= MAX_FRAME_AGE:
                continue
            center=choose_face(visible_faces(jpeg),direction)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError,
                http.client.HTTPException):
            center = None
        finally:
            del jpeg
        if allowed() and not stopping.is_set():
            follow.observe(last,center)
        else:
            follow.reset()


def watch_stream(follow,stream,stopping,allowed,direction):
    """Feed Reachy's tracker independently of the preview and safety sampling."""
    running=False
    while not stopping.wait(.065):
        permitted=allowed()
        if not permitted or not follow.listening():
            if running:
                stream.stop()
                running=False
            if not permitted:
                follow.reset()
            continue
        if not running:
            stream.start()
            running=True
        sample=stream.read()
        if sample is None:
            continue
        stamp,faces,width,height=sample
        if len(faces)>1:
            # With several faces, require a clear match to the microphone.
            centers=[(f.nose[0]/(width-1),f.nose[1]/(height-1)) for f in faces]
            try:
                selected=choose_face(centers,direction)
            except (OSError,ValueError,KeyError,TypeError,http.client.HTTPException):
                selected=None
            faces=[] if selected is None else [faces[centers.index(selected)]]
        if allowed() and not stopping.is_set():
            follow.observe(stamp,None,detections=(faces,width,height))
            if not follow.status()['sdk_gaze']:
                raise RuntimeError('SDK steering unavailable')
        else:
            follow.reset()
