"""A trip and release decision for the stock Reachy Mini 1.16 tracker.

This is a reactive guard on observed motion, not a firmware travel limit.
Only the robot detects faces and chooses where to look. Positive pitch is down.
"""
import math

import numpy as np

from follow import orientation


# On this unit the front gap was generous at measured 18.3 degrees and
# close at 24.9. These are trial settings, not mechanical specifications.
# Returning from that tilt, 7 commanded still measured 13.7. Trip on the
# sensor, and keep a separate shallow command for the temporary base.
TRIP = 16.
EARLY = 9.
RELIEF = 3.
RELEASE_BELOW = 12.
LOOK_AHEAD = .075


class PoseStream:
    """Consume the 50 Hz head reports already delivered by Reachy's SDK.

    Repeated reads of a cached SDK packet are not fresh measurements.
    """
    def __init__(self, client):
        self.client = client
        # Wait for a packet delivered after the monitor started. The last
        # cached reading can still be from the parked position at wake.
        self.packet = getattr(client, '_last_head_pose', None)
        self.when = None

    def __call__(self, now):
        packet = getattr(self.client, '_last_head_pose', None)
        if packet is None:
            return None
        if self.packet is packet:
            return None if self.when is None or now-self.when > .20 else (self.pose, self.when)
        self.pose = np.asarray(packet.head_pose, dtype=float)
        self.packet, self.when = packet, now
        return self.pose, now


def angles(pose):
    if (pose.shape != (4, 4) or not np.isfinite(pose).all()
            or np.max(np.abs(pose[3] - [0., 0., 0., 1.])) > .001
            or np.max(np.abs(pose[:3, :3].T @ pose[:3, :3]-np.eye(3))) > .02
            or np.linalg.det(pose[:3, :3]) < .98):
        raise ValueError('Invalid head pose')
    return orientation(pose)


def shallow_pose(pose):
    """Keep the measured heading and bank. Never push a shallow pose lower."""
    yaw, pitch, _ = angles(pose)
    if pitch <= RELIEF:
        return pose.copy()
    # Rotate around the horizontal pitch axis at the current yaw. Avoid the
    # legacy controller's side-angle clamp and never change the body target.
    a = math.radians(yaw)
    axis = np.array([-math.sin(a), math.cos(a), 0.])
    x, y, z = axis
    skew = np.array([[0., -z, y], [z, 0., -x], [-y, x, 0.]])
    delta = math.radians(RELIEF - pitch)
    rotation = np.eye(3) + math.sin(delta)*skew + (1-math.cos(delta))*(skew @ skew)
    target = pose.copy()
    target[:3, :3] = rotation @ pose[:3, :3]
    return target


class FrontClearance:
    def __init__(self):
        self.hits = 0
        self.interrupted()

    def interrupted(self):
        self.previous = None
        self.fast_descent = False
        self.corrected = False
        self.level_since = None

    def needs_correction(self, pitch, stamp, height):
        """Debounce only the Mac's requests. Reachy is always free to track.

        A sustained low view is one dip. Only a continuous return to a
        shallow pitch permits another correction, irrespective of any face.
        """
        if self.corrected:
            if pitch > RELEASE_BELOW:
                self.level_since = None
            elif self.level_since is None:
                self.level_since = stamp
            elif stamp-self.level_since >= .6:
                self.interrupted()
            return False
        if not self.risk(pitch, stamp, height):
            return False
        self.corrected = True
        self.hits += 1
        return True

    def risk(self, pitch, now, height=0.):
        # Height and pitch are independent. Raising the head never buys
        # permission to tilt further. When the whole head comes down too,
        # allow extra reaction time only for a simultaneous forward dip.
        prev = self.previous
        if prev and now<=prev[0]:
            return pitch>=TRIP
        self.previous = (now, pitch, height)
        fast = self.fast_descent
        self.fast_descent = False
        if pitch >= TRIP:
            return True
        if prev and .009 <= now-prev[0] <= .120:
            rate = (pitch-prev[1]) / (now-prev[0])
            # The bedroom trial crossed level and reached a steep downward
            # tilt in ~130 ms. Two fast, consecutive pitch samples give the
            # wired request a head start. A single jump or turn never suffices.
            self.fast_descent = rate > 135 and now-prev[0]<=.055
            if fast and self.fast_descent and pitch>=-1 and pitch+.115*rate>=TRIP:
                return True
            if pitch<EARLY:
                return False
            dropping = (prev[2]-height)/(now-prev[0]) > .04
            lead = LOOK_AHEAD + (.025 if dropping else 0.)
            return rate > 0 and pitch + rate*lead >= TRIP
        return False
