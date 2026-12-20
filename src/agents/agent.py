import threading
import time
from abc import ABC, abstractmethod

from ..mqtt.mqtt_client import MqttClient


class Agent(ABC):
    """Abstract agent. Each agent has its own MQTT client (so its own Last Will)."""

    def __init__(self, agent_id, broker="localhost", port=1883):
        self.id = agent_id
        self.state = {}            # S_t
        self.observation = None    # O_t (a Message or None)
        self.last_action = None    # A_(t-1)
        self.mqtt = MqttClient(agent_id, broker, port)
        self.sensors = []
        self.actuators = []
        self._incoming = None
        self._lock = threading.Lock()  # MQTT callbacks run in another thread

    # ---- life cycle ----
    def subscriptions(self):
        """List of (topic_filter, callback, qos). Overridden by each agent."""
        return []

    def start(self, timeout=3.0):
        for topic, callback, qos in self.subscriptions():
            self.mqtt.subscribe(topic, callback, qos)
        self.mqtt.connect()
        deadline = time.time() + timeout  # wait until the connection is up
        while not self.mqtt.connected and time.time() < deadline:
            time.sleep(0.05)

    def stop(self):
        self.mqtt.disconnect()

    def crash(self):
        self.mqtt.crash()

    # ---- decision cycle ----
    def on_observation(self, msg):
        """MQTT callback: keeps the latest measure."""
        with self._lock:
            self._incoming = msg

    def perceive(self):
        with self._lock:
            self.observation, self._incoming = self._incoming, None

    def update_state(self):
        """S_t = Model(S_(t-1), O_t, A_(t-1))"""
        self.state = self.model(self.state, self.observation, self.last_action)

    def model(self, state, observation, last_action):
        new_state = dict(state)
        if observation is not None and isinstance(observation.value, dict):
            new_state.update(observation.value)
        return new_state

    @abstractmethod
    def decide(self):
        """Returns the chosen Action."""

    def act(self):
        """Publishes the command of self.last_action. Overridden by each agent."""

    def step(self):
        self.perceive()
        self.update_state()
        self.last_action = self.decide()
        self.act()
        return self.last_action