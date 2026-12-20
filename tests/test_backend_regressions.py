"""Backend regressions: execute actual main.py only under patched system I/O."""
import http.server
import io
import json
import signal
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, mock_open, patch


ROOT = Path(__file__).resolve().parents[1]
if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != ROOT / 'venv':
    raise RuntimeError('Run with the existing project venv/bin/python only')

REAL_OPEN = open
REAL_TEMP_FILE = tempfile.NamedTemporaryFile
REAL_FSYNC = os.fsync
REAL_REPLACE = os.replace
REAL_UNLINK = os.unlink
REAL_LISTDIR = os.listdir


class BackendRegressions(unittest.TestCase):
    def setUp(self):
        # Read/compile source before patching. No copied application methods.
        source = ROOT / 'main.py'
        code = compile(source.read_text(encoding='utf-8'), str(source), 'exec')
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.events = []

        stack.enter_context(patch.dict(os.environ, {}, clear=True))

        def spawn(args, **kwargs):
            self.events.append('spawn')
            return self.process(12345, args)

        self.popen = stack.enter_context(patch('subprocess.Popen', side_effect=spawn))
        self.os_kill = stack.enter_context(patch(
            'os.kill', side_effect=lambda *args: self.events.append('term')))
        self.sleep = stack.enter_context(patch('time.sleep'))
        self.state_file = stack.enter_context(patch('builtins.open', mock_open()))
        self.temp_handle = mock_open()()
        self.temp_handle.name = '/virtual/.json_data-check.tmp'
        self.temp_handle.fileno.return_value = 123
        self.temp_file = stack.enter_context(patch('tempfile.NamedTemporaryFile', return_value=self.temp_handle))
        self.fsync = stack.enter_context(patch('os.fsync'))
        self.replace = stack.enter_context(patch('os.replace'))
        self.unlink = stack.enter_context(patch('os.unlink'))
        self.print = stack.enter_context(patch('builtins.print'))
        stack.enter_context(patch('os.listdir', return_value=[
            'check.glsl', 'check.jpg', 'check.mp4']))
        self.isfile = stack.enter_context(patch('os.path.isfile', return_value=True))
        self.isdir = stack.enter_context(patch('os.path.isdir', return_value=True))
        self.access = stack.enter_context(patch('os.access', return_value=True))
        self.server = stack.enter_context(patch('http.server.HTTPServer'))
        stack.enter_context(patch('socket.socket', side_effect=AssertionError(
            'Real network access is forbidden in this check')))
        self.ns = {'__name__': 'transparent_regression', '__file__': str(source)}
        exec(code, self.ns)
        self.server.return_value.serve_forever.assert_not_called()
        self.state_file.assert_not_called()
        self.player = self.ns['myTransparent']
        self.stop = stack.enter_context(patch.object(
            self.player, 'kill_process', wraps=self.player.kill_process))

    def process(self, pid=777, args=None, returncode=None):
        return SimpleNamespace(pid=pid, args=args, poll=Mock(return_value=returncode),
                               wait=Mock(side_effect=lambda **kwargs: self.events.append('wait') or 0))

    def get(self):
        handler = object.__new__(self.ns['RequestHandler'])
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.do_GET()
        return handler.send_response.call_args.args[0], json.loads(handler.wfile.getvalue())

    def post(self, body, headers=None):
        handler = object.__new__(self.ns['RequestHandler'])
        handler.headers = Message()
        for name, value in (headers if headers is not None else [
                ('Content-Length', str(len(body)))]):
            handler.headers[name] = value
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.close_connection = False
        handler.do_POST()
        handler.send_header.assert_called_once_with('Content-type', 'application/json')
        return (handler.send_response.call_args.args[0],
                json.loads(handler.wfile.getvalue()), handler)

    def request(self, payload):
        return self.post(json.dumps(payload, ensure_ascii=False).encode('utf-8'))

    def assert_no_effects(self):
        self.stop.assert_not_called()
        self.popen.assert_not_called()
        self.os_kill.assert_not_called()
        self.sleep.assert_not_called()
        self.state_file.assert_not_called()
        self.temp_file.assert_not_called()
        self.fsync.assert_not_called()
        self.replace.assert_not_called()
        self.unlink.assert_not_called()

    def test_playback_success_and_unchanged_arguments(self):
        cases = [
            ('shader', 'check.glsl', [self.ns['shader_exe'], self.ns['shader_dir'] + '/check.glsl']),
            ('image', 'check.jpg', ['sudo', 'fbi', '-T', '2', '-a', self.ns['image_dir'] + '/check.jpg']),
            ('video', 'check.mp4', ['cvlc', '--no-video-title-show', '--crop=5:4', '-L', self.ns['video_dir'] + '/check.mp4']),
            ('youtube', 'https://example.invalid/watch?v=check', ['cvlc', '--no-video-title-show', '--crop=5:4', '-L', '--preferred-resolution=720', '--network-caching=30000', 'https://example.invalid/watch?v=check']),
        ]
        for action, name, argv in cases:
            with self.subTest(action=action):
                self.player.running_process = None
                self.popen.reset_mock()
                self.state_file.reset_mock()
                self.temp_file.reset_mock()
                self.temp_handle.reset_mock()
                payload = {'action': action, 'name': name}
                code, result, _ = self.request(payload)
                self.assertEqual((code, result), (200, {'response': True}))
                self.popen.assert_called_once_with(argv, stdout=self.ns['DEVNULL'], stderr=self.ns['DEVNULL'])
                self.state_file.assert_not_called()
                self.temp_file.assert_called_once_with(
                    mode='w', encoding='utf-8', dir=os.getcwd(),
                    prefix='.json_data-', suffix='.tmp', delete=False)
                self.replace.assert_called_with(self.temp_handle.name, 'json_data.json')
                saved = ''.join(c.args[0] for c in self.temp_handle.write.call_args_list)
                self.assertEqual(json.loads(saved), payload)

    def test_all_empty_media_lists_are_successful(self):
        for name in ('shader', 'image', 'video', 'game'):
            with self.subTest(name=name), patch.dict(self.ns, {name + '_list': []}):
                code, result, _ = self.request({'action': 'get', 'name': name})
                self.assertEqual((code, result), (200, {'response': []}))
        self.assert_no_effects()

    def test_all_22_game_entries_keep_path_machine_and_automation(self):
        # Explicit expected association; duplicate CAT names retain first-match semantics.
        fixtures = [
            ('PRINCE/PRINCE.BAT', 'cga_mono', 0), ('CAT.EXE', 'cga_mono', 1),
            ('CAT.EXE', 'cga_mono', 1), ('ST1/SR.EXE', 'default', 3),
            ('ST2/SR.EXE', 'default', 4), ('ANOTHER/ANOTHER.EXE', 'default', 5),
            ('LND/LND.EXE', 'cga_mono', 6), ('VOLFIED/VOLFIED.EXE', 'cga_mono', 7),
            ('NC551/NC.EXE', 'cga_mono', 8), ('Nascar/nascar.exe', 'default', 9),
            ('NC551/NC.EXE', 'default', 10), ('UGH/UGH.EXE', 'default', 11),
            ('Stunts/STUNTS.COM', 'default', 12), ('DIGGER.EXE', 'default', 13),
            ('MortalKombat2/mk2.exe', 'default', 14), ('NeedForSpeed/nfs.bat', 'default', 15),
            ('PrinceOfPersia1.3/prince.exe ', 'default', 16),
            ('PrinceOfPersia2TheShadowAndTheFlame/prince.exe', 'default', 17),
            ('StuntCarRacer/car.exe', 'default', 18), ('SystemShock/sshock.exe', 'default', 19),
            ('TIM/TIM.EXE', 'default', 20), ('Vikings/vikings.exe', 'default', 21),
        ]
        self.assertEqual(len(self.ns['game_list']), 22)
        self.assertEqual(len(self.ns['command_list']), 22)
        original_commands = self.ns['command_list']
        # Distinct markers also detect wrong indices whose real commands are both empty.
        for commands in (original_commands, ['automation-%d' % i for i in range(22)]):
            with patch.dict(self.ns, {'command_list': commands}):
                for row, (name, fixture) in enumerate(zip(self.ns['game_list'], fixtures)):
                    path, machine, index = fixture
                    with self.subTest(row=row, markers=commands is not original_commands):
                        self.player.running_process = None
                        self.popen.reset_mock()
                        code, result, _ = self.request({'action': 'game', 'name': name})
                        self.assertEqual((code, result), (200, {'response': True}))
                        self.popen.assert_called_once_with([
                            self.ns['game_exe'], '-c', '"' + commands[index] + '"',
                            self.ns['game_dir'] + '/' + path, '--set', 'machine=' + machine,
                        ], stdout=self.ns['DEVNULL'], stderr=self.ns['DEVNULL'])

    def test_invalid_payloads_have_no_effects(self):
        payloads = [None, [], 'text', 1, True, {}, {'action': 'kill'}, {'name': ''},
                    {'action': [], 'name': ''}, {'action': True, 'name': ''},
                    {'action': 'unknown', 'name': ''}, {'action': 'get', 'name': 'unknown'},
                    {'action': 'youtube', 'name': ''}, {'action': 'youtube', 'name': ' \t\n'}]
        for action in ('shader', 'image', 'video', 'game'):
            payloads.append({'action': action, 'name': 'missing'})
        for action in ('get', 'shader', 'image', 'video', 'game', 'youtube', 'kill', 'shutdown'):
            for name in (None, 42, True, [], {}):
                payloads.append({'action': action, 'name': name})
        current = SimpleNamespace(pid=777)
        self.player.running_process = current
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertIs(self.player.evaluate(payload), False)
                code, result, handler = self.request(payload)
                self.assertEqual((code, result), (400, {'response': 'Error'}))
                self.assertTrue(handler.close_connection)
                self.assertIs(self.player.running_process, current)
                self.assert_no_effects()

    def test_bad_content_lengths_and_transfer_encoding(self):
        bad_headers = [[], [('Content-Length', '')], [('Content-Length', '-1')],
                       [('Content-Length', '+1')], [('Content-Length', '0')],
                       [('Content-Length', '1.5')], [('Content-Length', 'abc')],
                       [('Content-Length', '\u0661')], [('Content-Length', '1, 1')],
                       [('Content-Length', '1'), ('Content-Length', '2')],
                       [('Content-Length', '1'), ('Content-Length', '1')],
                       [('Content-Length', '1'), ('Transfer-Encoding', 'chunked')]]
        for headers in bad_headers:
            with self.subTest(headers=headers):
                code, result, handler = self.post(b'x', headers)
                self.assertEqual((code, result), (400, {'response': 'Error'}))
                self.assertEqual(handler.rfile.tell(), 0)
                self.assertTrue(handler.close_connection)
                self.assert_no_effects()

    def test_bad_utf8_json_and_truncated_body(self):
        cases = [(b'\xff', None), (b'{', None), (b'{} trailing', None),
                 (b'[' * 2000 + b'0' + b']' * 2000, None),
                 (b'{}', [('Content-Length', '3')])]
        for body, headers in cases:
            with self.subTest(body_size=len(body), headers=headers):
                code, result, handler = self.post(body, headers)
                self.assertEqual((code, result), (400, {'response': 'Error'}))
                self.assertTrue(handler.close_connection)
                self.assert_no_effects()

    def test_body_limit_and_valid_boundary(self):
        limit = self.ns['RequestHandler'].max_request_bytes
        code, result, handler = self.post(b'x', [('Content-Length', str(limit + 1))])
        self.assertEqual((code, result), (413, {'response': 'Error'}))
        self.assertEqual(handler.rfile.tell(), 0)
        self.assert_no_effects()
        base = json.dumps({'action': 'youtube', 'name': ''}).encode('utf-8')
        payload = {'action': 'youtube', 'name': 'x' * (limit - len(base))}
        body = json.dumps(payload).encode('utf-8')
        self.assertEqual(len(body), limit)
        code, result, _ = self.post(body)
        self.assertEqual((code, result), (200, {'response': True}))

    def test_valid_switch_and_explicit_kill(self):
        previous = self.process()
        self.player.running_process = previous
        code, result, _ = self.request({'action': 'shader', 'name': 'check.glsl'})
        self.assertEqual((code, result), (200, {'response': True}))
        self.os_kill.assert_called_once_with(777, signal.SIGTERM)
        previous.wait.assert_called_once_with(timeout=5.0)
        self.sleep.assert_not_called()
        self.assertEqual(self.events, ['term', 'wait', 'spawn'])
        self.stop.assert_called_once_with()
        self.popen.reset_mock()
        self.state_file.reset_mock()
        self.temp_file.reset_mock()
        code, result, _ = self.request({'action': 'kill', 'name': ''})
        self.assertEqual((code, result), (200, {'response': True}))
        self.assertIsNone(self.player.running_process)
        self.os_kill.assert_has_calls([call(777, signal.SIGTERM), call(12345, signal.SIGTERM)])
        self.popen.assert_not_called()
        self.state_file.assert_not_called()  # Stop/replay persistence is deliberately unchanged.
        self.temp_file.assert_not_called()

    def test_unexpected_program_errors_are_not_success(self):
        # OSError is now an expected resource failure; program errors still propagate.
        for failing_mock in (self.popen, self.temp_file):
            with self.subTest(operation=failing_mock):
                self.player.running_process = None
                failing_mock.side_effect = RuntimeError('Simulated program failure')
                with self.assertRaises(RuntimeError):
                    self.request({'action': 'shader', 'name': 'check.glsl'})
                failing_mock.side_effect = None

    def test_get_polls_and_clears_only_exited_processes(self):
        self.assertEqual(self.get(), (200, {'response': 0}))
        current = self.process()
        self.player.running_process = current
        self.assertEqual(self.get(), (200, {'response': 777}))
        self.assertIs(self.player.running_process, current)
        for status in (0, 42, -15):
            with self.subTest(status=status):
                current.poll.return_value = status
                self.player.running_process = current
                self.assertEqual(self.get(), (200, {'response': 0}))
                self.assertIsNone(self.player.running_process)
        self.player.running_process = current
        current.poll.side_effect = OSError('private details')
        self.assertEqual(self.get(), (500, {'response': 'Error'}))
        self.assertIs(self.player.running_process, current)
        self.assert_no_effects()
        self.assertNotIn('private details', str(self.print.call_args_list))

    def test_empty_and_exited_stop_are_success_without_a_signal(self):
        for current in (None, self.process(returncode=0), self.process(returncode=42)):
            with self.subTest(current=current):
                self.player.running_process = current
                code, response, _ = self.request({'action': 'kill', 'name': ''})
                self.assertEqual((code, response), (200, {'response': True}))
                self.assertIsNone(self.player.running_process)
                if current:
                    current.wait.assert_not_called()
        self.os_kill.assert_not_called()
        self.popen.assert_not_called()
        self.temp_file.assert_not_called()

    def test_stop_failures_keep_reference_and_block_new_spawn(self):
        for failure in ('timeout', 'signal', 'wait', 'poll', 'unconfirmed'):
            for action, name in (('kill', ''), ('shader', 'check.glsl')):
                with self.subTest(failure=failure, action=action):
                    current = self.process()
                    if failure == 'timeout':
                        current.wait.side_effect = subprocess.TimeoutExpired('redacted', 5)
                    elif failure == 'signal':
                        self.os_kill.side_effect = PermissionError('private details')
                    elif failure == 'wait':
                        current.wait.side_effect = OSError('private details')
                    elif failure == 'poll':
                        current.poll.side_effect = OSError('private details')
                    else:
                        current.wait.side_effect = None
                        current.wait.return_value = None
                    self.player.running_process = current
                    code, response, _ = self.request({'action': action, 'name': name})
                    self.assertEqual((code, response), (500, {'response': 'Error'}))
                    self.assertIs(self.player.running_process, current)
                    self.popen.assert_not_called()
                    self.temp_file.assert_not_called()
                    self.sleep.assert_not_called()
                    self.os_kill.side_effect = lambda *args: self.events.append('term')
        self.assertNotIn('private details', str(self.print.call_args_list))

    def test_exit_between_poll_and_signal_is_verified_with_wait(self):
        current = self.process()
        self.player.running_process = current
        self.os_kill.side_effect = ProcessLookupError('private details')
        self.assertIs(self.player.kill_process(), True)
        current.wait.assert_called_once_with(timeout=5.0)
        self.assertIsNone(self.player.running_process)
        current.wait.side_effect = subprocess.TimeoutExpired('redacted', 5)
        self.player.running_process = current
        self.assertIs(self.player.kill_process(), False)
        self.assertIs(self.player.running_process, current)

    def test_expected_spawn_failures_are_500_and_never_saved(self):
        for action, name in [('shader', 'check.glsl'), ('image', 'check.jpg'),
                             ('video', 'check.mp4'), ('youtube', 'https://example.invalid'),
                             ('game', self.ns['game_list'][0]), ('shutdown', '')]:
            for failure in (FileNotFoundError, PermissionError):
                with self.subTest(action=action, failure=failure):
                    self.popen.side_effect = failure('private details')
                    code, response, _ = self.request({'action': action, 'name': name})
                    self.assertEqual((code, response), (500, {'response': 'Error'}))
                    self.assertIsNone(self.player.running_process)
                    self.temp_file.assert_not_called()
        self.assertNotIn('private details', str(self.print.call_args_list))

    def test_save_failures_warn_but_keep_started_process(self):
        for target in (self.temp_file, self.temp_handle.write, self.temp_handle.flush,
                       self.fsync, self.replace):
            with self.subTest(target=target):
                self.player.running_process = None
                target.side_effect = PermissionError('private details')
                code, response, _ = self.request({'action': 'shader', 'name': 'check.glsl'})
                self.assertEqual((code, response), (200, {'response': True, 'warning': 'state_save_failed'}))
                self.assertIsNotNone(self.player.running_process)
                self.assertEqual(self.get(), (200, {'response': 12345}))
                target.side_effect = None
                code, response, _ = self.request({'action': 'get', 'name': 'image'})
                self.assertEqual((code, response), (200, {'response': ['check.jpg']}))
        self.assertNotIn('private details', str(self.print.call_args_list))

    def test_atomic_state_failure_keeps_old_file_and_removes_temporary(self):
        # Only these scoped file operations use real I/O, exclusively in /tmp.
        with ExitStack() as files:
            files.enter_context(patch('builtins.open', REAL_OPEN))
            files.enter_context(patch('tempfile.NamedTemporaryFile', REAL_TEMP_FILE))
            files.enter_context(patch('os.fsync', REAL_FSYNC))
            files.enter_context(patch('os.replace', REAL_REPLACE))
            files.enter_context(patch('os.unlink', REAL_UNLINK))
            directory = files.enter_context(tempfile.TemporaryDirectory(prefix='transparent-step4-', dir='/tmp'))
            state = Path(directory) / 'json_data.json'
            files.enter_context(patch.dict(self.ns, {'STATE_FILE': str(state)}))
            original = b'{"action":"shader","name":"old.glsl"}'
            payload = {'action': 'video', 'name': 'check.mp4'}
            for target in ('os.replace', 'os.fsync', 'tempfile.NamedTemporaryFile'):
                with self.subTest(target=target), patch(target, side_effect=PermissionError('private details')):
                    state.write_bytes(original)
                    self.assertIs(self.player.save_state(payload), False)
                    self.assertEqual(state.read_bytes(), original)
                    self.assertEqual(REAL_LISTDIR(directory), ['json_data.json'])
            self.assertIs(self.player.save_state(payload), True)
            self.assertEqual(json.loads(state.read_text(encoding='utf-8')), payload)
            self.assertEqual(REAL_LISTDIR(directory), ['json_data.json'])

    def test_cleanup_failure_is_reported_without_losing_process(self):
        self.replace.side_effect = PermissionError('private details')
        self.unlink.side_effect = PermissionError('private details')
        code, response, _ = self.request({'action': 'shader', 'name': 'check.glsl'})
        self.assertEqual((code, response), (200, {'response': True, 'warning': 'state_save_failed'}))
        self.assertIsNotNone(self.player.running_process)
        self.unlink.assert_called_once_with(self.temp_handle.name)
        self.assertTrue(any('cleanup failed' in str(c) for c in self.print.call_args_list))
        self.assertNotIn('private details', str(self.print.call_args_list))

    def test_last_default_startup_and_stop_then_last_replay(self):
        payload = {'action': 'shader', 'name': 'check.glsl', 'param1': 'kept'}
        self.state_file.return_value.read.return_value = json.dumps(payload)
        self.ns['startup_media']()
        self.popen.assert_called_once()
        self.assertEqual(json.loads(self.temp_handle.write.call_args.args[0]), payload)
        self.temp_file.reset_mock()
        self.request({'action': 'kill', 'name': ''})
        self.temp_file.assert_not_called()
        self.popen.reset_mock()
        self.ns['startup_media']()
        self.popen.assert_called_once()  # unchanged saved request survives explicit stop
        self.player.running_process = None
        self.popen.reset_mock()
        self.state_file.reset_mock()
        with patch.dict(os.environ, {'TRANSPARENT_STARTUP_MODE': 'default',
                                    'TRANSPARENT_DEFAULT_ACTION': 'youtube',
                                    'TRANSPARENT_DEFAULT_NAME': 'https://example.invalid/watch?v=check'}):
            self.ns['startup_media']()
        self.state_file.assert_not_called()
        self.popen.assert_called_once()
        self.assertEqual(self.popen.call_args.args[0][-1], 'https://example.invalid/watch?v=check')

    def test_bad_saved_state_never_executes_control_or_fallback(self):
        values = ['{', '[' * 2000 + '0' + ']' * 2000, 'null', '[]',
                  '{"action":"shader","name":"missing"}']
        values += [json.dumps({'action': action, 'name': ''}) for action in ('get', 'kill', 'shutdown')]
        for value in values:
            with self.subTest(value=value[:40]):
                self.state_file.return_value.read.return_value = value
                self.ns['startup_media']()
                self.stop.assert_not_called()
                self.popen.assert_not_called()
                self.temp_file.assert_not_called()
        for error in (FileNotFoundError, PermissionError, UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid')):
            with self.subTest(error=error):
                self.state_file.side_effect = error
                self.ns['main']()
                self.popen.assert_not_called()
                self.temp_file.assert_not_called()
                self.server.return_value.serve_forever.assert_called()

    def test_bad_configuration_or_unavailable_startup_keeps_control_available(self):
        configurations = [
            {'TRANSPARENT_STARTUP_MODE': ''}, {'TRANSPARENT_STARTUP_MODE': 'other'},
            {'TRANSPARENT_STARTUP_MODE': 'default'},
            {'TRANSPARENT_STARTUP_MODE': 'default', 'TRANSPARENT_DEFAULT_ACTION': 'shutdown', 'TRANSPARENT_DEFAULT_NAME': ''},
            {'TRANSPARENT_STARTUP_MODE': 'default', 'TRANSPARENT_DEFAULT_ACTION': 'image', 'TRANSPARENT_DEFAULT_NAME': 'missing.jpg'},
        ]
        for config in configurations:
            with self.subTest(config=config), patch.dict(os.environ, config, clear=True):
                self.ns['main']()
                self.popen.assert_not_called()
                self.temp_file.assert_not_called()
                self.stop.assert_not_called()
                self.server.return_value.serve_forever.assert_called()
        self.state_file.return_value.read.return_value = json.dumps({'action': 'shader', 'name': 'check.glsl'})
        self.popen.side_effect = FileNotFoundError('private details')
        self.ns['main']()
        self.server.return_value.serve_forever.assert_called()
        self.assertIsNone(self.player.running_process)
        self.temp_file.assert_not_called()

    def test_stop_timeout_config_is_finite_positive_and_bounded(self):
        for text, expected in [('2.5', 2.5), ('300', 300), ('', 5), ('abc', 5),
                               ('0', 5), ('-1', 5), ('301', 5), ('nan', 5), ('inf', 5)]:
            with self.subTest(text=text), patch.dict(os.environ, {'TRANSPARENT_STOP_TIMEOUT': text}):
                player = self.ns['Transparent']()
                self.assertEqual(player.stop_timeout, expected)
                current = self.process()
                player.running_process = current
                self.assertIs(player.kill_process(), True)
                current.wait.assert_called_once_with(timeout=expected)

    def test_unavailable_local_startup_checks_only_selected_category(self):
        cases = [('shader', 'check.glsl', self.isfile), ('image', 'check.jpg', self.access),
                 ('video', 'check.mp4', self.isfile), ('game', self.ns['game_list'][0], self.isdir),
                 ('game', self.ns['game_list'][0], self.access)]
        for action, name, failed_check in cases:
            with self.subTest(action=action):
                self.state_file.return_value.read.return_value = json.dumps({'action': action, 'name': name})
                failed_check.return_value = False
                self.ns['main']()
                self.stop.assert_not_called()
                self.popen.assert_not_called()
                self.temp_file.assert_not_called()
                self.server.return_value.serve_forever.assert_called()
                failed_check.return_value = True
        self.state_file.return_value.read.return_value = json.dumps({'action': 'youtube', 'name': 'https://example.invalid'})
        self.isfile.reset_mock()
        self.isdir.reset_mock()
        self.access.reset_mock()
        self.ns['startup_media']()
        self.isfile.assert_not_called()
        self.isdir.assert_not_called()
        self.access.assert_not_called()
        self.popen.assert_called_once()

    def test_missing_media_category_is_empty_while_others_work(self):
        for category in ('shader', 'image', 'video'):
            with self.subTest(category=category), patch('os.listdir', side_effect=PermissionError('private details')):
                self.assertEqual(self.ns['media_files']('/virtual', '.ext', category), [])
        def listdir(directory):
            if directory.endswith('/Shaders'):
                raise FileNotFoundError('private details')
            return ['check.jpg', 'check.mp4']
        with patch('os.listdir', side_effect=listdir):
            namespace = {'__name__': 'transparent_regression'}
            exec(compile((ROOT / 'main.py').read_text(encoding='utf-8'), str(ROOT / 'main.py'), 'exec'), namespace)
        self.assertEqual(namespace['shader_list'], [])
        self.assertEqual(namespace['image_list'], ['check.jpg'])
        self.assertEqual(namespace['video_list'], ['check.mp4'])
        self.assertEqual(namespace['myTransparent'].evaluate({'action': 'image', 'name': 'check.jpg'}), True)
        self.assertNotIn('private details', str(self.print.call_args_list))


if __name__ == '__main__':
    unittest.main(verbosity=2)
