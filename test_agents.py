import time

from src.agents import Action, Actuator, Sensor, UtilityAgent, UtilityFunction
from src.knowledge import KnowledgeBase
from src.mqtt.message import Message
from src.mqtt.mqtt_client import MqttClient

# 1. Utility function: 100 - 1*10 - 0.5*4 - 0.2*10 = 86
u = UtilityFunction(1.0, 0.5, 0.2, 20.0)
print("U =", u.compute({"battery": 50}, Action("move", delivery_time=10, wait_time=4, battery_cost=40)), "(expected 86.0)")


# 2. One full decision cycle: sensor -> broker -> agent -> broker -> actuator
class DemoAgent(UtilityAgent):
    def subscriptions(self):
        return [("warehouse/agv/demo/pose", self.on_observation, 0)]

    def possible_actions(self):
        return [Action("move", delivery_time=10, wait_time=4, battery_cost=40),
                Action("wait", delivery_time=10, wait_time=10, battery_cost=1)]

    def evaluate(self, action):
        return self.utility_function.compute(self.state, action)

    def act(self):
        self.mqtt.publish("warehouse/agv/demo/cmd", Message(self.id, {"kind": self.last_action.kind}), qos=1)


kb = KnowledgeBase()
agent = DemoAgent("demo_agent", UtilityFunction.from_params(kb.get_params()), kb)

battery = {"value": 50}
applied = []
sensor_mqtt = MqttClient("demo_sensor")
actuator_mqtt = MqttClient("demo_actuator")
sensor = Sensor("demo", "warehouse/agv/demo/pose", sensor_mqtt, lambda: {"battery": battery["value"]}, {"battery": "%"})
actuator = Actuator("demo", "warehouse/agv/demo/cmd", "warehouse/agv/demo/state", actuator_mqtt,
                    applied.append, lambda: {"last": applied[-1]["kind"] if applied else None})

agent.start()
sensor_mqtt.connect()
actuator_mqtt.connect()
time.sleep(1)

for level, expected in ((50, "move"), (25, "wait")):
    battery["value"] = level
    sensor.publish()
    time.sleep(0.5)
    action = agent.step()
    time.sleep(0.5)
    print(f"battery {level}% -> decision: {action.kind} (expected {expected}), actuator applied: {applied[-1]['kind']}")

agent.stop()
sensor_mqtt.disconnect()
actuator_mqtt.disconnect()