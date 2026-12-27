import unittest
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import launch_journal as launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        index = root / 'index.html'
        index.write_text('<html>journal</html>', encoding='utf8')
        (root / 'db.sqlite3').touch()
        self.enterContext(patch.object(launcher, 'INDEX', index))
        self.enterContext(patch.object(launcher, 'WEB', root))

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
        with patch('launch_journal.http.client.HTTPConnection') as connection:
            self.assertFalse(launcher.ready(port, '/'))
            connection.assert_not_called()

    @patch('launch_journal.port_free', return_value=False)
    @patch('launch_journal.http.client.HTTPConnection')
    def test_slow_server(self, connection, free):
        connection.return_value.request.side_effect = TimeoutError()
        with self.assertRaisesRegex(RuntimeError, 'не ответил'):
            launcher.ready(8000, launcher.API)

    @patch('launch_journal.os.startfile')
    @patch('launch_journal.subprocess.Popen')
    @patch('launch_journal.ready')
    def test_start_then_reuse(self, ready, spawn, open_url):
        ready.side_effect = [False, True, False, True, True, True, True, True]
        launcher.launch()
        launcher.launch()
        self.assertEqual(spawn.call_count, 2)
        self.assertEqual([call.kwargs['cwd'] for call in spawn.call_args_list], [launcher.WEB, launcher.PROXY])
        self.assertEqual(open_url.call_count, 2)
        open_url.assert_called_with('http://127.0.0.1/')

    @patch('launch_journal.os.startfile')
    @patch('launch_journal.subprocess.Popen')
    @patch('launch_journal.port_free', return_value=False)
    @patch('launch_journal.http.client.HTTPConnection')
    def test_occupied_port(self, connection, free, spawn, open_url):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'<html>other service</html>'
        with self.assertRaisesRegex(RuntimeError, '8000'):
            launcher.launch()
        spawn.assert_not_called()
        open_url.assert_not_called()
