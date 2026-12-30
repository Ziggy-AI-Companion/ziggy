"""Native Ziggy's wired video path. Only this module knows about GStreamer.

The SDK owns the ordinary two-way call. Tap its decoded video upstream of
videorate so interpolated duplicates can never look like new room samples.
A temporary receiver has no audio or motion channels and exists only while
the original video is missing. No saved frames or global SDK modifications.
"""
import json
import socket
import threading
import time

from reachy_mini.media.webrtc_client_gstreamer import Gst, GstWebRTCClient
from websockets.sync.client import connect
from document_camera import source_pad

MAX_AGE = .45
BUFFER_MS = 90
RESYNC_AFTER = .8
# Negotiate before the two-second loss threshold. One missed sample
# alone cannot start a new receiver.
REPAIR_AFTER = 1.35
HEALTHY_SECONDS = 6.
RETRY_SECONDS = 10.


def local_address(host):
    # The dedicated link is directly addressed. Do not enumerate wireless
    # interfaces or contact a public server to discover the local address.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((host, 8443))
        ip = sock.getsockname()[0]
    if host == '10.77.0.2' and ip != '10.77.0.1':
        raise RuntimeError('Reachy Ethernet address unavailable')
    return ip


def configure_element(element, address):
    factory = element.get_factory()
    name = factory.get_name() if factory else ''
    if name == 'webrtcbin':
        # Apply before negotiation. The SDK also applies its own latency later.
        element.set_property('latency', BUFFER_MS)
        ice = element.get_property('ice-agent')
        # Same ownership rule as reachy_mini.media.media_server._keep_ice_agent_alive.
        # On bundled macOS PyGObject the public ref() is unavailable and
        # find_library("gobject-2.0") fails. Use the binding's own ref.
        if ice.__grefcount__ == 1:
            ice._ref()
        if not ice.emit('add-local-ip-address', address):
            raise RuntimeError('Could not bind Reachy media to Ethernet')
        return True
    if name == 'rtph264depay':
        element.set_property('request-keyframe', True)
    return False


def configure_source(src, address):
    src.set_property('stun-server', None)
    src.set_property('do-retransmission', True)
    ready = threading.Event()

    def added(_bin, _parent, element):
        if configure_element(element, address):
            ready.set()

    src.connect('deep-element-added', added)
    return ready


def active_producer(host, port):
    """Use Reachy's signalling protocol with bounded waits, even after a restart."""
    with connect(f'ws://{host}:{port}', proxy=None, open_timeout=.45, close_timeout=.15) as ws:
        ws.recv(timeout=.3)  # Signalling welcome
        ws.send('{"type":"list"}')
        reply = json.loads(ws.recv(timeout=.3))
    if reply.get('type') == 'list':
        for source in reply.get('producers', []):
            if (source.get('meta') or {}).get('name') == 'reachymini' and source.get('id'):
                return source['id']
    raise ConnectionError('Reachy camera unavailable')


def open_call(host, port, camera_specs, log_level, daemon_url):
    address = local_address(host)
    peer = active_producer(host, port)
    call = GstWebRTCClient(log_level=log_level, peer_id=peer, signaling_host=host,
                           signaling_port=port, camera_specs=camera_specs)
    call.daemon_url = daemon_url or f'http://{host}:8000'
    call._webrtcbin_latency_ms = max(BUFFER_MS, call._webrtcbin_latency_ms)
    call._appsink_video.set_property('sync', False)
    call.wired_ready = configure_source(call._webrtcsrc, address)
    # A media server restart can change the producer ID without changing
    # Reachy's address. Never retry a dead session ID indefinitely.
    call.repair_source = lambda: VideoOnly(host, port, active_producer(host, port), address)
    call.open()
    return call


class Latest:
    """One actual decoded frame, referenced only until read or replaced."""
    def __init__(self, pad):
        self.pad = pad
        self.sample = None
        self.last = self.since = None
        self.pts = None
        self.count = 0
        self.lock = threading.Lock()
        self.closed = False
        self.probe = pad.add_probe(Gst.PadProbeType.BUFFER, self._accept)

    def _accept(self, pad, info):
        buf = info.get_buffer()
        if buf is not None and not buf.get_flags() & (Gst.BufferFlags.CORRUPTED | Gst.BufferFlags.GAP):
            now = time.monotonic()
            with self.lock:
                if not self.closed:
                    if (buf.pts != Gst.CLOCK_TIME_NONE and self.pts is not None
                            and buf.pts <= self.pts and now - self.last < 2.
                            and not buf.has_flags(Gst.BufferFlags.DISCONT)):
                        return Gst.PadProbeReturn.OK
                    if self.last is None or now - self.last > .55:
                        self.since = now
                    self.last = now
                    self.pts = None if buf.pts == Gst.CLOCK_TIME_NONE else buf.pts
                    self.count += 1
                    self.sample = (now, buf)
        return Gst.PadProbeReturn.OK

    def take(self, after):
        with self.lock:
            sample, self.sample = self.sample, None
        if sample and sample[0] > after and time.monotonic() - sample[0] <= MAX_AGE:
            return sample
        return None

    def refresh(self):
        import gi
        gi.require_version('GstVideo', '1.0')
        from gi.repository import GstVideo
        return self.pad.send_event(GstVideo.video_event_new_upstream_force_key_unit(
            Gst.CLOCK_TIME_NONE, True, 0))

    def close(self):
        with self.lock:
            self.closed = True
            self.sample = None
        self.pad.remove_probe(self.probe)


