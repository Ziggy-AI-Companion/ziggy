"""Run with client-env/bin/python -Bs check_camera.py. Loopback video and synthetic silence only."""
import os,sys,time,socket,contextlib
import run
os.environ.update(run.options())
import wired_video as w
from wired_video import Gst
from reachy_mini.media.camera_constants import ReachyMiniWirelessCamSpecs
from reachy_mini.media.webrtc_utils import get_producer_list
Gst.init(None)
from gi.repository import GLib
import threading
loop=GLib.MainLoop()
threading.Thread(target=loop.run,daemon=True).start()
addr='127.0.0.1'
@contextlib.contextmanager
def producer():
    with socket.socket() as s:
        s.bind((addr,0))
        port=s.getsockname()[1]
    p=Gst.parse_launch('webrtcsink name=sender videotestsrc is-live=true pattern=ball ! video/x-raw,format=I420,width=1280,height=720,framerate=30/1 ! x264enc tune=zerolatency speed-preset=ultrafast key-int-max=60 bitrate=1600 ! video/x-h264,profile=constrained-baseline,stream-format=byte-stream,alignment=au ! queue ! sender. audiotestsrc is-live=true wave=silence ! audioconvert ! audioresample ! audio/x-raw,channels=1,rate=48000 ! opusenc ! queue ! sender.')
    e=p.get_by_name('sender')
    e.set_property('stun-server',None)
    e.set_property('run-signalling-server',True)
    e.set_property('signalling-server-host',addr)
    e.set_property('signalling-server-port',port)
    e.get_property('signaller').set_property('uri',f'ws://{addr}:{port}')
    e.set_property('meta',Gst.Structure.from_string('meta,name=(string)reachymini')[0])
    e.set_property("video-caps",Gst.Caps.from_string("video/x-h264"))
    def ready(sink,peer,bin):
        w.configure_element(bin,addr)
    e.connect('consumer-added',ready)
    try:
        p.set_state(Gst.State.PLAYING)
        for i in range(40):
            time.sleep(.15)
            msg=p.get_bus().pop_filtered(Gst.MessageType.ERROR)
            if msg:raise RuntimeError(str(msg.parse_error()))
            try:
                if get_producer_list(addr,port):break
            except OSError:pass
        else:raise RuntimeError('no sender')
        yield port
    finally:p.set_state(Gst.State.NULL)

def exercise(outage, use_observer, disable_repair=False):
    import json, statistics, tempfile
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    import services
    from dashboard import Dashboard
    stop=threading.Event()
    closed=threading.Event()
    captured=[]
    labels=[]
    reviews=[]
    warnings=[]
    source_lost=threading.Event()
    start=time.monotonic()
    def elapsed():return round(time.monotonic()-start,3)
    def report(label):
        labels.append((elapsed(),label))
        print('EVENT',elapsed(),label,flush=True)
    class Media:
        @property
        def using_backup(self):
            return self.feed.using_backup

        def monitor_feed(self,log):
            self.feed=w.Feed(cam,log)
            if disable_repair:
                def offline():
                    raise OSError('Synthetic outage')
                self.feed.dial=offline
            return self
        def read(self):
            result=self.feed.read()
            if result:
                stamp,jpeg=result
                assert jpeg[:2]==b'\xff\xd8'
                captured.append((round(stamp-start,4),self.feed.using_backup))
            return result
        def close(self):
            self.feed.close()
            closed.set()

    def read_events(stream):
        for line in stream:
            event=json.loads(line)
            if event['kind']=='reviewed':
                stamps=event['frame_times']
                reviews.append([elapsed(),[round(k-base,3) for k in stamps]])
            if event['kind']=='review_error':
                warnings.append(elapsed())
            yield line

    def blocked(pad,info):
        return Gst.PadProbeReturn.DROP if source_lost.is_set() else Gst.PadProbeReturn.OK
    def wait(t):
        if stop.wait(max(0,start+t-time.monotonic())):
            raise RuntimeError('Session terminated while video was interrupted')

    def fake_events():
        stop.wait(130)
        yield from []
    services.report=report
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        if use_observer:
            sock,events=stack.enter_context(services.observer(tmp))
            incoming=read_events(events)
        else:
            sock,incoming=MagicMock(),fake_events()
        port=stack.enter_context(producer())
        cam=w.open_call(addr,port,ReachyMiniWirelessCamSpecs(),'ERROR','')
        cam.daemon_url=''
        try:
            for i in range(130):
                if cam.read() is not None:break
                time.sleep(.05)
            else:raise AssertionError('No WebRTC frames')
            pad=w.source_pad(cam)
            probe=pad.add_probe(Gst.PadProbeType.BUFFER,blocked)
            dash=Dashboard()
            synthetic=MagicMock()
            synthetic._asyncio_loop=None
            start=time.monotonic()
            base=time.time()
            services.monitor(SimpleNamespace(media=Media()),synthetic,sock,incoming,stop,dash,None)
            loss=9 if use_observer else 3
            wait(loss)
            source_lost.set()
            wait(loss+outage)
            assert cam._appsink_audio.try_pull_sample(200*Gst.MSECOND) is not None
            source_lost.clear()
            wait(loss+outage+10)
            health=dash.camera_health.snapshot()
            stop.set()
            assert closed.wait(4)
            pad.remove_probe(probe)
            spans=[b[0]-a[0] for a,b in zip(captured,captured[1:])]
            runtimes=[b[0]-a[0] for a,b in zip(reviews,reviews[1:])]
            batches=[max((b-a for a,b in zip(s,s[1:])),default=0) for _,s in reviews]
            backup=sum(1 for t,b in captured if b and loss<t<loss+outage)
            print('RESULT',json.dumps(dict(outage=outage,frames=len(captured),backup=backup,
                  max_frame_gap=round(max(spans),3),median_frame_gap=round(statistics.median(spans),3),
                  reviews=len(reviews),max_review_gap=round(max(runtimes,default=0),3),
                  max_within_batch=round(max(batches,default=0),3),health=health,review_errors=warnings)),flush=True)
            print('REVIEW_TIMES',json.dumps(reviews),flush=True)
            assert not warnings and spans and captured[-1][1] is False
            if not disable_repair:
                assert backup and max(spans)<4,spans
                assert sum(k=='VIDEO_RECONNECTING' for _,k in labels)==1
            else:
                assert not backup and max(spans)>outage-.6
            if use_observer:
                assert len(reviews)>4 and max(batches)<2.001
                assert health['state']=='live' and not health['backup']
        finally:
            stop.set()
            cam.close()
            cam.cleanup()

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--observer',action='store_true')
    parser.add_argument('--unavailable',action='store_true')
    parser.add_argument('--seconds',type=int,default=19)
    args=parser.parse_args()
    try:
        exercise(args.seconds,args.observer,args.unavailable)
    finally:
        loop.quit()
