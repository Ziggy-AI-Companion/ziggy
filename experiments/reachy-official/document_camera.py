"""One short burst from the active wired camera. No new camera owner or files."""
import base64
import json
import queue
import subprocess
import sys
import time
from pathlib import Path

MAX_PIXELS = 3840 * 2592
MAX_BYTES = 4_800_000


def source_pad(camera):
    """Use the decoded BGR image before the SDK's preview scaler and JPEG encoder."""
    element = camera._appsink_video
    for _ in range(5):
        src = element.get_static_pad('sink').get_peer()
        element = src.get_parent_element()
        if element.get_factory().get_name() == 'videoscale':
            return element.get_static_pad('sink').get_peer()
    raise ValueError('No unscaled camera pad')


def capture(camera, cancelled):
    """Hold references briefly, never encode or wait on the media thread."""
    from reachy_mini.media.webrtc_client_gstreamer import Gst
    src = source_pad(camera)
    spec = src.get_current_caps().get_structure(0)
    width, height = spec.get_value('width'), spec.get_value('height')
    if (spec.get_string('format') != 'BGR' or not 0 < width <= 3840
            or not 0 < height <= 3840 or width * height > MAX_PIXELS):
        raise ValueError('Unsupported native format')
    count = 5 if width*height <= 2_100_000 else 3
    pending = queue.Queue(maxsize=1)
    def sample(pad, info):
        buf = info.get_buffer()
        if buf is not None and not pending.full():
            pending.put_nowait((time.monotonic(), buf))
        return Gst.PadProbeReturn.OK

    probe = src.add_probe(Gst.PadProbeType.BUFFER, sample)
    frames, stamps = [], []
    try:
        until = time.monotonic()+.72
        while len(frames)<count and time.monotonic()<until and not cancelled():
            try:
                stamp, buf = pending.get(timeout=.045)
            except queue.Empty:
                continue
            if stamps and stamp-stamps[-1]<.065:
                continue
            stride = (width*3+3) & ~3
            if buf.get_size() != stride*height:
                raise ValueError('Unexpected frame stride')
            frames.append(buf.extract_dup(0,buf.get_size()))
            stamps.append(stamp)
    finally:
        src.remove_probe(probe)
    if cancelled():
        return None
    if not frames:
        raise RuntimeError('No decoded camera samples')
    # Only the VLM environment has OpenCV. Keep raw pixels off the shared
    # safety socket, and do the expensive work outside the media thread.
    from run import VLM
    proc = subprocess.run([VLM/'.venv/bin/python','-Bs',Path(__file__).resolve(),
                           str(width),str(height),str(len(frames))],
                          input=b''.join(frames),capture_output=True,timeout=2.7,check=True)
    if cancelled():
        return None
    header, data = proc.stdout.split(b'\n',1)
    details = json.loads(header)
    if not data:
        return {}  # No document yet. Keep looking.
    stamp = stamps[details['index']]
    return dict(frame='data:image/'+details['format']+';base64,'+base64.b64encode(data).decode('ascii'),
                captured_at=time.time()-(time.monotonic()-stamp),
                source_size=(width,height), page_size=details['size'], burst=len(frames))


def best_page(frames):
    """Choose a sharp frame without locating, cropping or warping any page."""
    import cv2
    import numpy as np
    from PIL import Image
    import io
    best = None
    for i, frame in enumerate(frames):
        # Use the central region for the score ONLY. The entire color image
        # goes to Gemma, even with no borders or a tilted handwritten note.
        gray = cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        if gray.std() < 4:
            continue
        h,w = gray.shape
        center=gray[h//8:h-h//8,w//8:w-w//8]
        sharpness=float(np.mean(np.minimum(np.abs(cv2.Laplacian(center,cv2.CV_32F)),90.)**2))
        if best is None or sharpness>best[0]:
            best=sharpness,i
    if best is None:
        return {},b''
    i=best[1]
    image=Image.fromarray(cv2.cvtColor(frames[i],cv2.COLOR_BGR2RGB))
    # Lossless for Reachy's decoded 720p frames. Larger camera sources
    # can exceed the private socket limit. Never resize or crop to fit.
    buf=io.BytesIO()
    image.save(buf,format='PNG',compress_level=1)
    if buf.tell()<=MAX_BYTES:
        return dict(index=i,size=image.size,format='png'),buf.getvalue()
    for quality in (98,93,85):
        buf=io.BytesIO()
        image.save(buf,format='JPEG',quality=quality,subsampling=0)
        if buf.tell()<=MAX_BYTES:
            return dict(index=i,size=image.size,format='jpeg'),buf.getvalue()
    raise ValueError('Oversized photograph')


if __name__=='__main__':
    import numpy as np
    from run import VLM
    sys.path.append(str(VLM))
    w,h,count = map(int,sys.argv[1:])
    if not (0<w<=3840 and 0<h<=3840 and w*h<=MAX_PIXELS and 1<=count<=5):
        raise ValueError('Invalid frame size')
    stride=(w*3+3)&~3
    raw=sys.stdin.buffer.read(count*h*stride)
    frames=np.frombuffer(raw,np.uint8).reshape(count,h,stride)[:,:,:3*w].reshape(count,h,w,3)
    details,encoded=best_page(frames)
    sys.stdout.buffer.write(json.dumps(details).encode()+b'\n'+encoded)
