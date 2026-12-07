import struct
import threading
import unittest
from unittest.mock import Mock, patch

from scapy.all import IP, TCP, Raw
from packet_capture import PacketCapture, PENDING_MAX_BYTES, PENDING_MAX_PACKETS, PENDING_PACKET_TTL
from BlueProtobuf_pb2 import SyncContainerData


LOCAL = ('192.0.2.1', 5000)
REMOTE = ('198.51.100.1', 10033)
OTHER = ('198.51.100.2', 10034)


def packet(src, dst, seq, payload):
    return IP(src=src[0], dst=dst[0]) / TCP(sport=src[1], dport=dst[1], seq=seq) / Raw(payload)


def frame(data):
    return struct.pack('>IH', len(data) + 6, 2) + data


class PendingCaptureTests(unittest.TestCase):
    def setUp(self):
        self.capture = PacketCapture(game_capture_preference='xdg')
        self.capture.is_running = True

    def test_replays_in_order_only_after_matching_connection(self):
        self.capture._process_tcp_stream = Mock()
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 10, b'first'))
        self.capture._process_tcp_packet(packet(OTHER, LOCAL, 30, b'private'))
        self.capture._process_tcp_packet(packet(LOCAL, REMOTE, 20, b'second'))
        self.capture._process_tcp_stream.assert_not_called()
        with patch('packet_capture.game_connections', return_value=frozenset({(LOCAL, REMOTE)})) as lookup:
            self.capture._refresh_game_connections()
        lookup.assert_called_once_with('xdg', None, strict=True)
        self.assertEqual([call.args[2] for call in self.capture._process_tcp_stream.call_args_list], [b'first', b'second'])
        self.assertEqual(self.capture._pending_bytes, len(b'private'))

    def test_pending_packet_arrives_before_connection_lookup(self):
        signature = frame(b'hello')
        next_frame = frame(b'world')
        self.capture._identify_game_server = Mock(return_value=True)
        self.capture._analyze_payload = Mock()
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 100, signature))
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 100 + len(signature), next_frame))
        with patch('packet_capture.game_connections', return_value=frozenset({(LOCAL, REMOTE)})):
            self.capture._refresh_game_connections()
        self.assertEqual([x.args[0] for x in self.capture._analyze_payload.call_args_list], [signature, next_frame])

    def test_real_signature_and_notify_reach_callback(self):
        inner = b'12345' + bytes.fromhex('006333534200') + b'abc'
        body = struct.pack('>I', len(inner) + 4) + inner
        identification = struct.pack('>I', 10 + len(body)) + bytes(6) + body
        msg = SyncContainerData()
        msg.VData.ItemPackage.Packages[5].Items[1].ConfigId = 5500104
        payload = struct.pack('>QII', 0x63335342, 0, 0x15) + msg.SerializeToString()
        notify = frame(payload)
        self.assertTrue(self.capture._identify_game_server(identification))
        self.capture.callback = Mock()
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 100, identification + notify))
        with patch('packet_capture.game_connections', return_value=frozenset({(LOCAL, REMOTE)})):
            self.capture._refresh_game_connections()
        self.capture.callback.assert_called_once()
        self.assertEqual(self.capture.callback.call_args.args[0]['v_data'].ItemPackage.Packages[5].Items[1].ConfigId, 5500104)

    def test_expiration_limits_and_stop(self):
        self.capture._process_tcp_stream = Mock()
        with patch('packet_capture.time.monotonic', return_value=100):
            self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 0, b'x'))
        with patch('packet_capture.time.monotonic', return_value=100 + PENDING_PACKET_TTL), patch('packet_capture.game_connections', return_value=frozenset({(LOCAL, REMOTE)})):
            self.capture._refresh_game_connections()
        self.capture._process_tcp_stream.assert_not_called()
        self.capture.game_connections = frozenset()
        for i in range(PENDING_MAX_PACKETS + 1):
            self.capture._process_tcp_packet(packet(REMOTE, LOCAL, i, b'x'))
        self.assertEqual(len(self.capture._pending_packets), PENDING_MAX_PACKETS)
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 900, b'x' * PENDING_MAX_BYTES))
        self.assertLessEqual(self.capture._pending_bytes, PENDING_MAX_BYTES)
        self.capture.stop_capture()
        self.assertEqual(self.capture._pending_bytes, 0)
        self.assertFalse(self.capture._pending_packets)
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 999, b'late'))
        self.assertFalse(self.capture._pending_packets)

    def test_refresh_failure_and_access_denied_never_replay(self):
        self.capture._process_tcp_stream = Mock()
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 1, b'x'))
        with patch('packet_capture.game_connections', side_effect=PermissionError('denied')):
            self.capture._refresh_game_connections()
        self.capture._process_tcp_stream.assert_not_called()
        self.assertFalse(self.capture.game_connections)

    def test_stop_during_refresh_does_not_replay(self):
        entered, release = threading.Event(), threading.Event()
        self.capture._process_tcp_stream = Mock()
        self.capture._process_tcp_packet(packet(REMOTE, LOCAL, 1, b'x'))
        def lookup(*args, **kwargs):
            entered.set()
            release.wait(2)
            return frozenset({(LOCAL, REMOTE)})
        with patch('packet_capture.game_connections', side_effect=lookup):
            worker = threading.Thread(target=self.capture._refresh_game_connections)
            worker.start()
            self.assertTrue(entered.wait(2))
            self.capture.stop_capture()
            release.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.capture._process_tcp_stream.assert_not_called()

    def test_detection_segment_and_overlaps_out_of_order(self):
        self.capture._identify_game_server = Mock(return_value=True)
        self.capture._analyze_payload = Mock()
        first, second = frame(b'abc'), frame(b'def')
        self.capture._process_tcp_stream('server', 100, first)
        self.capture._process_tcp_stream('server', 100 + len(first) + 3, second[3:])
        self.capture._process_tcp_stream('server', 100 + len(first), second[:5])
        self.capture._process_tcp_stream('server', 100, first)
        self.assertEqual([x.args[0] for x in self.capture._analyze_payload.call_args_list], [first, second])

    def test_sequence_wrap_and_invalid_frame(self):
        self.capture._identify_game_server = Mock(return_value=True)
        self.capture._analyze_payload = Mock()
        first, second = frame(b'abc'), frame(b'def')
        self.capture._process_tcp_stream('server', 0xfffffff8, first)
        self.capture._process_tcp_stream('server', (0xfffffff8 + len(first)) & 0xffffffff, second)
        self.assertEqual(self.capture._analyze_payload.call_count, 2)
        self.capture._data = b'\x00\x00\x00\x00xxxx'
        self.capture._process_complete_packets()
        self.assertFalse(self.capture._data)


if __name__ == '__main__':
    unittest.main()