"""Hardware-free policy, installer, and health tests for the dedicated login."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, mock
import json
import plistlib
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import companion_service as service
import install
import enroll


class HealthTests(TestCase):
    def setUp(self):
        self.device = dict(monitoring=True, head=True, video=True, audio=True,
                           listen=True, fault=False, delivery=False)
        self.safety = dict(enabled=True, health='active', last_review=99)

    def state(self, **kwargs):
        return service.running_state({**self.device, **kwargs}, self.safety, 100)

    def test_full_path(self):
        self.assertEqual(self.state(), 'ready')
        self.assertEqual(self.state(audio=False), 'microphone')
        self.assertEqual(self.state(video=False), 'camera')
        self.assertEqual(self.state(head=False), 'camera')
        self.assertEqual(self.state(monitoring=False), 'camera')
        self.assertEqual(self.state(delivery=True), 'speaker')

    def test_mic_preference(self):
        self.assertEqual(self.state(listen=False, audio=False), 'ready')

    def test_stale_or_unreviewed_is_not_ready(self):
        self.assertEqual(self.state(fault=True), 'review')
        for issue in [dict(enabled=False),dict(health='view uncertain'),
                      dict(health='video review delayed'),dict(last_review=None),dict(last_review=84)]:
            with self.subTest(issue=issue), mock.patch.dict(self.safety, issue):
                self.assertEqual(self.state(), 'review')

    def test_pause_survives_a_crash(self):
        with tempfile.TemporaryDirectory() as temp:
            new = lambda: service.Supervisor(None,temp,8767)
            first = new()
            self.assertFalse(first.paused)
            first.set_pause(True)
            first.set_pause(True)
            self.assertTrue(new().paused)
            new().set_pause(False)
            self.assertFalse(new().paused)


class InstallerTests(TestCase):
    def test_no_account_path_injection(self):
        for value in ('root/../user','-H','admin; id',''):
            with self.assertRaises(ValueError):
                install.standard_account(value)

    def test_requires_separate_standard_user(self):
        u=SimpleNamespace(pw_name='ziggy',pw_dir='/Users/ziggy',pw_uid=503)
        with mock.patch.object(install.pwd,'getpwnam',return_value=u), \
             mock.patch.object(install.subprocess,'check_output',return_value='staff') as groups, \
             mock.patch.object(install.os,'getuid',return_value=502) as uid:
            self.assertIs(install.standard_account('ziggy'),u)
            groups.return_value='staff admin'
            with self.assertRaises(ValueError):
                install.standard_account('ziggy')
            groups.return_value='staff'
            uid.return_value=503
            with self.assertRaises(ValueError):
                install.standard_account('ziggy')

    def test_opt_in_is_separate_from_cloud(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            self.assertEqual(install.settings(d,False,False),{})
            (d/'care-profile.json').write_text(json.dumps({'profile':{'name':'Example'},'deliveries':{'old':True}}))
            (d/'companion.json').write_text(json.dumps({'preferences':{},'notes':{'old':True}}))
            (d/'gemini-config.json').write_text(json.dumps({'enabled':True,'api_key':'dummy','paid_usage_authorized':False}))
            (d/'gemini-usage.json').write_text(json.dumps({'count':10}))
            self.assertEqual(install.settings(d,True,False),{
                'care-profile.json': {'profile':{'name':'Example'},'deliveries':{}},
                'companion.json': {'preferences':{},'notes':{}}})
            self.assertEqual(set(install.settings(d,False,True)),{'gemini-config.json','gemini-usage.json'})

    def test_agent_is_private_retrying_and_scoped_to_login(self):
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp).resolve()
            dest=home/'Library/Application Support/Ziggy'
            (dest/'vlm').mkdir(parents=True)
            enroll.register(dest,home)
            target=home/'Library/LaunchAgents'/(enroll.LABEL+'.plist')
            cfg=plistlib.loads(target.read_bytes())
            self.assertTrue(cfg['KeepAlive'] and cfg['RunAtLoad'])
            self.assertEqual(cfg['LimitLoadToSessionType'],'Aqua')
            self.assertEqual(target.stat().st_mode & 0o777,0o600)
            self.assertEqual(cfg['ProgramArguments'][0],str(dest/'vlm/.venv/bin/python'))
            self.assertNotIn('Password',cfg)
            with self.assertRaises(FileExistsError):
                enroll.register(dest,home)
            with self.assertRaises(ValueError):
                enroll.register(home,home)
