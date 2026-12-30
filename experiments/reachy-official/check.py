"""Exercise the official Reachy conversation handler with silent, synthesized test input."""
import sys,asyncio,os,logging,shutil,time,hashlib,wave
from unittest.mock import MagicMock
from pathlib import Path
import numpy as np
from huggingface_hub import cached_assets_path
from reachy_mini_conversation_app.audio.local_vad import _MODEL_REVISION,_MODEL_FILES
from reachy_mini_conversation_app.config import get_hf_connection_selection, set_instance_path
from reachy_mini_conversation_app.huggingface_realtime import HuggingFaceRealtimeHandler
from reachy_mini_conversation_app.tools.core_tools import ToolDependencies
import tempfile
logging.basicConfig(level=logging.WARNING)
from client import configure
async def run(folder):
    configure(folder, Path(sys.argv[1]))
    assert get_hf_connection_selection().mode=='local'
    bot=HuggingFaceRealtimeHandler(ToolDependencies(reachy_mini=MagicMock(),movement_manager=MagicMock(), instance_path=folder),instance_path=folder)
    runner=asyncio.create_task(bot.start_up())
    async def listen(label):
        output=[]
        audio=0; peak=0; last=None; start=time.monotonic()
        while time.monotonic()-start<38:
            if runner.done():
                await runner
                break
            try:
                item=await asyncio.wait_for(bot.output_queue.get(),.35)
            except asyncio.TimeoutError:
                if audio and time.monotonic()-last>1.5 and bot._response_done_event.is_set():
                    break
                continue
            if isinstance(item,tuple):
                rate,samples=item
                output.append(samples.astype('<i2',copy=False).tobytes())
                if not audio:print('FIRST_AUDIO',round(time.monotonic()-start,2),flush=True)
                last=time.monotonic();audio+=samples.size/rate;peak=max(peak,float(np.abs(samples).max()))
            else: print('TEST_MESSAGE',str(item.args)[:320],flush=True)
        print("AUDIO",round(audio,2),"peak",peak,flush=True)
        assert audio>.25 and peak>0
        if directory:=os.environ.get('ZIGGY_LAB_AUDIO'):
            with wave.open(str(Path(directory)/(label+'.wav')),'wb') as wav:
                wav.setparams((1,2,rate,0,'NONE','NONE'))
                wav.writeframes(b''.join(output))
    try:
        await listen('startup')
        for filename in sys.argv[2:]:
            with wave.open(filename,'rb') as f:
                assert f.getframerate()==16000 and f.getnchannels()==1 and f.getsampwidth()==2
                chunks=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2')
            data=np.pad(chunks,(4800,24000))
            for p in range(0,len(data)-511,512):
                await bot.receive((16000,data[p:p+512].reshape(1,-1)))
                await asyncio.sleep(.032)
            await listen(Path(filename).stem)
        print("TRIAL_OK",flush=True)
    finally:
        runner.cancel()
        await asyncio.gather(runner,return_exceptions=True)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d: asyncio.run(run(d))
