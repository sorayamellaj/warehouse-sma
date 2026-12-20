from dataclasses import dataclass


@dataclass(frozen=True)
class Action:
    """One possible decision of an agent.
    kind: "move", "wait" or "charge" for a robot.
    reservations: the (segment_id, slot) couples needed by this action.
    The three numbers below feed the utility U_r."""
    kind: str
    reservations: tuple = ()
    delivery_time: float = 0.0  # T_livraison, in slots, without waiting
    wait_time: float = 0.0      # T_attente, in slots
    battery_cost: float = 0.0   # % of battery used (negative when charging)
    target: str = ""            # extra info: order id, station id...