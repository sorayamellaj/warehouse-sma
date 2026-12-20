class UtilityFunction:
    """U_r = 100 - alpha * T_livraison - beta * T_attente - gamma * max(0, B_min - B_r)"""

    def __init__(self, alpha=1.0, beta=0.5, gamma=0.2, b_min=20.0):
        self.alpha = alpha
        self.beta = beta
        self.gamma = gamma
        self.b_min = b_min

    @classmethod
    def from_params(cls, params):
        """Builds the function from kb.get_params(order_id)."""
        return cls(params["alpha"], params["beta"], params["gamma"], params["b_min"])

    @staticmethod
    def battery_after(state, action):
        """B_r: planned battery at the end of the action, kept between 0 and 100."""
        return max(0.0, min(100.0, state.get("battery", 100.0) - action.battery_cost))

    def compute(self, state, action):
        shortfall = max(0.0, self.b_min - self.battery_after(state, action))
        return (100.0
                - self.alpha * action.delivery_time
                - self.beta * action.wait_time
                - self.gamma * shortfall)