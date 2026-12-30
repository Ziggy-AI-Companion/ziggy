"""Check the moved runtime in a private temporary profile without contacting Reachy."""
import os
import subprocess
import tempfile
from run import HERE,VLM,commands,options

def check():
    if (HERE/'login.json').is_file():
        import session_controls as controls
        selected=controls.saved()
        if selected!={'vision':'gemma12','conversation':'gemma12','recognizer':'whisper'}:
            raise RuntimeError("Unexpected V3 login models")
        os.environ.update({'ZIGGY_'+role.upper():choice for role,choice in selected.items()})
        if not (VLM/'reminder_schedule.py').is_file():
            raise RuntimeError("Missing reminder scheduler")
    from wake_recovery import helper
    helper()
    from medication import guard
    if not guard('What medication can I take?'):
        raise RuntimeError("Medication guard missing")
    from dashboard import page
    from services import notice_samples
    if len(notice_samples("Ready.",'en_US')) < 1600:
        raise RuntimeError("Missing local voice")
    if 'id="conversation"' not in page():
        raise RuntimeError("Missing Native Ziggy dashboard")
    server,client=commands()
    if (HERE/'login.json').is_file() and 'mlx-audio-whisper' not in server:
        raise RuntimeError('Speech selection did not reach launcher')
    with tempfile.TemporaryDirectory() as folder:
        env=options()
        env['ZIGGY_DATA_DIR']=folder
        checks=[
            (client+['--preflight'],HERE),
            ([client[0],'-Bs','-c','from wired_video import Gst, configure_element; Gst.init(None); assert all(Gst.ElementFactory.find(p) for p in ("webrtcsrc","appsink","opusenc","jpegenc","videoconvert","rtph264depay")); assert configure_element(Gst.ElementFactory.make("webrtcbin"),"127.0.0.1")'],HERE),
            ([server[0],'-Bs','-c','import home_actions,local_voice,speech_to_speech,mlx.core as mx,mlx_vlm.models.gemma4_unified,mlx_audio,nltk,gemma_stream,local_questions,intent_router,page_reader; import speech_options,session_controls; speech_options.install(); from speech_to_speech.STT.mlx_audio_whisper_handler import MLXAudioWhisperSTTHandler as W; W.__new__(W).setup(model_name=session_controls.whisper_path()); assert mx.metal.is_available(); nltk.data.find("tokenizers/punkt_tab");nltk.data.find("taggers/averaged_perceptron_tagger_eng")'],HERE),
            ([VLM/'.venv/bin/python','-Bs','-c','import app,rest_continuity,document_reading; document_reading.executable(); assert app.locally_ready(app.MODEL_SPECS["gemma12"]); assert app.immediate_safety_verdict("I am okay")=="okay"'],VLM)]
        for cmd,cwd in checks:
            subprocess.run(cmd,cwd=cwd,env=env,check=True,timeout=230)
    print('PACKAGE_READY',flush=True)

if __name__=='__main__':
    check()
