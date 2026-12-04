"""Distances and nearest-segment projection for local navigation traces."""
import math

RADIUS_M = 6_371_000


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def coordinate(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError('Coordinates must be [longitude, latitude].')
    lon, lat = value
    if not number(lon) or not number(lat) or not -180 <= lon <= 180 or not -85 <= lat <= 85:
        raise ValueError('Use finite longitude [-180,180] and latitude [-85,85].')
    return [float(lon), float(lat)]


def distance(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 2 * RADIUS_M * math.asin(math.sqrt(min(1, max(0, h))))


def cumulative(points):
    result = [0.0]
    for a, b in zip(points, points[1:]):
        result.append(result[-1] + distance(a, b))
    return result


def project(point, points, lengths):
    """Scan segments, avoiding the original forward-window jump limitation.

    A local equirectangular plane approximates each segment. Intended for
    local routes away from the poles and antimeridian, not map matching.
    """
    scale_x = math.pi / 180 * RADIUS_M * math.cos(math.radians(point[1]))
    scale_y = math.pi / 180 * RADIUS_M
    best = None
    for i, (a, b) in enumerate(zip(points, points[1:])):
        ax, ay = (a[0]-point[0])*scale_x, (a[1]-point[1])*scale_y
        dx, dy = (b[0]-a[0])*scale_x, (b[1]-a[1])*scale_y
        denominator = dx*dx + dy*dy
        t = max(0, min(1, -(ax*dx+ay*dy)/denominator)) if denominator else 0
        offset = math.hypot(ax+t*dx, ay+t*dy)
        if best is None or offset < best['offset_m']:
            best = {'offset_m': offset, 'along_m': lengths[i] + t*(lengths[i+1]-lengths[i]),
                    'point': [a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1])], 'segment': i}
    return best


def bearing(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    x = math.sin(lon2-lon1)*math.cos(lat2)
    y = math.cos(lat1)*math.sin(lat2)-math.sin(lat1)*math.cos(lat2)*math.cos(lon2-lon1)
    return math.degrees(math.atan2(x, y)) % 360
