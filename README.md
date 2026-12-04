# Live navigation toolkit

Display live GNSS positions, plan OSRM routes and replay position traces in a local browser. Includes a synthetic route that works offline with locally bundled map assets.

## Run

Python 3.10 or later:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install .
live-navigation serve
```

Open **http://127.0.0.1:5050**. Select **Load demo**, then **Play replay**. The display shows heading, the next turn, remaining route distance and arrival. The synthetic route is an illustrative shape near Bengaluru; it is not a road route or a recorded vehicle trace. The map starts north-up, with a heading arrow for the position.

The default map uses an offline canvas. Enable **Show OpenStreetMap tiles** for street context. For real routes, send a position, click destinations on the map, and select **Create route**. Without a current position, select at least two stops. **Reset stops** clears pending stops; **Clear route** removes the active route while keeping the latest position. **Follow** keeps the marker in view. Enable **Heading up** to rotate the map with the current heading. The compass points north in either mode.

## Position input and replay

Post WGS84 longitude and latitude in degrees, with optional heading in degrees clockwise from north:

```sh
curl -X POST http://127.0.0.1:5050/update_gnss \
  -H 'Content-Type: application/json' \
  -d '{"lon":77.6000,"lat":12.9700,"yaw":90}'
```

Omitted heading is estimated from movement greater than 0.5 metres, otherwise the last heading is retained. Input drives navigation on the server; a browser does not have to be open.

Replay from another terminal:

```sh
live-navigation replay --demo --interval 0.2
live-navigation replay --file positions.ndjson --url http://127.0.0.1:5050 --interval 0.1
```

Each nonblank NDJSON line is an object with `lon`, `lat`, and optional `yaw`. Samples are validated before playback, then sent at a fixed interval. `--demo` loads the bundled synthetic route first. File replay uses the currently active route, if any; timestamps are not used for scheduling. A sample trace is bundled under `src/live_navigation/fixtures/positions.ndjson`.

## eCAL GNSS bridge

Install the optional eCAL 6.1 integration on a platform supported by the
[Eclipse eCAL Python SDK](https://eclipse-ecal.github.io/ecal/v6.1/getting_started/howto/setup/python.html).
Start the server, then run the bridge from a separate terminal:

```sh
python -m pip install '.[ecal]'
live-navigation bridge --topic gnss --url http://127.0.0.1:5050
```

The bridge subscribes to `autonome.Pose` messages using the public schema.
It forwards WGS84 coordinates and converts yaw from radians to degrees before
posting the latest position to `/update_gnss`. The HTTP and offline replay
workflows run with the base installation.

## Routing

The default OSRM base URL is `https://router.project-osrm.org`. Use your own OSRM server:

```sh
live-navigation serve --osrm-url http://127.0.0.1:5000
# Alternatively: OSRM_URL=http://127.0.0.1:5000 live-navigation serve
```

Route creation calls `/route/v1/driving` with GeoJSON geometry and maneuver steps. Route coordinates are sent to the configured service. Optional street tiles are fetched from OpenStreetMap; the offline demo makes neither request. Respect the routing and tile providers’ usage policies for shared deployments.

```sh
curl -X POST http://127.0.0.1:5050/route \
  -H 'Content-Type: application/json' \
  -d '{"waypoints":[[77.6000,12.9700],[77.6040,12.9720]]}'
curl http://127.0.0.1:5050/nav_cmd
```

API coordinates use **[longitude, latitude]**. The supported latitude range is −85° to 85°.

| Endpoint | Purpose |
| --- | --- |
| `POST /demo` | Activate the synthetic route and its initial position |
| `POST /route` | Activate an OSRM route from 2–25 `waypoints`, or `origin` and `destination` |
| `POST /update_gnss` | Update `lon`, `lat` and optional `yaw` |
| `POST /position` | Same input, or `position: [lon,lat]`; optional `route_id` guards against stale replay |
| `GET /latest_position` | Latest position and heading |
| `GET /nav_cmd` | Status, next turn and distances in metres |
| `GET /state` | Route, position and navigation snapshot for the UI |
| `GET /health` | Health and active route ID |
| `POST /clear_route` | Clear the active route |

Navigation statuses are `idle`, `waiting`, `success`, `off_route`, and `arrived`. Distances follow route geometry. Positions more than 30 metres from the route are off route. Arrival requires both remaining route distance and actual distance to the endpoint to be at most 5 metres. Use **Create route** to reroute manually or start the server with
`live-navigation serve --auto-reroute`. With automatic rerouting enabled,
an off-route position requests a replacement OSRM route through the
remaining waypoints. A routing error preserves the active route. Synthetic
demo replay stays offline.

One process serves one shared, in-memory session. Restarting clears it. It binds to localhost by default and has no authentication. The nearest-segment projection is intended for local traces; it does not resolve ambiguous crossings, stacked roads, loops or antimeridian routes. This is a replay and display tool, not a vehicle controller.

## Development

```sh
python -m pip install '.[test]'
python -m pytest
python -m build
```

Tests cover replay to arrival, large position jumps, off-route behavior, input validation, state isolation and the OSRM HTTP contract. See [NOTICE.md](NOTICE.md) for provenance and bundled third-party terms.

## License

Project-owned code is available under the [MIT License](LICENSE).
