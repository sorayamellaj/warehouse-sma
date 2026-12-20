# Deadlock-free coordination of autonomous mobile robots in a smart warehouse

Multi agent system (utility based agents, ontology, consensus, game theory) for the research article
"Deadlock-Free Coordination of Autonomous Mobile Robots in a Smart Warehouse: Consensus on Shared Aisles and Charging Stations".
All the messages (sensors, agents, actuators) go through a real MQTT broker (Mosquitto).

## Requirements
- Python 3.10 or newer
- Mosquitto (MQTT broker), https://mosquitto.org/download/

```
python -m venv venv
venv\Scripts\activate          # Windows (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
```

## 1. Start the MQTT broker
```
mosquitto -v                   # Windows: "C:\Program Files\mosquitto\mosquitto.exe" -v
```
It listens on `localhost:1883` (port already used = a broker is already running, nothing to do).
If Mosquitto runs as a Windows service, check with `Get-Service mosquitto`.

## 2. Build the knowledge base (ontology)
```
python src/knowledge/build_ontology.py              # minimal example of docs/modeling.md (warehouse.owl)
python src/knowledge/build_ontology.py grid 5 5     # 5x5 grid used by the simulation (warehouse_grid.owl)
```
See `docs/knowledge_base.md`.

## 3. Check the components
| Command | What it checks |
|---|---|
| `python test_mqtt.py` | MQTT client, wildcards, Last Will |
| `python test_agents.py` | one decision cycle (sensor, agent, actuator) |
| `python test_reservation.py` | aisle reservations, robot failure |
| `python test_auctions.py` | order auction and charging station (Contract Net) |
| `python test_consensus.py` | distributed consensus (turn token), silent and crashed robots |
| `python test_game.py` | selfish, Nash, consensus and centralized optimum on 3 robots, price of anarchy |
| `python test_world.py` | physical world: head on deadlock without reservation |

## 4. Run the four scenarios
```
python test_simulation.py
```
Runs selfish (1), Nash equilibrium (2), distributed consensus (3) and centralized optimum (4) on the 5x5 grid
with the same orders, and prints orders per hour, delivery time, waiting time, deadlocks and iterations.
In your own code: `Simulator(kb, n_robots, scenario, waves=10, seed=1).run()` with
`scenario` in `"selfish"`, `"nash"`, `"consensus"`, `"optimum"` (see `src/simulation/simulator.py`).

## 5. Reproduce the figures and tables of the article
```
python experiments/run_experiments.py            # full run (15 to 20 minutes)
python experiments/run_experiments.py --quick    # small run (2 minutes)
```
| Output (`results/`) | Content | Research question |
|---|---|---|
| `poa.csv`, `poa.png` | price of anarchy (Nash vs optimum), Jain index | 1 |
| `sweep.csv`, `iterations_vs_robots.png` | iterations of the consensus | 2 |
| `failure.csv`, `failure.png` | robot stopped in an aisle | 2 |
| `throughput_vs_robots.png`, `wait_vs_robots.png` | orders per hour, waiting time | 3 |
| `deadlocks_vs_robots.png` | deadlocks with and without reservation | 4 |

## Repository layout
```
design/        class and sequence diagrams (PlantUML), JSON schema of the messages
docs/          modeling.md, knowledge_base.md, mqtt.spec.md (MQTT specification)
src/agents/    Agent, UtilityAgent, AGVAgent, OrderAgent, ChargingStationAgent, AisleAgent, sensors, actuators
src/consensus/ distributed turn taking (token on warehouse/consensus/turn)
src/game/      Game (welfare, price of anarchy, Jain index) and the four coordination strategies
src/knowledge/ ontology (.owl), builder script, KnowledgeBase, Graph
src/mqtt/      MqttClient (Last Will, retained messages) and Message
src/simulation/ World (physical layer, tick by tick) and Simulator (waves of orders)
experiments/   run_experiments.py
results/       CSV files and figures of the article
```

## Notes
- Time unit: 1 tick = 1 time slot = 10 s. Crossing one aisle takes one slot, an aisle holds one robot at a time.
- Without reservation, two robots entering the same aisle from opposite ends in the same slot are deadlocked.
- A robot that wins a charging slot is moved to the station (simplification: no travel to the station).
- The centralized optimum is exact for small instances (`exact` flag); beyond that it is the best profile found.

## Authors and contributions
(to complete)