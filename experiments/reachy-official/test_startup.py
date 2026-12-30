"""Exercise the login/rollback code with a tiny release. Never change a real LaunchAgent."""
from pathlib import Path
import hashlib,io,json,os,plistlib,subprocess,sys,tarfile,tempfile,unittest
from activate import RECEIVER


class SwitchTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name).resolve()
        self.original=self.home/'Library/Application Support/Ziggy'
        self.agent=self.home/'Library/LaunchAgents/local.ziggy.hands-free.plist'
        self.agent.parent.mkdir(parents=True)
        (self.original/'vlm/data').mkdir(parents=True)
        (self.original/'installed').touch()
        for name in ('care-profile.json','companion.json'):
            (self.original/'vlm/data'/name).write_text('unchanged')
        self.job=dict(Label='local.ziggy.hands-free',KeepAlive=True,RunAtLoad=True,
                      ProgramArguments=[str(self.original/'vlm/.venv/bin/python'),'-B','-s',str(self.original/'hands_free/start.py')])
        self.base=plistlib.dumps(self.job)
        self.agent.write_bytes(self.base)
        self.version='01234567890123'

    def package(self,program=b'program',corrupt=False):
        items={'vlm/.venv/bin/python':b'example','official/run.py':program}
        hashes={name:hashlib.sha256(blob).hexdigest() for name,blob in items.items()}
        self.version=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()[:14]
        items['official/login.json']=json.dumps(dict(version=self.version,files=hashes)).encode()
        if corrupt:
            items['official/run.py']=b'corrupt'
        out=io.BytesIO()
        with tarfile.open(fileobj=out,mode='w') as archive:
            for name,blob in items.items():
                item=tarfile.TarInfo(name)
                item.size=len(blob)
                item.mode=0o700
                archive.addfile(item,io.BytesIO(blob))
        return out.getvalue()

    def call(self,action,data=b'',ok=True):
        proc=subprocess.run([sys.executable,'-IB','-c',RECEIVER,action,self.version,self.home],
                            input=data,capture_output=True)
        self.assertEqual(proc.returncode==0,ok,proc.stderr[-520:])
        return proc.stdout

    def test_login_restore(self):
        self.assertIn(b'REACHY_LOGIN_READY',self.call('enable', self.package()))
        new=plistlib.loads(self.agent.read_bytes())
        self.assertTrue(new['RunAtLoad'] and new['KeepAlive'])
        self.assertEqual(new['ProgramArguments'][-1],'--login')
        self.assertIn(b'Reachy local',self.call('status'))
        self.call('enable',self.package())
        self.call('restore')
        self.assertEqual(self.agent.read_bytes(),self.base)
        self.assertEqual((self.original/'vlm/data/care-profile.json').read_text(),'unchanged')

    def test_update_uses_clean_runtime_and_keeps_both_backups(self):
        self.call('enable',self.package())
        previous=self.agent.read_bytes()
        old=Path(plistlib.loads(self.agent.read_bytes())['WorkingDirectory'])
        (old/'vlm/private-runtime-marker').write_text('installed')
        self.assertIn(b'REACHY_LOGIN_READY',self.call('update',self.package(b'replacement')))
        current=Path(plistlib.loads(self.agent.read_bytes())['WorkingDirectory'])
        self.assertEqual(current.name,self.version)
        self.assertFalse((current/'vlm/private-runtime-marker').exists())
        self.assertEqual((old/'vlm/private-runtime-marker').read_text(),'installed')
        self.assertEqual((current/'official/run.py').read_bytes(),b'replacement')
        self.assertEqual((old/'official/run.py').read_bytes(),b'program')
        self.assertEqual((old.parent/('startup-before-'+self.version+'.plist')).read_bytes(),previous)
        self.assertEqual((self.original/'vlm/data/care-profile.json').read_text(),'unchanged')
        self.assertEqual((self.original/'vlm/data/companion.json').read_text(),'unchanged')
        self.call('restore')
        self.assertEqual(self.agent.read_bytes(),self.base)

    def test_damaged_update_never_selects_or_caches_the_bad_release(self):
        self.call('enable',self.package())
        previous=self.agent.read_bytes()
        old=Path(plistlib.loads(previous)['WorkingDirectory'])
        self.call('update',self.package(b'next',corrupt=True),ok=False)
        self.assertEqual(self.agent.read_bytes(),previous)
        self.assertFalse((old.parent/self.version).exists())

    def test_login_payload_pins_trial_models_and_includes_voice_reminders(self):
        import bundle
        files,settings,_,manifest=bundle.payload()
        self.assertEqual(json.loads(settings['official/.runtime/model-choice.json']),
                         dict(vision='gemma12',conversation='gemma12',recognizer='whisper'))
        self.assertEqual(set(manifest['files']),set(files)|set(settings))
        for name in ('official/onboard.py','official/front_clearance.py','official/voice_commands.py',
                     'official/reminder_changes.py','official/speech_options.py','vlm/care_profile.py',
                     'vlm/reminder_schedule.py','vlm/app.py','vlm/cosmos_safety.py','vlm/asr-model.json'):
            self.assertIn(name,files)
        self.assertFalse(any('/data/' in name or 'voice-rest' in name for name in manifest['files']))

    def test_install_commands_ship_the_onboard_controller(self):
        from unittest.mock import patch
        import activate
        (self.home/self.version).mkdir()
        with patch('bundle.KIT',self.home), patch.object(activate.pwd,'getpwnam') as account:
            account.return_value.pw_dir='/Users/ziggy'
            full=activate.command('enable',self.version)
            update=activate.command('update',self.version)
        self.assertIn('official vlm |',full)
        self.assertIn('official vlm |',update)
        for private in ('care-profile.json','gemini-config.json','vlm/data/', 'yunet'):
            self.assertNotIn(private,update)

    def test_failed_transfer_preserves_login(self):
        self.call('enable',b'incomplete',False)
        self.assertEqual(self.agent.read_bytes(),self.base)

    def test_unrecognized_job_is_preserved(self):
        self.job['ProgramArguments'][-1]='different'
        self.agent.write_bytes(plistlib.dumps(self.job))
        self.call('enable',self.package(),False)
        self.assertEqual(self.agent.read_bytes(),plistlib.dumps(self.job))

