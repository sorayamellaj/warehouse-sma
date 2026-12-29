# MQTT specification

Broker: Mosquitto, `localhost:1883`. Library: paho-mqtt. Every agent has its own MQTT client (client id = agent id), so each agent has its own Last Will. The hardware of a robot (sensor and actuator) uses a separate client named `{id}_hw`.

## 1. Topic hierarchy

`{id}` is the robot id (`agv01`), the segment id (`s12`), the station node (`n4_0`) or the order id (`o3_1`).

| Topic | Publisher | Subscribers | QoS | Retained | Justification |
|---|---|---|---|---|---|
| warehouse/agv/{id}/pose | Sensor of the robot | the AGVAgent (own pose), every AisleAgent | 0 | no | Sent at every move: losing one is harmless, the next one replaces it |
| warehouse/agv/{id}/cmd | AGVAgent | Actuator of the robot | 1 | no | The route must arrive; an old command must not be replayed to a new subscriber |
| warehouse/agv/{id}/state | Actuator | any agent | 1 | yes | The last real state must be available to late subscribers |
| warehouse/order/{id} | OrderAgent | every AGVAgent | 1 | no | A new order must not be lost |
| warehouse/order/{id}/bid | AGVAgent | the OrderAgent | 1 | no | An offer is an event and must arrive |
| warehouse/order/{id}/assign | OrderAgent | every AGVAgent | 1 | yes | State: the chosen robot stays known to late agents |
| warehouse/aisle/{id}/request | AGVAgent | the AisleAgent of the segment | 1 | no | A request is an event, not a state; duplicates are ignored with `req_id` |
| warehouse/aisle/{id}/reservation | AisleAgent | every AGVAgent | 1 | yes | State: a new agent sees the current reservations at once |
| warehouse/charger/{id}/cfp | ChargingStationAgent | every AGVAgent | 1 | no | Call for proposals (Contract Net), an event |
| warehouse/charger/{id}/bid | AGVAgent | the ChargingStationAgent | 1 | no | An offer is an event and must arrive |
| warehouse/charger/{id}/queue | ChargingStationAgent | every AGVAgent | 1 | yes | State: late agents must see the queue |
| warehouse/consensus/turn | AGVAgent, ConsensusAlgorithm | AGVAgent, ConsensusAlgorithm | 1 | no | A lost token stalls the consensus; not retained, so an old token cannot restart a finished consensus |
| sma/agent/{id}/statut | the agent (online), the broker (offline, Last Will) | AGVAgent, AisleAgent, ChargingStationAgent, ConsensusAlgorithm | 1 | yes | Failure detection must survive late subscribers |

QoS 2 is not used: a duplicate is harmless here (a repeated request is ignored thanks to `req_id`, a repeated token is ignored thanks to `seq`), and QoS 2 needs extra exchanges.

## 2. Wildcard subscriptions

`+` replaces exactly one level, `#` replaces all the following levels and must be last.

| Subscriber | Subscription | Meaning |
|---|---|---|
| AGVAgent | warehouse/agv/{its id}/pose | Its own pose |
| AGVAgent | warehouse/aisle/+/reservation | Reservation tables of all the aisles |
| AGVAgent | warehouse/order/+ | New orders (does not match `.../bid` or `.../assign`) |
| AGVAgent | warehouse/order/+/assign | Assignments of all the orders |
| AGVAgent | warehouse/charger/+/cfp | Calls for proposals of all the stations |
| AGVAgent | warehouse/charger/+/queue | Queues of all the stations |
| AGVAgent, ConsensusAlgorithm | warehouse/consensus/turn | Turn token |
| AGVAgent, AisleAgent, ChargingStationAgent, ConsensusAlgorithm | sma/agent/+/statut | Status of every agent |
| AisleAgent s2 | warehouse/aisle/s2/request | Requests for its own segment |
| AisleAgent | warehouse/agv/+/pose | Position of all the robots (to know who is inside the aisle) |
| ChargingStationAgent | warehouse/charger/{id}/bid | Bids for its own station |
| OrderAgent | warehouse/order/{id}/bid | Bids for its own order |
| Actuator | warehouse/agv/{id}/cmd | Commands for its own robot |
| Monitoring | warehouse/# | Everything in the warehouse |

## 3. Last Will and Testament

Set when the agent connects:
- topic: `sma/agent/{id}/statut`
- payload: `{"ts": "...", "source": "{id}", "value": "offline", "unit": "state"}`
- QoS 1, retained
- keep-alive: 10 s

On connection, the agent publishes `online` (retained) on the same topic. On a clean shutdown, the agent publishes `offline` itself. On a crash (no DISCONNECT), the broker publishes the Last Will.

