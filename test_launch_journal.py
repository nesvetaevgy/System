import unittest
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import call, patch

import launch_journal as launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        index = root / 'index.html'
        index.write_text('<html>journal</html>', encoding='utf8')
        (root / 'db.sqlite3').touch()
        self.enterContext(patch.object(launcher, 'INDEX', index))
        self.enterContext(patch.object(launcher, 'WEB', root))
        self.spawn = self.enterContext(patch('launch_journal.subprocess.Popen'))
        self.spawn.return_value.poll.return_value = None
        self.open_url = self.enterContext(patch('launch_journal.os.startfile'))
        self.connection = self.enterContext(patch('launch_journal.http.client.HTTPConnection')).return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200

    @patch('launch_journal.launch', side_effect=[RuntimeError('startup failed'), None])
    def test_error_does_not_block_retry(self, launch):
        with self.assertRaisesRegex(RuntimeError, 'startup failed'):
            launcher.launch_once()
        launcher.launch_once()
        self.assertEqual(launch.call_count, 2)

    def test_real_windows_port(self):
        with socket.socket() as listener:
            listener.bind((launcher.HOST, 0))
            listener.listen()
            port = listener.getsockname()[1]
            self.assertFalse(launcher.port_free(port))
        self.assertFalse(launcher.ready(port, '/'))
        self.connection.request.assert_not_called()

    def test_slow_server(self):
        self.connection.request.side_effect = TimeoutError()
        with self.assertRaisesRegex(RuntimeError, 'не ответил'):
            launcher.check_http(8000, launcher.API)
        self.connection.close.assert_called_once()

    @patch('launch_journal.time.sleep')
    @patch('launch_journal.port_free')
    def test_start_then_reuse(self, free, sleep):
        api = b'{"ok":true,"result":[]}'
        index = launcher.INDEX.read_bytes()
        self.response.read.side_effect = [api, index, api] * 2
        # Django responds immediately after spawning, nginx after the first pause.
        free.side_effect = [True, False, True, True, False]
        launcher.launch()
        sleep.assert_called_once_with(0.05)
        self.assertEqual([item.kwargs['cwd'] for item in self.spawn.call_args_list],
                         [launcher.WEB, launcher.PROXY])
        free.reset_mock()
        free.side_effect = None
        free.return_value = False
        launcher.launch()
        self.assertEqual(free.call_args_list, [call(8000), call(80)])
        self.assertEqual(self.spawn.call_count, 2)
        self.assertEqual(self.open_url.call_args_list, [call(launcher.URL)] * 2)
        self.assertEqual(self.connection.request.call_args_list, [
            call('GET', launcher.API), call('GET', '/'), call('GET', launcher.API),
        ] * 2)

    @patch('launch_journal.port_free', return_value=False)
    def test_occupied_port(self, free):
        for body in [b'<html>other service</html>', b'{"ok":true,"result":{}}',
                     b'{"ok":true,"result":[]}'.ljust(launcher.MAX_RESPONSE_SIZE + 1)]:
            with self.subTest(size=len(body)):
                self.response.read.return_value = body
                with self.assertRaisesRegex(RuntimeError, '8000'):
                    launcher.launch()
                self.spawn.assert_not_called()
                self.open_url.assert_not_called()

    def test_error_status_skips_body(self):
        self.response.status = 502
        with self.assertRaisesRegex(RuntimeError, '80'):
            launcher.check_http(80, launcher.API)
        self.response.read.assert_not_called()
        self.connection.close.assert_called_once()

    @patch('launch_journal.port_free', return_value=False)
    def test_proxy_disappears(self, free):
        self.response.read.side_effect = [b'{"ok":true,"result":[]}', launcher.INDEX.read_bytes()]
        self.connection.request.side_effect = [None, None, ConnectionRefusedError()]
        with self.assertRaisesRegex(RuntimeError, 'через nginx'):
            launcher.launch()
        self.spawn.assert_not_called()
        self.open_url.assert_not_called()

    @patch('launch_journal.time.sleep')
    @patch('launch_journal.port_free', return_value=True)
    def test_failed_process_stops_polling(self, free, sleep):
        self.spawn.return_value.poll.return_value = 1
        with self.assertRaisesRegex(RuntimeError, 'python.exe'):
            launcher.launch()
        sleep.assert_not_called()
        self.spawn.assert_called_once()
        self.open_url.assert_not_called()

    @patch('launch_journal.time.monotonic', side_effect=[0, 0, 1, 2, 3, 4, 30])
    @patch('launch_journal.time.sleep')
    @patch('launch_journal.port_free', return_value=True)
    def test_startup_timeout(self, free, sleep, clock):
        with self.assertRaisesRegex(RuntimeError, '8000'):
            launcher.launch()
        self.assertEqual(sleep.call_args_list, [call(t) for t in (0.05, 0.1, 0.2, 0.25, 0.25)])
        self.spawn.assert_called_once()
        self.open_url.assert_not_called()
