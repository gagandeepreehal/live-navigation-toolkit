"""A single-session local navigation server; input updates drive navigation."""
import os
from threading import RLock
from time import monotonic
from urllib.parse import urlsplit
import requests
from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from .geometry import bearing, coordinate, distance, number, project
from .routing import demo_route, osrm_route, public_route


ROUTING_ERRORS = (requests.RequestException, ValueError, KeyError, TypeError, IndexError)
OFF_ROUTE_METRES = 30


def create_app(osrm_url=None, *, auto_reroute=False):
    app = Flask(__name__, static_folder='static')
    app.config['MAX_CONTENT_LENGTH'] = 64 * 1024
    router = osrm_url or os.environ.get('OSRM_URL', 'https://router.project-osrm.org')
    parsed = urlsplit(router)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError('OSRM_URL must be an HTTP(S) base URL without query or fragment.')
    lock = RLock()
    state = {'route': None, 'position': None}

    def navigation():
        route, pos = state['route'], state['position']
        result = {'status': 'idle', 'turn_type': None, 'turn_m': None, 'destination_m': None,
                  'message': 'Create a route or load the demo.', 'offset_m': None}
        if route is None:
            return result
        if pos is None:
            return dict(result, status='waiting', message='Waiting for a position.')
        point = [pos['lon'], pos['lat']]
        projection = project(point, route['geometry'], route['cumulative'])
        along = projection['along_m']
        remaining = max(0.0, route['distance_m'] - along)
        next_turn = next((m for m in route['maneuvers'] if m['distance_along_m'] > along + 1), route['maneuvers'][-1])
        off_route = projection['offset_m'] > OFF_ROUTE_METRES
        arrived = not off_route and remaining <= 5 and distance(point, route['geometry'][-1]) <= 5
        status = 'off_route' if off_route else 'arrived' if arrived else 'success'
        turn_type = 'arrive' if next_turn['type'] == 'arrive' else next_turn['modifier'] or next_turn['type']
        return {'status': status, 'turn_type': turn_type, 'turn_m': max(0, next_turn['distance_along_m'] - along),
                'destination_m': remaining, 'offset_m': projection['offset_m'],
                'projected_point': projection['point'],
                'message': 'Position is away from the route.' if off_route else 'Arrived at destination.' if arrived else next_turn['name'] or next_turn['type']}

    def plan(waypoints):
        route = osrm_route(router, waypoints)
        route['_stops'] = [
            (point, project(point, route['geometry'], route['cumulative'])['along_m'])
            for point in waypoints
        ]
        route['_reroute_after'] = 0
        route['_rerouting'] = False
        return route

    def body():
        value = request.get_json(silent=True)
        if not isinstance(value, dict):
            raise ValueError('Send a JSON object.')
        return value

    def install(route, position=None):
        with lock:
            state['route'] = route
            if position is not None:
                state['position'] = position
            return jsonify(public_route(route))

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.get('/')
    def index():
        return app.send_static_file('index.html')

    @app.post('/demo')
    def demo():
        route = demo_route()
        first, second = route['geometry'][:2]
        return install(route, {'lon': first[0], 'lat': first[1], 'yaw': bearing(first, second)})

    @app.post('/route')
    def route():
        data = body()
        waypoints = data.get('waypoints')
        if waypoints is None and 'origin' in data and 'destination' in data:
            waypoints = [data['origin'], data['destination']]
        if not isinstance(waypoints, list) or not 2 <= len(waypoints) <= 25:
            raise ValueError('Supply 2–25 waypoints as [longitude, latitude].')
        waypoints = [coordinate(p) for p in waypoints]
        try:
            planned = plan(waypoints)
        except ROUTING_ERRORS:
            return jsonify(error='Routing service unavailable or returned an invalid route.'), 502
        return install(planned)

    @app.post('/position')
    @app.post('/update_gnss')
    def position():
        data = body()
        lon, lat = coordinate(data.get('position', [data.get('lon'), data.get('lat')]))
        yaw = data.get('yaw')
        if yaw is not None and not number(yaw):
            raise ValueError('Yaw must be a finite angle in degrees clockwise from north.')
        with lock:
            route = state['route']
            if 'route_id' in data and (route is None or data['route_id'] != route['route_id']):
                return jsonify(error='Unknown active route_id.'), 404
            if yaw is None and state['position']:
                previous = state['position']
                a = [previous['lon'], previous['lat']]
                yaw = bearing(a, [lon, lat]) if distance(a, [lon, lat]) >= 0.5 else previous['yaw']
            state['position'] = {'lon': lon, 'lat': lat, 'yaw': (yaw or 0) % 360}
            result = navigation()
            if (not auto_reroute or result['status'] != 'off_route' or '_stops' not in route
                    or route['_rerouting'] or monotonic() < route['_reroute_after']):
                return jsonify(result)

            along = route['distance_m'] - result['destination_m']
            remaining = [point for point, projected in route['_stops'][1:-1] if projected > along + 5]
            remaining.append(route['_stops'][-1][0])
            route['_rerouting'] = True
            route['_reroute_after'] = monotonic() + 5

        try:
            updated = plan([[lon, lat], *remaining])
        except ROUTING_ERRORS:
            updated = None

        with lock:
            route['_rerouting'] = False
            if updated is not None and state['route'] is route:
                position = state['position']
                point = [position['lon'], position['lat']]
                offset = project(point, updated['geometry'], updated['cumulative'])['offset_m']
                if offset <= OFF_ROUTE_METRES or distance(point, [lon, lat]) <= OFF_ROUTE_METRES:
                    updated['_reroute_after'] = route['_reroute_after']
                    state['route'] = updated
                    return jsonify(dict(navigation(), rerouted=True, new_route_id=updated['route_id']))
            return jsonify(navigation())

    @app.get('/latest_position')
    def latest():
        with lock:
            return jsonify(state['position'] or {'lat': None, 'lon': None, 'yaw': None})

    @app.get('/nav_cmd')
    def command():
        with lock:
            return jsonify(navigation())

    @app.get('/state')
    def snapshot():
        with lock:
            return jsonify(route=public_route(state['route']) if state['route'] else None,
                           position=state['position'], navigation=navigation())

    @app.get('/health')
    def health():
        with lock:
            return jsonify(status='ok', active_route_id=state['route']['route_id'] if state['route'] else None)

    @app.post('/clear_route')
    def clear():
        with lock:
            state['route'] = None
            return jsonify(status='ok')

    return app
