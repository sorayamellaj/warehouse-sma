import time

from src.agents import AGVAgent, AisleAgent, ChargingStationAgent, OrderAgent
from src.knowledge import KnowledgeBase

kb = KnowledgeBase()
aisles = [AisleAgent(seg, kb) for seg in kb.get_layout().segments]
for a in aisles:
    a.start()

robots = [
    AGVAgent("agv1", kb, position="v0", battery=5),
    AGVAgent("agv2", kb, position="v3", battery=10),
    AGVAgent("agv3", kb, position="v1", battery=15),
    AGVAgent("agv4", kb, position="v2", battery=80),
]
for r in robots:
    r.start()
time.sleep(1)

print("--- order auction ---")
order = OrderAgent("o3", origin="v2", destination="v3", kb=kb, priority="express")
order.start()
winner = order.run_auction(timeout=1.0)
print("bids:", order.bids)
print("assigned to:", winner)
time.sleep(0.5)
print("robots with an order:", [r.id for r in robots if r.order is not None])

print("--- charging auction (k = 2) ---")
station = ChargingStationAgent("c1", kb, capacity=2)
station.start()
winners = station.run_auction(slot=5, timeout=1.0)
print("winners:", winners, "| station slots:", station.slots)
time.sleep(0.5)
for r in robots:
    print(r.id, "charge slots:", r.charge_slots)

for agent in robots + aisles + [order, station]:
    agent.stop()