import contextlib
import io
import ipaddress
import secrets
import socket
import unittest
from concurrent.futures import ThreadPoolExecutor

import mcdiag as m


class Tests(unittest.TestCase):
    def exercise(self, address):
        ip = ipaddress.ip_address(address)
        key = secrets.token_bytes(16)
        with socket.socket(m.family(ip), socket.SOCK_STREAM) as s:
            s.bind((address, 0))
            port = s.getsockname()[1]
            s.listen(4)
            with ThreadPoolExecutor(1) as pool:
                task = pool.submit(m.serve, s, key, 4)
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(m.connect(ip, port), 0)
                    self.assertEqual(m.connect(ip, port, secrets.token_bytes(16)), 1)
                    self.assertEqual(m.connect(ip, port, key), 0)
                self.assertTrue(task.result())
        with socket.socket(m.family(ip), socket.SOCK_STREAM) as probe:
            probe.settimeout(3)
            self.assertNotEqual(probe.connect_ex((address, port)), 0)

    def test_ipv4(self):
        self.exercise('127.0.0.1')

    @unittest.skipUnless(socket.has_ipv6, 'No IPv6')
    def test_ipv6(self):
        self.exercise('::1')

    def test_timeout(self):
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            s.listen()
            self.assertFalse(m.serve(s, b'x', 0.05))

    def test_privacy(self):
        addr = '2001:db8::1'
        data = dict(rows=[dict(kind='test', ips=[addr], gw=[])], ports=[addr])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.report(data, 25565, False)
        self.assertNotIn(addr, out.getvalue())
        data['ports'] = None
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.report(data, 25565, True)
        self.assertIn(addr, out.getvalue())
        self.assertIn('未知', out.getvalue())
