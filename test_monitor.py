# subprocess is strictly used in tests to spawn controlled sys.executable child processes.
import json
import os
import subprocess  # noqa: S404  # nosec B404
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import psutil

import collector
from collector import Monitor, rates
from pulse import (
    end_process,
    parse_sample_json,
    remote_command,
    stream_remote_samples,
    validate_sample_payload,
)


def _sample_stub():
    return {
        'host': 'test-host',
        'os': 'Linux',
        'model': 'Test CPU',
        'kernel': '6.12.0',
        'uptime': 123,
        'cpu': 12.5,
        'cache': 4096,
        'cores': [10.0, 15.0],
        'ram': [1024, 4096, 25.0],
        'swap': [0, 2048, 0.0],
        'speed': [100.0, 50.0, 10.0, 20.0],
        'totals': [1000, 500, 100, 200],
        'drives': [['/', '/dev/sda1', 'ext4', 100, 1000, 10.0, 900]],
        'temps': [['coretemp', 'Package id 0', 42.0]],
        'procs': [[2, 'init-worker', 'ray', 0.1, 1024, 100.0]],
    }


class MonitorTests(unittest.TestCase):
    def test_rates_and_counter_reset(self):
        self.assertEqual(rates([100, 30], [20, 500], 2), [40.0, 0.0])
        self.assertEqual(rates([100, 30], [20, 10], 0), [0.0, 0.0])
        self.assertEqual(rates([100, 30], [20, 10], -5), [0.0, 0.0])

    def test_live_data(self):
        monitor = Monitor()
        first = monitor.sample()
        self.assertEqual(first['speed'], [0.0] * 4)
        sample = monitor.sample()
        validate_sample_payload(sample)
        json.dumps(sample, allow_nan=False)
        self.assertGreater(sample['ram'][1], 0)
        self.assertTrue(sample['cores'])
        self.assertTrue(all(0 <= x <= 100 for x in sample['cores']))
        self.assertIn(os.getpid(), [r[0] for r in sample['procs']])
        self.assertIn('/', [d[0] for d in sample['drives']])

    def test_collector_edge_cases(self):
        with mock.patch('collector.Path.read_text', side_effect=OSError('denied')), \
                mock.patch('collector.Path.exists', return_value=False):
            info = collector.hardware()
            self.assertEqual(info['os'], 'Linux')
            self.assertTrue(info['model'])

        fake_parts = [
            SimpleNamespace(mountpoint='/', device='/dev/nvme0n1p2', fstype='btrfs'),
            SimpleNamespace(mountpoint='/', device='/dev/dup', fstype='btrfs'),
            SimpleNamespace(mountpoint='/missing-mount', device='/dev/sda1', fstype='ext4'),
        ]
        fake_usage = SimpleNamespace(used=100, total=1000, percent=10.0, free=900)
        with mock.patch('collector.p.disk_partitions', return_value=fake_parts), \
                mock.patch('collector.p.disk_usage', return_value=fake_usage):
            drives = collector.storage()
            self.assertEqual(len([d for d in drives if d[0] == '/']), 1)
            self.assertEqual(drives[0][1], '/dev/dup')

        fake_temps = {
            'k10temp': [
                SimpleNamespace(label='Tctl', current=45.5),
                SimpleNamespace(label='BadNaN', current=float('nan')),
                SimpleNamespace(label='BadNone', current=None),
                SimpleNamespace(label='TooHot', current=250.0),
                SimpleNamespace(label='TooCold', current=-90.0),
            ]
        }
        with mock.patch('collector.p.sensors_temperatures', return_value=fake_temps):
            self.assertEqual(collector.sensors(), [['k10temp', 'Tctl', 45.5]])

        with mock.patch('collector.p.sensors_temperatures', side_effect=OSError('unsupported')):
            self.assertEqual(collector.sensors(), [])

        with mock.patch('collector.p.net_io_counters', side_effect=OSError('net down')), \
                mock.patch('collector.p.disk_io_counters', return_value=None):
            monitor = Monitor()
            sample = monitor.sample()
            self.assertEqual(sample['totals'], [0, 0, 0, 0])

    def test_hosts_valid(self):
        with mock.patch('pulse.shutil.which', return_value='/usr/bin/ssh'):
            cmd = remote_command('ray@yeet')
            self.assertEqual(cmd[0], '/usr/bin/ssh')
            self.assertIn('--', cmd)
            self.assertLess(cmd.index('--'), cmd.index('ray@yeet'))
            self.assertEqual(cmd[-3:], ['--', 'ray@yeet', 'python3 -'])
            self.assertIn('BatchMode=yes', cmd)
            self.assertIn('StrictHostKeyChecking=yes', cmd)
            self.assertIn('ConnectTimeout=6', cmd)

            for host in ('yeet', '192.168.1.50', 'srv-01.prod.local', 'user_1@host-2'):
                built = remote_command(host)
                self.assertEqual(built[-3:], ['--', host, 'python3 -'])

            port_cmd = remote_command('ray@yeet:2222')
            self.assertEqual(port_cmd[-5:], ['-p', '2222', '--', 'ray@yeet', 'python3 -'])

            explicit_port_cmd = remote_command('yeet', port=2200)
            self.assertEqual(explicit_port_cmd[-5:], ['-p', '2200', '--', 'yeet', 'python3 -'])

    def test_hosts_rejected(self):
        bad_targets = [
            '-V',
            '-oProxyCommand=id',
            'ray@-V',
            '.hidden',
            'host..name',
            'x y',
            '',
            '   ',
            'host;date',
            'host&&id',
            'host|cat',
            'host$(id)',
            'host`id`',
            'x\ny',
            'x\ry',
            'x\x00y',
            'user@host:0',
            'user@host:65536',
            'user@host:-22',
            'user@host:abc',
            'user@@host',
            '@host',
            'user@',
            'user.@host',
            'user-@host',
            None,
            123,
            'a' * 254,
        ]
        with mock.patch('pulse.shutil.which', return_value='/usr/bin/ssh'):
            for host in bad_targets:
                with self.subTest(host=host), self.assertRaises(ValueError):
                    remote_command(host)
            for bad_port in (0, -1, 65536, '22', True):
                with self.subTest(port=bad_port), self.assertRaises(ValueError):
                    remote_command('yeet', port=bad_port)

    def test_missing_ssh_binary(self):
        with mock.patch('pulse.shutil.which', return_value=None), self.assertRaises(RuntimeError):
            remote_command('ray@yeet')

    def test_protected_pids_and_bounds(self):
        for pid in (0, 1, -1, -999, os.getpid(), True, 2.0, '2'):
            with self.subTest(pid=pid), self.assertRaises(ValueError):
                end_process(pid, 100.0, False)

        for created in (0, -1, None, float('nan'), float('inf'), True):
            with self.subTest(created=created), self.assertRaises(ValueError):
                end_process(99999999, created, False)

        for force in ('yes', 1, None):
            with self.subTest(force=force), self.assertRaises(ValueError):
                end_process(99999999, 100.0, force)

        with self.assertRaises(ValueError):
            end_process(99999999, 100.0, False)

        fake_proc = mock.MagicMock()
        fake_proc.create_time.return_value = 100.0
        fake_proc.uids.return_value = SimpleNamespace(real=os.getuid() + 1)
        with mock.patch('pulse.psutil.Process', return_value=fake_proc), self.assertRaises(ValueError):
            end_process(4242, 100.0, False)

    def test_child(self):
        for force in (True, False):
            # Controlled Python test child sleeping locally without shell=True.
            with subprocess.Popen(  # noqa: S603  # nosec B603
                [sys.executable, '-c', 'import time; time.sleep(5)'],
            ) as proc:
                start = psutil.Process(proc.pid).create_time()
                with self.assertRaises(ValueError):
                    end_process(proc.pid, start - 1, force)
                self.assertIsNone(proc.poll())
                end_process(proc.pid, start, force)
                self.assertEqual(proc.wait(timeout=2), -9 if force else -15)

    def test_validate_sample_payload_and_json(self):
        stub = _sample_stub()
        self.assertEqual(validate_sample_payload(stub), stub)
        self.assertEqual(parse_sample_json(json.dumps(stub)), stub)

        for bad_json in ('{"cpu": NaN}', '{"cpu": Infinity}', '[]', '123', '{bad'):
            with self.subTest(bad_json=bad_json), self.assertRaises(ValueError):
                parse_sample_json(bad_json)

        bad_payload = dict(stub, procs=[[1, 'x', 'y', 0.0, 10]])
        with self.assertRaises(ValueError):
            validate_sample_payload(bad_payload)

    def test_stream_remote_samples_bounds_and_timeout(self):
        stub = _sample_stub()
        payload_json = json.dumps(stub)

        # 1) Valid streaming stops cleanly when token is set after first sample.
        token = threading.Event()
        received = []

        def on_sample(item):
            received.append(item)
            token.set()

        stream_remote_samples(
            'yeet',
            token,
            on_sample,
            command_builder=lambda _h: [
                sys.executable,
                '-c',
                f'import sys, time; print({payload_json!r}, flush=True); time.sleep(5)',
            ],
        )
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]['host'], 'test-host')

        # 2) Oversized output line is rejected cleanly.
        with self.assertRaises(ValueError):
            stream_remote_samples(
                'yeet',
                threading.Event(),
                lambda _s: None,
                line_limit=32,
                command_builder=lambda _h: [
                    sys.executable,
                    '-c',
                    'print("x" * 128, flush=True)',
                ],
            )

        # 3) NaN / invalid JSON line is rejected cleanly.
        with self.assertRaises(ValueError):
            stream_remote_samples(
                'yeet',
                threading.Event(),
                lambda _s: None,
                command_builder=lambda _h: [
                    sys.executable,
                    '-c',
                    'print("{\\"cpu\\": NaN}", flush=True)',
                ],
            )

        # 4) Stalled stream triggers timeout and terminates child.
        with self.assertRaises(TimeoutError):
            stream_remote_samples(
                'yeet',
                threading.Event(),
                lambda _s: None,
                read_timeout=0.3,
                command_builder=lambda _h: [
                    sys.executable,
                    '-c',
                    'import time; time.sleep(5)',
                ],
            )

        # 5) Unexpected EOF triggers disconnect RuntimeError.
        with self.assertRaises(RuntimeError):
            stream_remote_samples(
                'yeet',
                threading.Event(),
                lambda _s: None,
                command_builder=lambda _h: [sys.executable, '-c', 'pass'],
            )