class Encoder:
    """Encode only the chosen frames. No stale output after an encoder timeout."""
    def __init__(self):
        self.pipeline = None
        self.shape = None

    def jpeg(self, pad, buf, quality=85):
        caps = pad.get_current_caps()
        if not caps:
            return None
        spec = caps.get_structure(0)
        width, height = spec.get_value('width'), spec.get_value('height')
        if spec.get_string('format') != 'BGR' or not (0 < width <= 3840 and 0 < height <= 2592):
            return None
        if buf.get_size() != ((width*3+3) & ~3)*height:
            return None
        if (width, height, quality) != self.shape:
            self.close()
            self.pipeline = Gst.parse_launch(
                'appsrc name=source is-live=true format=time ! '
                f'video/x-raw,format=BGR,width={width},height={height},framerate=0/1 ! '
                f'videoconvert ! video/x-raw,format=I420 ! jpegenc quality={quality} ! '
                'appsink name=jpeg sync=false async=false drop=true max-buffers=1')
            self.source = self.pipeline.get_by_name('source')
            self.sink = self.pipeline.get_by_name('jpeg')
            self.pipeline.set_state(Gst.State.PLAYING)
            self.shape = width, height, quality
        if self.source.push_buffer(buf) == Gst.FlowReturn.OK:
            sample = self.sink.try_pull_sample(180 * Gst.MSECOND)
            if sample:
                encoded = sample.get_buffer()
                if encoded.get_size() >= 590000:
                    if quality > 55:
                        return self.jpeg(pad, buf, 55)
                    return None
                return encoded.extract_dup(0, encoded.get_size())
        self.close()
        return None

    def close(self):
        if self.pipeline is not None:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = self.shape = self.source = self.sink = None


class VideoOnly:
    """Receive only. Discard the offered audio track in GStreamer without sampling it."""
    def __init__(self, host, port, peer, address):
        self.pipeline = Gst.parse_launch(
            'webrtcsrc name=receiver '
            'queue name=input max-size-buffers=2 leaky=downstream ! videoconvert ! '
            'video/x-raw,format=BGR ! fakesink name=output sync=false async=false '
            'fakesink name=discard sync=false async=false enable-last-sample=false')
        src = self.pipeline.get_by_name('receiver')
        self.ready = configure_source(src, address)
        signaller = src.get_property('signaller')
        signaller.set_property('producer-peer-id', peer)
        signaller.set_property('uri', f'ws://{host}:{port}')
        target = self.pipeline.get_by_name('input').get_static_pad('sink')
        discard = self.pipeline.get_by_name('discard').get_static_pad('sink')

        def added(_src, pad):
            if pad.get_name().startswith('video') and not target.is_linked():
                pad.link(target)
            elif pad.get_name().startswith('audio') and not discard.is_linked():
                pad.link(discard)

        src.connect('pad-added', added)
        self.latest = Latest(self.pipeline.get_by_name('output').get_static_pad('sink').get_peer())
        self.pipeline.set_state(Gst.State.PLAYING)

    def close(self):
        self.latest.close()
        self.pipeline.set_state(Gst.State.NULL)


class Feed:
    """A single consumer selects the most recent real sample, with bounded redial."""
    def __init__(self, camera, report):
        if not camera.wired_ready.is_set():
            raise RuntimeError('Missing Ethernet media binding')
        self.primary = Latest(source_pad(camera))
        self.dial = camera.repair_source
        self.encode = Encoder()
        self.report = report
        self.backup = None
        self.opened = self.last_sent = time.monotonic()
        self.next_refresh = self.next_dial = self.opened
        self.using_backup = False

    def _retire(self, now):
        old, self.backup = self.backup, None
        self.next_dial = now + 1.
        old.close()

    def read(self):
        now = time.monotonic()
        silence = now - (self.primary.last or self.opened)
        if silence >= RESYNC_AFTER and now >= self.next_refresh:
            self.next_refresh = now + 2.
            try:
                self.primary.refresh()
                self.report('VIDEO_REFRESH_REQUESTED')
            except Exception:
                self.report('VIDEO_REFRESH_UNAVAILABLE')
        if self.backup:
            last = self.backup.latest.last or self.dial_time
            if ((silence < .55 and now - (self.primary.since or now) >= HEALTHY_SECONDS)
                    or now - last >= RETRY_SECONDS):
                self._retire(now)
        if not self.backup and silence >= REPAIR_AFTER and now >= self.next_dial:
            self.next_dial = now + RETRY_SECONDS
            try:
                self.dial_time = now
                self.backup = self.dial()
                self.report('VIDEO_RECONNECTING')
            except Exception:
                self.report('VIDEO_RETRY_FAILED')
        choices = [self.primary]
        if self.backup and self.backup.ready.is_set():
            choices.append(self.backup.latest)
            if self.using_backup:
                # A flapping primary must not alternate the two feeds.
                choices.reverse()
        for source in choices:
            item = source.take(self.last_sent)
            if not item:
                continue
            stamp, buf = item
            try:
                jpg = self.encode.jpeg(source.pad, buf)
            except Exception:
                self.encode.close()
                jpg = None
            if not jpg:
                self.report('VIDEO_CONVERSION_FAILED')
                continue
            if time.monotonic() - stamp > MAX_AGE:
                self.report('VIDEO_SAMPLE_EXPIRED')
                continue
            self.last_sent = stamp
            repair = source is not self.primary
            if self.using_backup != repair:
                self.using_backup = repair
                self.report('VIDEO_REPAIR_FEED' if repair else 'VIDEO_PRIMARY_FEED')
            return stamp, jpg
        return None

    def close(self):
        self.primary.close()
        if self.backup:
            self._retire(time.monotonic())
        self.encode.close()
