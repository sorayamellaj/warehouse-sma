import paho.mqtt.client as mqtt

from .message import Message


class MqttClient:
    def __init__(self, client_id, broker="localhost", port=1883, keepalive=10):
        self.client_id = client_id
        self.broker = broker
        self.port = port
        self.keepalive = keepalive
        self.connected = False
        self.callbacks = {}  # filtre de topic -> (callback, qos)
        self.status_topic = f"sma/agent/{client_id}/statut"

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

        # LWT : publié par le broker si l'agent tombe sans DISCONNECT
        self.set_lwt(self.status_topic, Message(client_id, "offline", "state").to_json())

    def set_lwt(self, topic, payload):
        self.client.will_set(topic, payload, qos=1, retain=True)

    def connect(self):
        self.client.connect(self.broker, self.port, self.keepalive)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print("MQTT connection failed:", reason_code)
            return
        self.connected = True
        self.publish(self.status_topic, Message(self.client_id, "online", "state"), qos=1, retain=True)
        for topic, (_, qos) in self.callbacks.items():  # réabonnement après reconnexion
            self.client.subscribe(topic, qos=qos)

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.connected = False

    def publish(self, topic, msg, qos=1, retain=False):
        return self.client.publish(topic, msg.to_json(), qos=qos, retain=retain)

    def subscribe(self, topic, callback, qos=1):
        self.callbacks[topic] = (callback, qos)
        self.client.subscribe(topic, qos=qos)

    def on_message(self, client, userdata, msg):
        try:
            message = Message.from_json(msg.payload.decode(), topic=msg.topic)
        except (UnicodeDecodeError, ValueError, KeyError) as error:
            print("Invalid MQTT message:", error)
            return
        for sub, (callback, _) in self.callbacks.items():
            if mqtt.topic_matches_sub(sub, msg.topic):  # gère + et #
                callback(message)

    def disconnect(self):
        """Arrêt propre : l'agent publie lui-même offline."""
        info = self.publish(self.status_topic, Message(self.client_id, "offline", "state"), retain=True)
        info.wait_for_publish()
        self.client.disconnect()  # before loop_stop: otherwise loop_stop waits for the 1 s timeout of the network loop
        self.client.loop_stop()

    def crash(self):
        """Simule une panne (sequence_error) : socket coupée sans DISCONNECT, donc le broker publie le LWT."""
        self.client.loop_stop()
        self.client._sock.close()