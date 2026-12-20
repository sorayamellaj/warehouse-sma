import time

from src.mqtt.message import Message
from src.mqtt.mqtt_client import MqttClient

received = []

watcher = MqttClient("watcher")
watcher.subscribe("warehouse/agv/+/pose", lambda m: received.append(("pose", m.topic, m.source, m.value)), qos=0)
watcher.subscribe("sma/agent/+/statut", lambda m: received.append(("statut", m.topic, m.source, m.value)))
watcher.connect()
time.sleep(1)

agv = MqttClient("agv07")
agv.connect()
time.sleep(1)
agv.publish("warehouse/agv/agv07/pose",
            Message("agv07", {"x": 12.5, "y": 4.0, "battery": 46}, {"x": "m", "y": "m", "battery": "%"}), qos=0)
time.sleep(1)

print("--- agv07 crashes (no DISCONNECT) ---")
agv.crash()
time.sleep(3)

for r in received:
    print(r)

ok_pose = any(r[0] == "pose" and r[1] == "warehouse/agv/agv07/pose" for r in received)
ok_lwt = any(r[0] == "statut" and r[2] == "agv07" and r[3] == "offline" for r in received)
print("POSE OK" if ok_pose else "POSE FAIL", "|", "LWT OK" if ok_lwt else "LWT FAIL")
watcher.disconnect()