from ..mqtt.message import Message


class Sensor:
    """Publishes measurements on a topic (e.g. warehouse/agv/{id}/pose)."""

    def __init__(self, sensor_id, topic, mqtt, read_fn, unit=None, qos=0):
        self.sensor_id = sensor_id
        self.topic = topic
        self.mqtt = mqtt
        self.read_fn = read_fn  # function returning the current value (dict)
        self.unit = unit
        self.qos = qos

    def read(self):
        return Message(self.sensor_id, self.read_fn(), self.unit)

    def publish(self):
        self.mqtt.publish(self.topic, self.read(), qos=self.qos)


class Actuator:
    """Receives commands, applies them, and publishes its real state (retained)."""

    def __init__(self, actuator_id, cmd_topic, state_topic, mqtt, apply_fn, state_fn):
        self.actuator_id = actuator_id
        self.cmd_topic = cmd_topic
        self.state_topic = state_topic
        self.mqtt = mqtt
        self.apply_fn = apply_fn  # function(command_value)
        self.state_fn = state_fn  # function returning the real state (dict)
        self.mqtt.subscribe(cmd_topic, self.apply, qos=1)

    def apply(self, command):
        self.apply_fn(command.value)
        self.publish_status()

    def publish_status(self):
        self.mqtt.publish(self.state_topic, Message(self.actuator_id, self.state_fn()), qos=1, retain=True)