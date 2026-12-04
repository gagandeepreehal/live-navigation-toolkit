import math
from threading import Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from live_navigation.app import create_app

@pytest.fixture
def client():
    return create_app().test_client()

def test_demo_replay_updates_navigation_without_browser(client):
    route = client.post('/demo', json={}).get_json()
    assert len(route['geometry']) > 10
    remaining = []
    for lon, lat in route['geometry']:
        response = client.post('/update_gnss', json={'lon': lon, 'lat': lat, 'yaw': 75})
        assert response.status_code == 200
        remaining.append(client.get('/nav_cmd').get_json()['destination_m'])
    assert remaining[0] > 100
    assert all(b <= a + 0.01 for a, b in zip(remaining, remaining[1:]))
    assert client.get('/nav_cmd').get_json()['status'] == 'arrived'
    assert client.get('/latest_position').get_json()['yaw'] == 75

def test_projection_handles_large_gnss_jump(client):
    route = client.post('/demo').get_json()
    lon, lat = route['geometry'][-2]
    client.post('/update_gnss', json={'lat': lat, 'lon': lon})
    nav = client.get('/nav_cmd').get_json()
    assert nav['destination_m'] < 25
    assert nav['status'] == 'success'

def test_off_route_is_not_arrival(client):
    route = client.post('/demo').get_json()
    lon, lat = route['geometry'][-1]
    client.post('/update_gnss', json={'lon': lon + .001, 'lat': lat})
    assert client.get('/nav_cmd').get_json()['status'] == 'off_route'

@pytest.mark.parametrize('payload', [None, [], {}, {'lat': 91, 'lon': 0}, {'lat': True, 'lon': 0}, {'lat': '12', 'lon': 77}, {'lat': 12, 'lon': math.nan}, {'lat': 12, 'lon': 77, 'yaw': math.inf}])
def test_invalid_position_does_not_change_state(client, payload):
    client.post('/update_gnss', json={'lat': 12, 'lon': 77})
    assert client.post('/update_gnss', json=payload, content_type='application/json').status_code == 400
    assert client.get('/latest_position').get_json()['lat'] == 12

def test_clear_resets_status_and_route(client):
    client.post('/demo')
    assert client.get('/health').get_json()['active_route_id']
    client.post('/clear_route')
    assert client.get('/nav_cmd').get_json()['status'] == 'idle'
    assert client.get('/state').get_json()['route'] is None

def test_app_instances_have_independent_state(client):
    client.post('/demo')
    assert create_app().test_client().get('/state').get_json()['route'] is None

def test_osrm_route_via_real_local_http():
    class Router(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path.startswith('/route/v1/driving/77.0,12.0;77.001,12.001?')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"code":"Ok","routes":[{"distance":160,"duration":30,"geometry":{"coordinates":[[77,12],[77.001,12],[77.001,12.001]]},"legs":[{"steps":[{"name":"Example Road","maneuver":{"type":"turn","modifier":"left","location":[77.001,12]}}]}]}]}')
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Router)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        c = create_app(osrm_url=f'http://127.0.0.1:{server.server_port}').test_client()
        response = c.post('/route', json={'waypoints': [[77, 12], [77.001, 12.001]]})
        assert response.status_code == 200
        c.post('/update_gnss', json={'lon': 77.0005, 'lat': 12})
        nav = c.get('/nav_cmd').get_json()
        assert nav['turn_type'] == 'left'
        assert 50 < nav['turn_m'] < 60
        assert 160 < nav['destination_m'] < 170
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

def test_osrm_unavailable_preserves_active_demo():
    c = create_app(osrm_url='http://127.0.0.1:1').test_client()
    route = c.post('/demo').get_json()
    assert c.post('/route', json={'waypoints': [[77,12],[77.001,12.001]]}).status_code == 502
    assert c.get('/state').get_json()['route']['route_id'] == route['route_id']

@pytest.mark.parametrize('payload', [[], {}, {'waypoints': [[0, 0]]}, {'waypoints': [[181, 0], [0, 0]]}])
def test_bad_route_request(client, payload):
    assert client.post('/route', json=payload).status_code == 400


def test_opt_in_reroute_preserves_remaining_unvisited_waypoints(monkeypatch):
    from live_navigation.routing import parse_route

    calls = []

    def route_for_waypoints(_, waypoints):
        calls.append(waypoints)
        return parse_route({'geometry': {'coordinates': waypoints}}, 'OSRM')

    monkeypatch.setattr('live_navigation.app.osrm_route', route_for_waypoints)
    start, passed, remaining, destination = [[77.0, 12.0], [77.001, 12.0], [77.003, 12.0], [77.004, 12.0]]
    position = [77.002, 12.001]
    client = create_app(auto_reroute=True).test_client()
    original = client.post('/route', json={'waypoints': [start, passed, remaining, destination]}).get_json()
    result = client.post('/position', json={'position': position, 'route_id': original['route_id']}).get_json()
    assert result['status'] == 'success'
    assert result['rerouted']
    assert calls[-1] == [position, remaining, destination]
    assert client.get('/health').get_json()['active_route_id'] == result['new_route_id']
    assert client.get('/state').get_json()['route']['geometry'] == [position, remaining, destination]
    assert client.post('/position', json={'position': position, 'route_id': original['route_id']}).status_code == 404


def test_failed_reroute_keeps_route_and_backs_off(monkeypatch):
    from live_navigation.routing import parse_route
    import requests

    calls = []

    def route_for_waypoints(_, waypoints):
        calls.append(waypoints)
        if len(calls) > 1:
            raise requests.ConnectionError('router unavailable')
        return parse_route({'geometry': {'coordinates': waypoints}}, 'OSRM')

    monkeypatch.setattr('live_navigation.app.osrm_route', route_for_waypoints)
    client = create_app(auto_reroute=True).test_client()
    original = client.post('/route', json={'waypoints': [[77, 12], [77.004, 12]]}).get_json()
    for _ in range(2):
        result = client.post('/position', json={'position': [77.002, 12.001]}).get_json()
        assert result['status'] == 'off_route'
    assert len(calls) == 2
    assert client.get('/health').get_json()['active_route_id'] == original['route_id']