class HandoffTest(unittest.TestCase):
    def test_manual_session_waits_for_phone_to_release_the_robot(self):
        from unittest.mock import patch
        import run
        with (tempfile.TemporaryDirectory() as d,
              patch.object(run, 'LOCAL', Path(d)),
              patch.object(run, 'run', side_effect=[run.DeviceInUse('test'), None]) as start,
              patch.object(run, 'robot_available', side_effect=[False,True]) as ready,
              patch.object(run, 'stop') as stop, patch.object(run, 'mark'),
              patch.object(run.signal, 'signal'), patch.object(sys, 'argv', ['run.py'])):
            stop.wait.return_value=False
            stop.is_set.return_value=False
            run.main()
            self.assertEqual(start.call_count,2)
            self.assertEqual(ready.call_count,2)

    def test_short_phone_handoff_keeps_mic_and_video_preferences(self):
        from unittest.mock import patch
        import run
        action=dict(kind='handoff', muted=True, paused=True)
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(run, 'LOCAL', Path(folder)), patch.dict(run.os.environ),
              patch.object(run, 'run', side_effect=[action, None]) as start,
              patch.object(run, 'robot_available',side_effect=[False,True]) as ready,
              patch.object(run,'mark'), patch.object(run,'stop') as stop,
              patch.object(run.signal,'signal'), patch.object(sys,'argv',['run.py'])):
            stop.wait.return_value=stop.is_set.return_value=False
            run.main()
            self.assertEqual(start.call_count,2)
            self.assertEqual(ready.call_count,2)
            self.assertEqual(run.os.environ['NATIVE_ZIGGY_PAUSED'],'1')
            self.assertEqual(run.os.environ['NATIVE_ZIGGY_START_MUTED'],'1')

    def test_stop_during_phone_use_does_not_reacquire_the_robot(self):
        from unittest.mock import patch
        import run
        with (tempfile.TemporaryDirectory() as d,
              patch.object(run, 'LOCAL', Path(d)),
              patch.object(run, 'run', side_effect=run.DeviceInUse('test')) as start,
              patch.object(run, 'robot_available') as ready,
              patch.object(run, 'stop') as stop, patch.object(run, 'mark'),
              patch.object(run.signal, 'signal'), patch.object(sys, 'argv', ['run.py'])):
            stop.wait.return_value=True
            stop.is_set.side_effect=[False, True]
            run.main()
            start.assert_called_once()
            ready.assert_not_called()


if __name__=='__main__':unittest.main()
