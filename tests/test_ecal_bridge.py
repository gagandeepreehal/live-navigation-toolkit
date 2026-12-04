import math
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time

import pytest
import requests
from werkzeug.serving import make_server

from live_navigation.app import create_app
from live_navigation.gnss_bridge import pose_message_type, position_from_pose


def test_pose_wire_payload_converts_radians_to_navigation_heading():
    pose_type = pose_message_type()
    assert pose_type.DESCRIPTOR.full_name == 'autonome.Pose'
    pose = pose_type()
    pose.lat_lon_ht.latitude_deg = 12.97
    pose.lat_lon_ht.longitude_deg = 77.6
    pose.orientation.yaw_rad = -math.pi / 2
    decoded = pose_type.FromString(pose.SerializeToString())
    assert position_from_pose(decoded) == {'lat': 12.97, 'lon': 77.6, 'yaw': 270.0}
    pose.ClearField('orientation')
    assert position_from_pose(pose) == {'lat': 12.97, 'lon': 77.6}
    pose.lat_lon_ht.latitude_deg = math.nan
    with pytest.raises(ValueError):
        position_from_pose(pose)


def test_live_ecal_pose_reaches_navigation(monkeypatch, tmp_path):
    ecal = pytest.importorskip('ecal.nanobind_core')
    (tmp_path / 'ecal.yaml').write_text(
        'communication_mode: local\nregistration:\n  loopback: true\n  local:\n    transport_type: shm\n'
    )
    monkeypatch.setenv('ECAL_DATA', str(tmp_path))
    server = make_server('127.0.0.1', 0, create_app())
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    base = f'http://127.0.0.1:{server.server_port}'
    topic = f'live-navigation/test/{os.getpid()}'
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    with subprocess.Popen(
        [sys.executable, '-m', 'live_navigation.cli', 'bridge', '--url', base, '--topic', topic],
        env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as bridge:
        assert ecal.initialize('livenav-test-publisher')
        publisher = None
        try:
            publisher = ecal.Publisher(topic)
            pose = pose_message_type()()
            pose.lat_lon_ht.latitude_deg = 12.97
            pose.lat_lon_ht.longitude_deg = 77.6
            pose.orientation.yaw_rad = math.pi / 2
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and bridge.poll() is None:
                publisher.send(pose.SerializeToString())
                if requests.get(f'{base}/latest_position', timeout=2).json()['yaw'] == 90.0:
                    break
                time.sleep(0.1)
            else:
                pytest.fail('eCAL Pose did not reach the live navigation HTTP session')
        finally:
            publisher = None
            ecal.finalize()
            bridge.terminate()
            try:
                bridge.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                bridge.kill()
                bridge.communicate()
            server.shutdown()
            server.server_close()
            server_thread.join()


def test_bridge_cli_routes_topic_and_url_without_loading_ecal(monkeypatch):
    from live_navigation import cli, gnss_bridge

    received = []
    monkeypatch.setattr(gnss_bridge, 'bridge', lambda *args: received.append(args))
    monkeypatch.setattr(sys, 'argv', ['live-navigation', 'bridge', '--topic', 'gnss-lab',
                                     '--url', 'http://127.0.0.1:5051'])
    cli.main()
    assert received == [('gnss-lab', 'http://127.0.0.1:5051')]
