"""Server and HTTP trace replay commands."""
import argparse
import json
import math
import time
from importlib.resources import files
from pathlib import Path
import requests
from .app import create_app
from .geometry import coordinate, number


def positive(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError('Must be finite and greater than zero.')
    return result


def main():
    parser = argparse.ArgumentParser(description='Local GNSS navigation display and replay')
    commands = parser.add_subparsers(dest='command', required=True)
    serve = commands.add_parser('serve', help='Start the browser UI and HTTP API')
    serve.add_argument('--host', default='127.0.0.1')
    serve.add_argument('--port', type=int, default=5050)
    serve.add_argument('--osrm-url', default=None)
    serve.add_argument('--auto-reroute', action='store_true', help='Replan a live OSRM route when a position leaves it')
    replay = commands.add_parser('replay', help='Send NDJSON positions over HTTP')
    source = replay.add_mutually_exclusive_group(required=True)
    source.add_argument('--demo', action='store_true', help='Load the synthetic route and replay its positions')
    source.add_argument('--file', type=Path, help='NDJSON objects containing lon, lat and optional yaw')
    replay.add_argument('--url', default='http://127.0.0.1:5050')
    replay.add_argument('--interval', type=positive, default=0.2, help='Seconds between samples')
    bridge = commands.add_parser('bridge', help='Forward eCAL Pose messages to the navigation server')
    bridge.add_argument('--topic', default='gnss')
    bridge.add_argument('--url', default='http://127.0.0.1:5050')
    args = parser.parse_args()
    try:
        if args.command == 'serve':
            create_app(args.osrm_url, auto_reroute=args.auto_reroute).run(host=args.host, port=args.port, debug=False, threaded=True)
            return
        if args.command == 'bridge':
            from .gnss_bridge import bridge as run_bridge

            run_bridge(args.topic, args.url)
            return
        text = files('live_navigation').joinpath('fixtures/positions.ndjson').read_text() if args.demo else args.file.read_text()
        samples = []
        for index, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            sample = json.loads(line)
            if not isinstance(sample, dict):
                raise ValueError(f'Line {index}: expected a JSON object.')
            coordinate([sample.get('lon'), sample.get('lat')])
            if sample.get('yaw') is not None and not number(sample['yaw']):
                raise ValueError(f'Line {index}: yaw must be finite.')
            samples.append({key: sample[key] for key in ('lon', 'lat', 'yaw') if key in sample})
        if not samples:
            raise ValueError('Trace contains no positions.')
        base = args.url.rstrip('/')
        route_id = None
        with requests.Session() as session:
            if args.demo:
                response = session.post(f'{base}/demo', json={}, timeout=20)
                response.raise_for_status()
                route_id = response.json()['route_id']
            for index, sample in enumerate(samples):
                payload = dict(sample, route_id=route_id) if route_id else sample
                response = session.post(f'{base}/update_gnss', json=payload, timeout=20)
                response.raise_for_status()
                if index < len(samples)-1:
                    time.sleep(args.interval)
        print(f'Replayed {len(samples)} positions to {base}.')
    except (RuntimeError, ValueError, OSError, requests.RequestException) as error:
        parser.exit(1, f'{error}\n')
    except KeyboardInterrupt:
        parser.exit(130, 'Stopped.\n')


if __name__ == '__main__':
    main()
