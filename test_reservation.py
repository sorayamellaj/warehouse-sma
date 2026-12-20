import time

from src.agents import AGVAgent, AisleAgent, Sensor
from src.knowledge import KnowledgeBase
from src.mqtt.mqtt_client import MqttClient

kb = KnowledgeBase()
aisles = [AisleAgent(seg, kb) for seg in kb.get_layout().segments]
for a in aisles:
    a.start()
time.sleep(1)

# agv1 goes v0 -> v3, agv2 goes the other way (v3 -> v0): they meet on s2
agv1 = AGVAgent("agv1", kb, position="v0")
agv2 = AGVAgent("agv2", kb, position="v3")
agv1.start()
agv2.start()
time.sleep(1.5)
agv1.assign_order({"id": "o1", "origin": "v0", "destination": "v3", "priority": "express"})
agv2.assign_order({"id": "o2", "origin": "v3", "destination": "v0", "priority": "normal"})

print("--- round 1 ---")
for agv in (agv1, agv2):
    ok = agv.improve()
    print(agv.id, "improved:", ok, "| plan:", agv.plan.reservations, "| wait:", agv.plan.wait_time,
          "| U =", round(agv.evaluate(agv.plan), 2))

print("--- round 2 (equilibrium if nobody improves) ---")
print("agv1 improved:", agv1.improve(), "| agv2 improved:", agv2.improve())

time.sleep(0.5)
for a in aisles:
    print(a.segment_id, a.reservations)

print("--- agv2 dies inside s2 ---")
sensor_mqtt = MqttClient("agv2_sensor")
sensor_mqtt.connect()
time.sleep(0.5)
sensor = Sensor("agv2", "warehouse/agv/agv2/pose", sensor_mqtt,
                lambda: {"node": None, "segment": "s2", "battery": 90, "slot": 3})
sensor.publish()
time.sleep(0.5)
agv2.crash()
time.sleep(1.5)
s2 = next(a for a in aisles if a.segment_id == "s2")
print("s2 blocked:", s2.blocked, "| s2 reservations:", s2.reservations)
print("agv1 knows blocked segments:", agv1.blocked)

agv1.stop()
sensor_mqtt.disconnect()
for a in aisles:
    a.stop()