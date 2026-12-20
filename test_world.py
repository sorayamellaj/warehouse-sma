import time

from src.knowledge import KnowledgeBase
from src.mqtt.message import Message
from src.mqtt.mqtt_client import MqttClient
from src.simulation.world import World

kb = KnowledgeBase()
planner = MqttClient("test_planner")  # plays the role of the agents: it only sends commands through MQTT
planner.connect()
time.sleep(0.5)


def run(title, route1, route2):
    world = World(kb.get_layout())
    world.add_robot("agv1", "v0")
    world.add_robot("agv2", "v3")
    time.sleep(0.5)
    for rid, route in (("agv1", route1), ("agv2", route2)):
        planner.publish(f"warehouse/agv/{rid}/cmd", Message(rid, {"kind": "move", "route": route}), qos=1)
    print(title, "| commands missing:", world.wait_for_commands(["agv1", "agv2"]))
    world.begin_wave(["agv1", "agv2"])
    result = world.run_wave(["agv1", "agv2"])
    print("  deadlocks:", result["deadlocks"], "| wave ticks:", result["ticks"])
    for rid, r in result["robots"].items():
        print("  ", rid, r)
    world.close()
    time.sleep(0.5)


# agv1 goes v0 -> v3 and agv2 goes v3 -> v0: they meet in aisle s2
run("1. Both plans use s2 at tick 2 (no reservation)",
    [["s1", 1], ["s2", 2], ["s3", 3]], [["s3", 1], ["s2", 2], ["s1", 3]])
run("2. Reserved plans (agv2 waits one slot, like the consensus result)",
    [["s1", 1], ["s2", 2], ["s3", 3]], [["s3", 1], ["s2", 3], ["s1", 4]])
planner.disconnect()