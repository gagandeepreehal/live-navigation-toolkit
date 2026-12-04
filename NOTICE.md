# Provenance and third-party notices

This standalone implementation extracts the HTTP position input, OSRM route display and navigation replay workflow from Minus Zero’s private navigation prototype, reviewed at commit `870c66b4a5bf367d94ee6243dfbf4e429416148e`.

The original display identifies “Copyright © 2025 Minus Zero Robotics Pvt. Ltd.” That attribution is retained here as provenance. The standalone implementation is available under the [MIT License](LICENSE).

The package replaces the original global navigation state and frontend-driven progress updates with an application factory and server-computed navigation. It provides validated generic HTTP input, fixed-interval NDJSON replay, a synthetic route fixture, installable entry points, and a locally served browser display. The independently written optional eCAL bridge uses the published
`autonome.Pose` definition and forwards it through the same HTTP input. The
source and packed descriptor are under `src/live_navigation/schemas/`.
[Published Pose schema](https://github.com/gagandeepreehal/map-labelling-toolkit/blob/a015c7a8976698405ea0e20008caa995ecb00486/schemas/Pose.proto)

Regenerate the descriptor from the schema directory with
`protoc --proto_path=. --descriptor_set_out=Pose.protoset Pose.proto`.
The `google/protobuf/timestamp.proto` import is supplied by the Protobuf toolchain.
[Protobuf license](https://github.com/protocolbuffers/protobuf/blob/main/LICENSE)

## Leaflet 1.9.4

The browser vendors Leaflet JavaScript, CSS and marker/layer images under `src/live_navigation/static/vendor/`. Leaflet is copyright © 2010–2023 Volodymyr Agafonkin and © 2010–2011 CloudMade, distributed under the BSD 2-Clause license. The complete license is bundled as `static/vendor/LICENSE.leaflet`.

Source: https://github.com/Leaflet/Leaflet/tree/v1.9.4
Distribution: https://unpkg.com/leaflet@1.9.4/

OpenStreetMap tiles are optional network content and are not bundled. Tile attribution is shown when enabled. The bundled synthetic fixture contains no OpenStreetMap data.

## Leaflet rotation

The standalone interface bundles `@tomickigrzegorz/leaflet-rotate` 0.3.0
under the MIT license. Its copyright notice is included as
`static/vendor/LICENSE.leaflet-rotate`.
[Upstream package](https://www.npmjs.com/package/@tomickigrzegorz/leaflet-rotate/v/0.3.0)
