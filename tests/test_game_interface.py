import contextlib
import io
import unittest
from unittest.mock import Mock, patch

from network_interface_util import find_game_network_interfaces, select_network_interface
from star_railway_monitor import main


INTERFACES = [
    {'name': 'first', 'description': 'first', 'is_up': True, 'addresses': [{'addr': '192.0.2.1'}]},
    {'name': 'second', 'description': 'second', 'is_up': True, 'addresses': [{'addr': '192.0.2.2'}]},
    {'name': 'down', 'description': 'down', 'is_up': False, 'addresses': [{'addr': '192.0.2.3'}]},
]


def connection(ip):
    return ((ip, 1234), ('198.51.100.1', 443))


class InterfaceInferenceTests(unittest.TestCase):
    def test_exact_match_active_only_and_ambiguous(self):
        self.assertEqual(find_game_network_interfaces(INTERFACES, [connection('192.0.2.2')]), [1])
        self.assertEqual(find_game_network_interfaces(INTERFACES, [connection('192.0.2.1'), connection('192.0.2.2')]), [0, 1])
        self.assertEqual(find_game_network_interfaces(INTERFACES, [connection('192.0.2.3'), connection('0.0.0.0'), connection('127.0.0.1'), connection('bad')]), [])
        self.assertEqual(find_game_network_interfaces(INTERFACES, [connection('192.0.2.1'), connection('192.0.2.3')]), [])
        duplicate = INTERFACES + [dict(INTERFACES[0], name='duplicate')]
        self.assertEqual(find_game_network_interfaces(duplicate, [connection('192.0.2.1')]), [0, 3])

    def run_main(self, argv, connections, chosen=0, error=None):
        monitor = Mock(is_running=False)
        with patch('sys.argv', ['app', *argv]), patch('star_railway_monitor.setup_logging'), \
             patch('star_railway_monitor.get_network_interfaces', return_value=INTERFACES), \
             patch('star_railway_monitor.game_connections', side_effect=error, return_value=connections) as lookup, \
             patch('star_railway_monitor.select_network_interface', return_value=chosen) as select, \
             patch('star_railway_monitor.StarResonanceMonitor', return_value=monitor) as factory, \
             contextlib.redirect_stdout(io.StringIO()):
            main()
        return lookup, select, factory

    def test_game_selection_and_auto(self):
        for flags in (['-g', 'xdg'], ['-g', 'xdg', '-a']):
            lookup, select, factory = self.run_main(flags, {connection('192.0.2.2')})
            lookup.assert_called_once_with('xdg', None, strict=True)
            select.assert_not_called()
            self.assertEqual(factory.call_args.kwargs['interface_index'], 1)
            self.assertIs(factory.call_args.kwargs['interfaces'], INTERFACES)

    def test_manual_override_and_legacy(self):
        lookup, select, factory = self.run_main(['-g', 'xdg', '-a', '-i', '0'], set())
        lookup.assert_not_called()
        select.assert_not_called()
        self.assertEqual(factory.call_args.kwargs['interface_index'], 0)
        lookup, select, factory = self.run_main(['-g', 'legacy', '-a'], set(), chosen=1)
        lookup.assert_not_called()
        self.assertTrue(select.call_args.kwargs['auto_detect'])
        self.assertEqual(factory.call_args.kwargs['interface_index'], 1)

    def test_fallback_on_no_match_ambiguity_and_error(self):
        for connections, error in ((set(), None), ({connection('192.0.2.1'), connection('192.0.2.2')}, None), (set(), PermissionError())):
            with self.subTest(connections=connections, error=error):
                _, select, factory = self.run_main(['-g', 'xdg', '-a'], connections, chosen=1, error=error)
                self.assertNotIn('auto_detect', select.call_args.kwargs)
                self.assertEqual(factory.call_args.kwargs['interface_index'], 1)

    def test_cancel_manual_selection(self):
        _, _, factory = self.run_main(['-g', 'xdg'], set(), chosen=None)
        factory.assert_not_called()

    def test_fallback_empty_does_not_auto_select(self):
        with patch('builtins.input', side_effect=['', '1']), patch('network_interface_util.find_default_network_interface') as default, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(select_network_interface(INTERFACES, allow_auto_empty=False), 1)
        default.assert_not_called()

    def test_fallback_eof_cancels(self):
        with patch('builtins.input', side_effect=EOFError), contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(select_network_interface(INTERFACES, allow_auto_empty=False))


if __name__ == '__main__':
    unittest.main()