Reactions to `offline`:
- AisleAgent: releases the reservations of the dead robot, and blocks the segment if the robot was inside it (from the pose messages).
- ChargingStationAgent: frees the charging places of the dead robot.
- AGVAgent: adds the agent to `failed`; the turn token skips it. Routes avoid the blocked segment (read in the reservation table).
- ConsensusAlgorithm: excludes the robot from the ring. If the dead robot was holding the token, the supervisor gives the token to the next robot after `turn_timeout`.

## 4. Message format

Every payload is a JSON object with the same envelope (formal JSON Schema: `design/message.schema.json`):

```json
{
  "ts": "2026-12-20T17:33:12Z",
  "source": "agv07",
  "value": { "node": "n1_2", "segment": null, "battery": 46.0, "slot": 12 },
  "unit": { "battery": "%", "slot": "time slot" }
}
```

| Field | Type | Meaning |
|---|---|---|
| ts | string | ISO 8601 timestamp, UTC |
| source | string | Identifier of the sender |
| value | object, string or number | The payload (measurement, command, request, state) |
| unit | object, string or null | Unit of each field of `value` |
| req_id | string, optional | Unique id of a request or call for proposals: ignores QoS 1 duplicates and matches the answers |

Content of `value` for each topic:

| Topic | `value` |
|---|---|
| warehouse/agv/{id}/pose | `{"node": "n1_2", "segment": null, "battery": 46.0, "slot": 12}` (`segment` = aisle occupied, `node` = null in that case) |
| warehouse/agv/{id}/cmd | `{"kind": "move", "route": [["s1", 1], ["s2", 2]]}` or `{"kind": "wait"}` (route = pairs segment, time slot) |
| warehouse/agv/{id}/state | `{"status": "done", "node": "n0_2"}` |
| warehouse/order/{id} | `{"id": "o3", "origin": "n2_1", "destination": "n0_2", "priority": "express"}` |
| warehouse/order/{id}/bid | `{"utility": 97.0}` |
| warehouse/order/{id}/assign | `{"robot": "agv04", "order": {"id": "o3", "origin": "n2_1", "destination": "n0_2", "priority": "express"}}` |
| warehouse/aisle/{id}/request | `{"segment": "s2", "slot": 15, "op": "reserve"}` (`op` = reserve or release, with `req_id`) |
| warehouse/aisle/{id}/reservation | `{"segment": "s2", "table": {"15": "agv07"}, "blocked": false, "last": {"req_id": "...", "robot": "agv07", "slot": 15, "accepted": true}}` |
| warehouse/charger/{id}/cfp | `{"slot": 5, "free_places": 2}` (with `req_id`) |
| warehouse/charger/{id}/bid | `{"slot": 5, "bid": 3.0}` (same `req_id` as the call) |
| warehouse/charger/{id}/queue | `{"station": "n4_0", "capacity": 2, "slots": {"5": ["agv01", "agv02"]}}` |
| warehouse/consensus/turn | `{"run": "a1b2c3d4", "seq": 7, "robots": ["agv01", "agv02"], "next": "agv02", "iterations": 3, "no_improve": 0, "improved": true, "last": "agv01", "max_iterations": 50, "done": false, "converged": false}` |
| sma/agent/{id}/statut | `"online"` or `"offline"` (unit `"state"`) |

## 5. Security (bonus)

Not enabled in the simulation (local broker, port 1883). Design for a real deployment:
- Authentication: one user and password per agent.
- TLS on port 8883.
- Access rights (ACL) by role:

| Role | May publish | May subscribe |
|---|---|---|
| AGVAgent `{id}` | warehouse/agv/{id}/cmd, warehouse/aisle/+/request, warehouse/order/+/bid, warehouse/charger/+/bid, warehouse/consensus/turn, sma/agent/{id}/statut | warehouse/agv/{id}/pose, warehouse/aisle/+/reservation, warehouse/order/+, warehouse/order/+/assign, warehouse/charger/+/cfp, warehouse/charger/+/queue, warehouse/consensus/turn, sma/agent/+/statut |
| Hardware `{id}_hw` | warehouse/agv/{id}/pose, warehouse/agv/{id}/state | warehouse/agv/{id}/cmd |
| AisleAgent `{seg}` | warehouse/aisle/{seg}/reservation | warehouse/aisle/{seg}/request, warehouse/agv/+/pose, sma/agent/+/statut |
| ChargingStationAgent `{id}` | warehouse/charger/{id}/cfp, warehouse/charger/{id}/queue | warehouse/charger/{id}/bid, sma/agent/+/statut |
| OrderAgent `{id}` | warehouse/order/{id}, warehouse/order/{id}/assign | warehouse/order/{id}/bid |
| consensus_monitor | warehouse/consensus/turn | warehouse/consensus/turn, sma/agent/+/statut |

Every agent may also publish its own `sma/agent/{id}/statut`, and no agent may write the status of another agent. This protects against an agent that pretends to be another one, which is the main attack on the reservation protocol.