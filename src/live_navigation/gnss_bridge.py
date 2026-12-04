"""Forward the public eCAL Pose message to the navigation HTTP API."""

from collections import deque
from functools import lru_cache
from importlib.resources import files
import math
import sys
import time

import requests

from .geometry import coordinate, number


@lru_cache(maxsize=1)
def pose_message_type():
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory, timestamp_pb2

    descriptor = files('live_navigation').joinpath('schemas/Pose.protoset').read_bytes()
    definitions = descriptor_pb2.FileDescriptorSet.FromString(descriptor)
    pool = descriptor_pool.DescriptorPool()
    pool.AddSerializedFile(timestamp_pb2.DESCRIPTOR.serialized_pb)
    for definition in definitions.file:
        pool.Add(definition)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName('autonome.Pose'))


def position_from_pose(pose):
    if not pose.HasField('lat_lon_ht'):
        raise ValueError('Pose does not contain a geographic position.')
    geographic = pose.lat_lon_ht
    lon, lat = coordinate([geographic.longitude_deg, geographic.latitude_deg])
    position = {'lon': lon, 'lat': lat}
    if pose.HasField('orientation') and number(pose.orientation.yaw_rad):
        position['yaw'] = math.degrees(pose.orientation.yaw_rad % math.tau)
    return position


def bridge(topic, url):
    try:
        import ecal.nanobind_core as ecal
        from ecal.msg.proto.core import Subscriber
        pose_type = pose_message_type()
    except ImportError as error:
        raise ValueError('Install live-navigation-toolkit[ecal] to use the eCAL 6.1 bridge.') from error

    if not ecal.initialize('live-navigation-gnss-bridge'):
        raise RuntimeError('Could not initialize eCAL.')

    # Keep the latest position while the main thread performs HTTP I/O.
    pending = deque(maxlen=1)

    def receive(_, packet):
        try:
            pending.append(position_from_pose(packet.message))
        except ValueError:
            pass

    subscriber = None
    try:
        subscriber = Subscriber(pose_type, topic)
        subscriber.set_receive_callback(receive)
        print(f'Listening for autonome.Pose on {topic}.', flush=True)
        with requests.Session() as session:
            last_error = None
            while ecal.ok():
                if not pending:
                    time.sleep(0.02)
                    continue
                try:
                    response = session.post(f'{url.rstrip("/")}/update_gnss', json=pending.pop(), timeout=2)
                    response.raise_for_status()
                    last_error = None
                except requests.RequestException as error:
                    message = str(error)
                    if message != last_error:
                        print(f'GNSS delivery failed: {message}', file=sys.stderr)
                        last_error = message
                    time.sleep(0.2)
    finally:
        if subscriber is not None:
            subscriber.remove_receive_callback()
            del subscriber
        ecal.finalize()
