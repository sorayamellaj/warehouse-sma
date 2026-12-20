"""Generates the ontology of the knowledge base (Owlready2).
From the repo root:
    python src/knowledge/build_ontology.py              -> warehouse.owl (minimal example of modeling.md)
    python src/knowledge/build_ontology.py grid 5 5     -> warehouse_grid.owl (grid used by the simulation)
"""
import sys
from pathlib import Path

from owlready2 import (DataProperty, FunctionalProperty, ObjectProperty, Thing,
                       get_ontology)

OWL_PATH = Path(__file__).parent / "warehouse.owl"
GRID_PATH = Path(__file__).parent / "warehouse_grid.owl"
IRI = "http://example.org/warehouse.owl"

# Minimal layout of docs/modeling.md: v0 -s1- v1 -s2- v2 -s3- v3, and s4 between v2 and v4
NODES = {
    "v0": "Shelf",
    "v1": "Intersection",
    "v2": "Intersection",
    "v3": "PackingStation",
    "v4": "ChargingStation",
}
SEGMENTS = {  # id: (from, to, restricted: aisle shared with humans)
    "s1": ("v0", "v1", False),
    "s2": ("v1", "v2", False),
    "s3": ("v2", "v3", False),
    "s4": ("v2", "v4", False),
}
PRIORITIES = {"normal": 1.0, "express": 3.0}  # multiplier applied to alpha
PARAMS = {"alpha": 1.0, "beta": 0.5, "gamma": 0.2, "b_min": 20.0}  # beta is the same for all robots


def grid_layout(width, height):
    """Warehouse grid: packing stations on the left column, charging stations in the two right corners,
    shelves on the odd rows, intersections elsewhere. Every aisle segment links two neighbor nodes."""
    packing_rows = {0, height // 2, height - 1}
    nodes, segments = {}, {}
    for y in range(height):
        for x in range(width):
            if x == 0 and y in packing_rows:
                kind = "PackingStation"
            elif x == width - 1 and y in (0, height - 1):
                kind = "ChargingStation"
            elif x >= 2 and y % 2 == 1:
                kind = "Shelf"
            else:
                kind = "Intersection"
            nodes[f"n{x}_{y}"] = kind
    k = 0
    for y in range(height):
        for x in range(width):
            if x + 1 < width:
                k += 1
                segments[f"s{k}"] = (f"n{x}_{y}", f"n{x + 1}_{y}", False)
            if y + 1 < height:
                k += 1
                segments[f"s{k}"] = (f"n{x}_{y}", f"n{x}_{y + 1}", False)
    return nodes, segments


def build(path=OWL_PATH, nodes=NODES, segments=SEGMENTS):
    onto = get_ontology(IRI)
    with onto:
        # Classes
        class Node(Thing): pass
        class Shelf(Node): pass
        class Intersection(Node): pass
        class PackingStation(Node): pass
        class ChargingStation(Node): pass
        class Segment(Thing): pass
        class Order(Thing): pass
        class PriorityLevel(Thing): pass
        class UtilityParameters(Thing): pass

        # Properties
        class from_node(ObjectProperty, FunctionalProperty):
            domain = [Segment]
            range = [Node]

        class to_node(ObjectProperty, FunctionalProperty):
            domain = [Segment]
            range = [Node]

        class is_restricted(DataProperty, FunctionalProperty):
            domain = [Segment]
            range = [bool]

        class has_priority(ObjectProperty, FunctionalProperty):
            domain = [Order]
            range = [PriorityLevel]

        class alpha_multiplier(DataProperty, FunctionalProperty):
            domain = [PriorityLevel]
            range = [float]

        for name in PARAMS:
            type(name, (DataProperty, FunctionalProperty),
                 {"domain": [UtilityParameters], "range": [float]})

        # Individuals
        kinds = {"Shelf": Shelf, "Intersection": Intersection,
                 "PackingStation": PackingStation, "ChargingStation": ChargingStation}
        for node_id, kind in nodes.items():
            kinds[kind](node_id)
        for seg_id, (u, v, restricted) in segments.items():
            seg = Segment(seg_id)
            seg.from_node = onto[u]
            seg.to_node = onto[v]
            seg.is_restricted = restricted
        for name, mult in PRIORITIES.items():
            PriorityLevel(name).alpha_multiplier = mult
        params = UtilityParameters("params")
        for name, value in PARAMS.items():
            setattr(params, name, value)

    onto.save(file=str(path), format="rdfxml")
    print("Ontology written to", path)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "grid":
        build(GRID_PATH, *grid_layout(int(sys.argv[2]), int(sys.argv[3])))
    else:
        build()