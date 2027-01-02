import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import run as launcher
from run import verify_gateway


class LauncherTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for name in ('db.sqlite3', '.journal-password', '.django-secret-key'):
            (root / name).touch()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(root)))
        self.enterContext(patch.object(launcher, 'WEB', root))
        self.enterContext(patch.object(launcher, 'ROOT', root / 'Journal'))
        (root / 'Школа' / 'Рабочие программы').mkdir(parents=True)
        self.open_url = self.enterContext(patch('run.os.startfile', create=True))
        self.command = self.enterContext(patch('run.command'))
        self.reader = self.enterContext(patch('run.subprocess.Popen'))
        self.spawn = self.enterContext(patch('run.subprocess.run'))
        self.connection = self.enterContext(patch('run.http.client.HTTPConnection')).return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = 'local-v1'
        self.response.read.return_value = launcher.READY

    @patch('run.launch', side_effect=[RuntimeError('startup failed'), None])
    def test_error_does_not_block_retry(self, launch):
        with self.assertRaisesRegex(RuntimeError, 'startup failed'):
            launcher.launch_once()
        launcher.launch_once()
        self.assertEqual(launch.call_count, 2)

    def test_dev_refuses_tunnel(self):
        self.command.return_value = 'dev'
        with self.assertRaisesRegex(RuntimeError, 'main'):
            launcher.tunnel(None)
        self.spawn.assert_not_called()

    @patch('run.build', return_value='image')
    def test_main_local_uses_readonly_programs_without_gateway(self, build):
        self.command.side_effect = ['main', '', '', 'id']
        launcher.start_local()
        build.assert_called_once_with('main')
        args = self.command.call_args.args
        self.assertIn('JOURNAL_MODE=dev', args)
        self.assertIn('JOURNAL_SCANNER=1', args)
        self.assertIn('127.0.0.1:80:80', args)
        self.assertNotIn('127.0.0.1:8088:8088', args)
        self.assertTrue(any(arg.endswith('target=/programs,readonly') for arg in args))

    def test_dirty_main_refuses_local_launch(self):
        self.command.side_effect = ['main', 'main', ' M run.py']
        with self.assertRaisesRegex(RuntimeError, 'чистая'):
            launcher.launch()
        self.open_url.assert_not_called()

    def test_dirty_main_refuses_tunnel(self):
        self.command.side_effect = ['main', ' M run.py']
        with self.assertRaisesRegex(RuntimeError, 'чистая'):
            launcher.tunnel(None)
        self.spawn.assert_not_called()

    def test_slow_server(self):
        self.connection.request.side_effect = TimeoutError()
        with self.assertRaisesRegex(RuntimeError, 'не ответил'):
            launcher.check_http(80)
        self.connection.close.assert_called_once()

    @patch('run.build', return_value='image')
    def test_start_then_reuse(self, build):
        self.command.side_effect = ['dev', '', '', 'id', 'dev', '', 'id', 'image true dev']
        launcher.launch()
        self.assertIn('interface.desktop_reader', self.reader.call_args.args[0])
        launch = self.command.call_args.args
        self.assertIn('127.0.0.1:80:80', launch)
        self.assertIn('127.0.0.1:8000:8001', launch)
        self.assertNotIn('127.0.0.1:8088:8088', launch)
        self.assertTrue(any(arg.endswith('target=/programs,readonly') for arg in launch))
        launcher.launch()
        self.assertEqual(self.open_url.call_args_list, [call(launcher.URL)] * 2)
        self.assertEqual(sum(c.args[:2] == ('docker', 'run') for c in self.command.call_args_list), 1)

    @patch('run.build', return_value='image')
    @patch('run.verify_gateway')
    def test_main_only_binds_gateway(self, verify, build):
        self.command.side_effect = ['', '', 'id']
        launcher.start_services('main')
        self.reader.assert_not_called()
        args = self.command.call_args.args
        self.assertIn('JOURNAL_SCANNER=1', args)
        self.assertIn('JOURNAL_PAPER_DIR=/scans', args)
        self.assertTrue(any(arg.endswith('target=/scans') for arg in args))
        self.assertTrue(any(arg.endswith('target=/programs,readonly') for arg in args))
        self.assertEqual([x for x in args if x.startswith('127.')], ['127.0.0.1:8088:8088'])
        verify.assert_called_once()

    def test_password_required_before_starting_services(self):
        (launcher.WEB / '.journal-password').unlink()
        with self.assertRaisesRegex(RuntimeError, 'пароль'):
            launcher.launch()
        self.command.assert_not_called()
        self.open_url.assert_not_called()

    def test_stop_only_project_containers(self):
        self.command.return_value = ''
        launcher.stop()
        for args in self.command.call_args_list:
            self.assertEqual(args.args[:2], ('docker', 'ps'))
            self.assertIn('label=' + launcher.OWNER, args.args)

    @patch('run.start_services', return_value='verified')
    @patch('run.verify_gateway')
    @patch('run.require_branch')
    def test_tunnel_pinned_to_verified_container(self, branch, verify, start):
        with patch.dict(os.environ, LOCALAPPDATA=str(launcher.WEB)):
            (launcher.WEB / 'ngrok').mkdir()
            (launcher.WEB / 'ngrok/ngrok.yml').touch()
            verify.side_effect = RuntimeError('blocked')
            with self.assertRaisesRegex(RuntimeError, 'blocked'):
                launcher.tunnel(None)
            self.spawn.assert_not_called()
            verify.side_effect = None
            launcher.tunnel('test.ngrok-free.dev')
            start.assert_called_with('main')
            args = self.spawn.call_args.args[0]
            self.assertIn('container:verified', args)
            self.assertIn('--inspect=false', args)
            self.assertIn('127.0.0.1:8088', args)
            self.assertIn('--url=https://test.ngrok-free.dev', args)
            self.assertTrue(any(x.endswith(',readonly') for x in args))

    def test_error_status_skips_body(self):
        self.response.status = 502
        with self.assertRaisesRegex(RuntimeError, '80'):
            launcher.check_http(80)
        self.response.read.assert_not_called()
        self.connection.close.assert_called_once()

    @patch('run.time.monotonic', side_effect=[0, 60])
    @patch('run.build', return_value='image')
    def test_wrong_proxy_does_not_open_browser(self, build, clock):
        self.command.side_effect = ['dev', '', '', 'id']
        self.response.getheader.return_value = None
        with self.assertRaisesRegex(RuntimeError, 'не готов'):
            launcher.launch()
        self.open_url.assert_not_called()

    @patch('run.time.sleep')
    def test_wait_for_startup(self, sleep):
        self.connection.request.side_effect = [ConnectionRefusedError(), None]
        launcher.wait_ready('dev')
        sleep.assert_called_once()

    @staticmethod
    def gateway_response(status):
        response = Mock(status=status)
        response.getheader.return_value = 'public-v1'
        response.read.return_value = launcher.READY
        return response

    def test_gateway_checks_https_and_anonymous_access(self):
        self.connection.getresponse.side_effect = [self.gateway_response(s) for s in (403, 200, 401, 401, 401, 401, 404)]
        verify_gateway()
        self.assertEqual(self.connection.request.call_count, 7)
        self.assertEqual(self.connection.close.call_count, 7)

    def test_gateway_refuses_unprotected_api(self):
        self.connection.getresponse.side_effect = [self.gateway_response(s) for s in (403, 200, 200)]
        with self.assertRaisesRegex(RuntimeError, '401'):
            verify_gateway()

    def test_gateway_rejects_foreign_proxy(self):
        self.response.status = 403
        with self.assertRaisesRegex(RuntimeError, '8088'):
            verify_gateway()
        self.connection.request.assert_called_once()

    def test_gateway_refuses_plain_http(self):
        self.connection.getresponse.return_value = self.gateway_response(200)
        with self.assertRaisesRegex(RuntimeError, '403'):
            verify_gateway()
        self.connection.request.assert_called_once()
