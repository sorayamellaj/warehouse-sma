# Knowledge base (OWL ontology)

## Role
It provides the agents with the warehouse layout, the order priorities, the zones shared with humans and the utility parameters (α, β, γ, B_min).

## Files
| File | Content |
|---|---|
| `src/knowledge/build_ontology.py` | Generates the ontology with Owlready2 |
| `src/knowledge/warehouse.owl` | The minimal example of `modeling.md` (5 nodes, 4 segments) |
| `src/knowledge/warehouse_grid.owl` | The 5x5 grid used in the experiments (25 nodes, 40 segments) |
| `src/knowledge/knowledge_base.py` | `KnowledgeBase` class: the interface that agents query |
| `src/knowledge/graph.py` | `Graph` class: the graph G = (V, E) and the shortest path |

The `.owl` files can be opened in Protégé.

## Ontology classes
| Class | Role |
|---|---|
| `Node` (subclasses `Shelf`, `Intersection`, `PackingStation`, `ChargingStation`) | The nodes V of the graph |
| `Segment` | An aisle segment (an edge of E) |
| `Order` | An order to prepare |
| `PriorityLevel` | Priority level (`normal`, `express`) |
| `UtilityParameters` | Parameters of the utility function |

## Properties
| Property | Type | Domain → Range |
|---|---|---|
| `from_node`, `to_node` | object, functional | `Segment` → `Node` |
| `is_restricted` | data, functional | `Segment` → boolean (zone shared with humans) |
| `has_priority` | object, functional | `Order` → `PriorityLevel` |
| `alpha_multiplier` | data, functional | `PriorityLevel` → float |
| `alpha`, `beta`, `gamma`, `b_min` | data, functional | `UtilityParameters` → float |

## Individuals
- Priorities: `normal` (multiplier 1.0), `express` (3.0)
- Parameters: α = 1.0, β = 0.5, γ = 0.2, B_min = 20
- Minimal layout: nodes `v0` (shelf), `v1`, `v2` (intersections), `v3` (packing station), `v4` (charging station); segments `s1` (v0 to v1), `s2` (v1 to v2), `s3` (v2 to v3), `s4` (v2 to v4), none restricted
- Grid layout (nodes `n{x}_{y}`): packing stations on the left column (rows 0, 2 and 4), charging stations in the right corners, shelves on the odd rows from column 2, intersections elsewhere; 40 segments between neighbor nodes

## Rules carried by the KB
1. Express order ⇒ α multiplied by 3 (`get_params(order_id)`).
2. Segment with `is_restricted = true` ⇒ forbidden for robots (excluded from route computation).
3. B_min is read from the KB. β is the same for all robots (this assumption keeps the Rosenthal potential exact).
4. A segment blocked after a failure is not in the KB: it is a dynamic state, published by the `AisleAgent`.

## How an agent queries it
| Agent question | Method | Example result |
|---|---|---|
| What is the warehouse layout? | `kb.get_layout()` | a `Graph` |
| Which path from v0 to v3? | `layout.shortest_path("v0", "v3", forbidden)` | `['s1', 's2', 's3']` |
| Is this segment forbidden? | `kb.is_restricted("s2")` | `False` |
| Which safety zones? | `kb.safety_zones` | `[]` |
| Priority of an order? | `kb.get_priority("o1")` | `"express"` |
| Utility parameters? | `kb.get_params("o1")` | `{alpha: 3.0, beta: 0.5, gamma: 0.2, b_min: 20.0}` |
| Register an order | `kb.register_order("o1", "express")` | (written in the ontology) |

## Regenerate or modify
```
python src/knowledge/build_ontology.py              # minimal example
python src/knowledge/build_ontology.py grid 5 5     # grid (width height)
```
To create a human zone, set `True` on a segment in `SEGMENTS` of `build_ontology.py` (or in `grid_layout`), run the command again, then restart the programs (the KB is read once at start up).

## Technical choices
- Owlready2 is the library recommended by the assignment.
- The ontology is read once and cached: Owlready2 stores it in SQLite, which does not accept simultaneous access from several threads, and each agent runs in its own MQTT thread. Only `register_order` writes, protected by a lock.