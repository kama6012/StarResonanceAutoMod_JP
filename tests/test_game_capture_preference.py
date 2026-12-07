import contextlib
import io
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psutil
from scapy.all import IP, TCP, Raw

from game_capture_preference import GAME_EXECUTABLES, executable_names, game_connections
from packet_capture import PacketCapture
from star_railway_monitor import parse_args, StarResonanceMonitor


class GameCaptureTests(unittest.TestCase):
    def test_names_and_custom(self):
        self.assertEqual(executable_names('steam'), {'bpsr_steam.exe'})
        self.assertEqual(len(executable_names('auto')), len(GAME_EXECUTABLES))
        self.assertEqual(executable_names('custom', 'MyGame.EXE'), {'mygame.exe'})
        with self.assertRaises(ValueError):
            executable_names('custom', r'C:\game.exe')

    def test_cli_validation_and_propagation(self):
        self.assertIsNone(parse_args([]).game_capture_preference)
        for flag in ('--game-capture-preference', '--game', '-g'):
            self.assertEqual(parse_args([flag, 'Steam']).game_capture_preference, 'steam')
            self.assertEqual(parse_args([flag, 'legacy']).game_capture_preference, 'legacy')
        for flags in (['--game-capture-preference', 'custom'],
                      ['--GameCapturePreference', 'steam'],
                      ['--game-capture-custom-exe', 'game.exe'],
                      ['--game-capture-preference', 'custom', '--game-capture-custom-exe', 'C:/game.exe']):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parse_args(flags)
        with patch('star_railway_monitor.get_network_interfaces', return_value=[]):
            monitor = StarResonanceMonitor(game_capture_preference='steam')
        self.assertEqual(monitor.packet_capture.game_capture_preference, 'steam')

    def test_legacy_matches_unfiltered_capture(self):
        packet = IP(src='1.2.3.4', dst='10.0.0.1') / TCP(sport=456, dport=123, seq=1) / Raw(b'test')
        for preference in (None, 'legacy'):
            with self.subTest(preference=preference):
                capture = PacketCapture(game_capture_preference=preference)
                capture._process_tcp_stream = Mock()
                capture._process_tcp_packet(packet)
                capture._process_tcp_stream.assert_called_once()
                with patch.object(capture, '_refresh_game_connections') as refresh, patch('packet_capture.threading.Thread') as thread:
                    capture.start_capture()
                    refresh.assert_not_called()
                    self.assertEqual(thread.call_count, 2)
                    capture.stop_capture()

    def test_process_connections_and_access_denied(self):
        conn = SimpleNamespace(family=socket.AF_INET, laddr=SimpleNamespace(ip='10.0.0.1', port=123), raddr=SimpleNamespace(ip='1.2.3.4', port=456))
        process = Mock(info={'name': 'BPSR_STEAM.EXE'})
        process.net_connections.return_value = [conn]
        denied = Mock(info={'name': 'bpsr_steam.exe'})
        denied.net_connections.side_effect = psutil.AccessDenied()
        other = Mock(info={'name': 'BPSR.exe'})
        with patch('game_capture_preference.psutil.process_iter', return_value=[process, denied, other]):
            self.assertEqual(game_connections('steam'), {(('10.0.0.1', 123), ('1.2.3.4', 456))})
        other.net_connections.assert_not_called()
        with patch('game_capture_preference.psutil.process_iter', return_value=[process, denied]):
            with self.assertRaises(psutil.AccessDenied):
                game_connections('steam', strict=True)

    def test_packet_filter_both_directions_and_fail_closed(self):
        capture = PacketCapture(game_capture_preference='steam')
        capture.is_running = True
        capture._process_tcp_stream = Mock()
        packet = IP(src='1.2.3.4', dst='10.0.0.1') / TCP(sport=456, dport=123, seq=1) / Raw(b'test')
        capture._process_tcp_packet(packet)
        capture._process_tcp_stream.assert_not_called()
        capture._pending_packets.clear()
        capture._pending_bytes = 0
        capture.game_connections = frozenset({(('10.0.0.1', 123), ('1.2.3.4', 456))})
        capture._process_tcp_packet(packet)
        capture._process_tcp_packet(IP(src='10.0.0.1', dst='1.2.3.4') / TCP(sport=123, dport=456, seq=1) / Raw(b'test'))
        self.assertEqual(capture._process_tcp_stream.call_count, 2)
        with patch('packet_capture.game_connections', side_effect=RuntimeError('error')):
            capture._refresh_game_connections()
        self.assertFalse(capture.game_connections)

    def test_older_psutil_connection_method(self):
        process = SimpleNamespace(info={'name': 'BPSR.exe'}, connections=Mock(return_value=[]))
        with patch('game_capture_preference.psutil.process_iter', return_value=[process]):
            self.assertEqual(game_connections('standalone'), frozenset())
        process.connections.assert_called_once_with(kind='tcp4')


if __name__ == '__main__':
    unittest.main()