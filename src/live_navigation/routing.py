"""OSRM response parsing and a bundled synthetic route."""
import json
from importlib.resources import files
from uuid import uuid4
import requests
from .geometry import coordinate, cumulative, number, project


def parse_route(raw, source):
    points = [coordinate(p) for p in raw['geometry']['coordinates']]
    if len(points) < 2 or len(points) > 100_000:
        raise ValueError('Route must contain 2–100,000 coordinates.')
    if any(abs(b[0]-a[0]) > 180 for a, b in zip(points, points[1:])):
        raise ValueError('Routes crossing the antimeridian are not supported.')
    lengths = cumulative(points)
    if lengths[-1] <= 0:
        raise ValueError('Route has zero length.')
    maneuvers = []
    for leg in raw.get('legs', []):
        for step in leg.get('steps', []):
            maneuver = step.get('maneuver', {})
            if maneuver.get('type') in ('depart', 'arrive') or not maneuver.get('location'):
                continue
            location = coordinate(maneuver['location'])
            maneuvers.append({'type': str(maneuver.get('type', 'continue')),
                              'modifier': str(maneuver.get('modifier', 'straight')),
                              'name': str(step.get('name', '')),
                              'location': location,
                              'distance_along_m': project(location, points, lengths)['along_m']})
    maneuvers.sort(key=lambda item: item['distance_along_m'])
    maneuvers.append({'type': 'arrive', 'modifier': '', 'name': 'Destination',
                      'location': points[-1], 'distance_along_m': lengths[-1]})
    duration = raw.get('duration')
    return {'route_id': str(uuid4()), 'geometry': points, 'cumulative': lengths,
            'maneuvers': maneuvers, 'distance_m': lengths[-1],
            'duration_s': duration if number(duration) and duration >= 0 else None, 'source': source}


def public_route(route):
    return {key: value for key, value in route.items() if key != 'cumulative' and not key.startswith('_')}


def demo_route():
    raw = json.loads(files('live_navigation').joinpath('fixtures/demo-route.json').read_text())
    return parse_route(raw, 'Synthetic demo')


def osrm_route(base_url, waypoints):
    coords = ';'.join(f'{lon},{lat}' for lon, lat in waypoints)
    response = requests.get(f'{base_url.rstrip("/")}/route/v1/driving/{coords}',
                            params={'overview': 'full', 'geometries': 'geojson', 'steps': 'true'}, timeout=15)
    response.raise_for_status()
    data = response.json()
    if data.get('code') != 'Ok' or not data.get('routes'):
        raise ValueError('Routing service returned no route.')
    return parse_route(data['routes'][0], 'OSRM')
