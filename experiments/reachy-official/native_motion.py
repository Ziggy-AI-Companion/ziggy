"""Use Reachy's own gaze geometry and speech motion before the final tilt check.

The wireless daemon would apply an extra pitch trim and speech offsets AFTER
an SDK set_target call. Run those SDK computations here instead. There is one
camera stream, one movement manager, one motor writer and no model download.
"""
from collections import deque
import math
import threading
import time

import numpy as np


def local_detector():
    from huggingface_hub import constants
    from reachy_mini.vision.face_detector import FaceDetector
    # The SDK normally tries the Hub. Refuse to load without offline mode.
    if not constants.HF_HUB_OFFLINE:
        raise RuntimeError('Tracking requires the offline model cache')
    return FaceDetector()


class FaceStream:
    """Tap the newest decoded frame without pulling from the app's camera queue."""
    def __init__(self, camera):
        from reachy_mini.media.webrtc_client_gstreamer import Gst
        self.detector=local_detector()
        self._gst=Gst
        self._frames=deque(maxlen=1)
        self._pad=camera._appsink_video.get_static_pad('sink')
        spec=self._pad.get_current_caps().get_structure(0)
        w,h=spec.get_value('width'),spec.get_value('height')
        if spec.get_string('format')!='BGR' or not 1<=w<=3840 or not 1<=h<=3840:
            raise ValueError('Unexpected camera format')
        self._shape=(h,w)
        self.width=min(w,320)
        self.height=max(2,round(h*self.width/w/2)*2)
        self._x=(np.arange(self.width)*w//self.width)
        self._y=(np.arange(self.height)*h//self.height)[:,None]
        self._probe=None

    def start(self):
        if self._probe is None:
            self._probe=self._pad.add_probe(self._gst.PadProbeType.BUFFER,self._sample)
            if not self._probe:
                raise RuntimeError('Camera tap unavailable')

    def _sample(self,pad,info):
        # GStreamer thread. Do not copy pixels, encode or run inference here.
        buf=info.get_buffer()
        if buf is not None:
            self._frames.append((time.monotonic(),buf))
        return self._gst.PadProbeReturn.OK

    def stop(self):
        if self._probe is not None:
            self._pad.remove_probe(self._probe)
            self._probe=None
        self._frames.clear()

    def read(self):
        if not self._frames:
            return None
        stamp,buf=self._frames.pop()
        h,w=self._shape
        stride=(w*3+3)&~3
        if buf.get_size()!=stride*h:
            raise ValueError('Unexpected frame stride')
        ok,mapping=buf.map(self._gst.MapFlags.READ)
        if not ok:
            raise RuntimeError('Camera buffer unavailable')
        try:
            image=np.ndarray((h,w,3),np.uint8,buffer=mapping.data,strides=(stride,3,1))
            small=image[self._y,self._x]
        finally:
            buf.unmap(mapping)
        return stamp,self.detector.detect(small),self.width,self.height


class ReachyGaze:
    """Same detector and tracking pipeline as Reachy, with one wired camera."""
    def __init__(self, camera):
        from reachy_mini.vision.face_tracking import FaceTracker
        from reachy_mini.vision.look_at import look_at_image_pose
        self.camera = camera
        self._tracker=FaceTracker
        self.look = look_at_image_pose
        self.reset()

    def reset(self):
        # No FaceTracker.start(). That opens a Pi-local socket. Feed the
        # pinned SDK's detection entry point from our single wired stream.
        self.tracker = self._tracker()
        self.latest = None

    def track(self, detections, stamp):
        faces,width,height=detections
        # SDK owns acquisition, jump rejection, association and filtering.
        self.tracker._process_detections(faces,width,height,self.camera.K,self.camera.D,stamp)
        self.latest=self.tracker.latest()
        if self.latest is not None and self.latest.center is not None:
            x,y=self.latest.center
            return ((x+1)*.5,(y+1)*.5)

    def target(self, center, anchor):
        from follow import orientation
        x,y = 2*center[0]-1,2*center[1]-1
        width,height = self.camera.resolution
        K,D = self.camera.K,self.camera.D
        if K is None or D is None or width<=0 or height<=0:
            raise ValueError('No camera calibration')
        pose = self.look(u=(x+1)*.5*(width-1), v=(y+1)*.5*(height-1),
                         K=K,D=D,T_world_head=anchor)
        yaw,pitch,_ = orientation(pose)
        if not (math.isfinite(yaw) and math.isfinite(pitch)):
            raise ValueError('Invalid camera aim')
        # The SDK already filters small movements. Leave a narrow central
        # region for the last bit of camera noise without adding pitch trim.
        base_yaw,base_pitch,_ = orientation(anchor)
        return (base_yaw if abs(x)<.05 else yaw,
                base_pitch if abs(y)<.08 else pitch)


class SpeechMotion:
    """Run Reachy's scheduler on the WebRTC GLib loop, upstream of the guard."""
    def __init__(self, sample_rate):
        from reachy_mini.motion.head_wobbler import HeadWobbler
        from reachy_mini.motion.goto import GotoMove, InterpolationTechnique
        self._lock=threading.Lock()
        self._rate=sample_rate
        self._scheduler=HeadWobbler
        self._player=None
        self._sample = None
        self._active = None
        # A single small symmetric acknowledgment. Reachy interpolates the
        # move and its return. No repeating idle animation or joint feedback.
        self._ears=GotoMove(np.eye(4),None,np.zeros(2),np.radians([-7.,7.]),
                            0.,None,.425,InterpolationTechnique.MIN_JERK)

    def antennas(self, elapsed):
        t=min(elapsed,.85-elapsed)
        return self._ears.evaluate(t)[1]

    def begin(self):
        self.clear()
        turn=object()
        def publish(offsets):
            if turn is self._active:
                # Only rotations, never the translation toward the housing.
                angles=tuple(math.degrees(offsets[i]) for i in (4,3,5))
                if all(map(math.isfinite,angles)):
                    self._sample=(turn,time.monotonic(),angles)
        with self._lock:
            self._player=self._scheduler(publish,self._rate)
            self._player.start()
            self._active=turn

    def clear(self):
        with self._lock:
            self._active = self._sample = None
            if self._player is not None:
                self._player.close()
                self._player=None

    def feed(self, data):
        player=self._player
        if player is None:
            return
        # Outgoing local stream, normally in 20 ms chunks. The SDK invalidates
        # scheduled callbacks on close even if feed races a capture or sleep.
        pcm = np.asarray(data,dtype=np.float32)
        if pcm.ndim==2:
            pcm = pcm.mean(axis=0 if pcm.shape[0]<pcm.shape[1] else 1)
        player.feed(pcm,time.monotonic_ns())

    def offset(self, now):
        sample = self._sample
        if not sample or sample[0] is not self._active or not 0 <= now-sample[1] < .18:
            return (0.,0.,0.)
        pitch,roll,yaw = sample[2]
        # Speech can raise or turn the head, never press it down toward the body.
        return max(0.,-pitch),roll,yaw
