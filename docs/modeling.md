# Step 1: Theoretical and mathematical modeling

## 1. Warehouse model

The warehouse is a graph $G = (V, E)$:
- $V$: the nodes (shelves, packing stations, charging stations, intersections)
- $E = S$: the aisle segments (edges). A segment holds only one robot at a time.

Discrete time: $t \in \{1, \dots, T\}$. Crossing a segment takes one time slot.

Sets:
- $R$: robots ($N = |R|$), $O$: orders, $S$: segments, $C$: charging stations
- $k$: number of charging places available at the same time

Decision variables:
- $y_{r,s,t} \in \{0,1\}$: equals 1 if robot $r$ occupies segment $s$ at time slot $t$
- $z_{r,t} \in \{0,1\}$: equals 1 if robot $r$ is charging at time slot $t$

Minimal example: $v_0 \overset{s_1}{—} v_1 \overset{s_2}{—} v_2 \overset{s_3}{—} v_3$, with $s_4$ linking $v_2$ to $v_4$.
$v_0$ = shelf, $v_3$ = packing station, $v_4$ = charging station.
Two robots crossing in opposite directions meet on $s_2$: this is the deadlock case.

## 2. Agents and actions

| Agent | Role | Possible actions |
|---|---|---|
| `AGVAgent` | Carries an order, manages its battery | choose a route (sequence of segments), request the reservation of a (segment, time slot) pair, request a charging slot, wait, move |
| `OrderAgent` | Represents an order (origin, destination, priority) | publish the order, choose a robot among the bids, set the priority (normal or express) |
| `ChargingStationAgent` | Manages the places and the queue of a station | announce a free place, give the place to the strongest bid, update the queue |
| `AisleAgent` | Manages the reservations of one segment | accept or reject a request $(s,t)$, release a slot, publish the reservation table |

Each agent is a utility based agent: it chooses the action that maximizes its utility function.

## 3. Utility function

For robot $r$:

$$U_r = 100 - \alpha\, T^r_{\text{delivery}} - \beta\, T^r_{\text{wait}} - \gamma \max(0,\, B_{\min} - B_r)$$

- $T^r_{\text{delivery}}$: travel time to the packing station (waiting excluded)
- $T^r_{\text{wait}}$: time spent waiting (occupied aisle, charging queue)
- $B_r$: planned battery of the robot at the end of the action, $B_{\min}$: minimum threshold
- $\alpha, \beta, \gamma \ge 0$: weights of the three criteria

Decision rule:

$$A_t = \arg\max_{a \in \mathcal{A}_r} U_r(a)$$

Role of the knowledge base (KB): it provides the warehouse layout (graph), the order priorities, the zones shared with humans and the utility parameters.
Examples: express order $\Rightarrow$ higher $\alpha$; segment in a human zone $\Rightarrow$ forbidden or penalized; $B_{\min}$ read from the KB.

## 4. Coupling constraints

Aisle exclusivity (at most one robot per segment and per time slot):

$$\sum_r y_{r,s,t} \le 1 \qquad \forall s, t$$

Charging capacity (at most $k$ robots charging at the same time):

$$\sum_r z_{r,t} \le k \qquad \forall t$$

They are called "coupling" constraints because they link the decisions of the robots to each other.
Individual constraint added (modeling choice): a robot does not drive and charge at the same time:

$$\sum_s y_{r,s,t} + z_{r,t} \le 1 \qquad \forall r, t$$

## 5. Congestion game, price of anarchy and consensus

### 5.1 The game
- Players: the robots $R$
- Resources: the (segment, time slot) pairs $(s,t)$ and the charging places $(c,t)$
- Strategy $a_r$: the set of resources used by $r$ (route, time slots, possible charging)
- Payoffs: $U_r(a_r, a_{-r})$, defined in section 3
- Congestion: if $n_e(a)$ robots target resource $e$, the delay is $d_e(n) = \tau\,(n-1)$ ($\tau$ = duration of a time slot), so $T^r_{\text{wait}}(a) = \sum_{e \in a_r} d_e(n_e(a))$

Without coordination, the constraint is relaxed into a congestion cost. The reservation protocol (5.3) then enforces $n_e \le 1$.

This is a congestion game (Rosenthal, 1973). It has an exact potential

$$\Phi(a) = 100N - \sum_r \big(\alpha T^r_{\text{delivery}} + \gamma \max(0, B_{\min} - B_r)\big) - \beta \sum_e \sum_{j=1}^{n_e(a)} d_e(j)$$

When a single player changes strategy, $\Phi$ changes exactly like that player's utility. So best response dynamics converge to a pure Nash equilibrium.

Assumption: $\beta$ is the same for all robots. Otherwise $\Phi$ is no longer an exact potential. $\alpha$ and $\gamma$ may differ per order (express orders).

### 5.2 Nash equilibrium and price of anarchy
Nash equilibrium $a^*$: for every $r$ and every strategy $a'_r$, $U_r(a^*_r, a^*_{-r}) \ge U_r(a'_r, a^*_{-r})$.

Social welfare: $W(a) = \sum_i U_i(a)$. Social optimum: $\max_a W(a)$ under the constraints of section 4.

$$\mathrm{PoA} = \frac{\max_a \sum_i U_i(a)}{\sum_i U_i(a_{\mathrm{Nash}})} \ge 1$$

If there are several equilibria, we take the worst one. The "100" in the utility keeps the values positive, so the ratio can be interpreted.

### 5.3 Consensus algorithm (distributed reservation by best response)
1. Each `AGVAgent` reads the reservation tables (published by the `AisleAgent` agents) and computes its best response $a'_r$.
2. If $U_r(a'_r) > U_r(a_r)$, it sends a reservation request for each $(s,t)$ of $a'_r$ that it does not already hold.
3. Each `AisleAgent` accepts if the slot is free and publishes the updated table. Requests are handled one at a time, as they arrive. With the turn taking of step 5, two robots never compete for the same slot at the same moment. The tie break rule (order priority, then identifier) is kept for the variant without turns.
4. If all requests are accepted, $r$ releases its old slots. Otherwise it releases the new slots that were accepted (rollback) and keeps its old plan.
5. Distributed turn taking: the robot that has just played publishes a token $\{\text{round}, \text{next}, \text{improved}\}$ on `warehouse/consensus/turn`. The robot `next` (identifier order) plays after it. Each robot counts the consecutive turns without improvement. When this counter reaches the number of active robots, the equilibrium is reached. If the robot `next` is offline (LWT message) or does not answer before the maximum delay, it is skipped.

Convergence: each strict improvement increases $\Phi$ and the number of strategies is finite, so the algorithm stops.
Failure: if a robot goes down (LWT message), the `AisleAgent` agents release its slots (and block the segment if the robot died inside it), and the other robots recompute.

### 5.4 Charging stations (Contract Net Protocol)
The `ChargingStationAgent` (manager) announces a call for proposals for a charging slot $t$, with the number of free places ($k$ minus the places already given for $t$). The robots (contractors) answer with a bid linked to the urgency of their battery: $\gamma \max(0, B_{\min} - B_r)$. A robot whose battery is above $B_{\min}$ does not bid. The station gives the free places to the strongest bids (ties: smallest identifier). So $\sum_r z_{r,t} \le k$ always holds.

### 5.5 Order assignment
The `OrderAgent` publishes the order on `warehouse/order/{id}`. Each free robot computes the utility $U_r$ it would get by taking the order and publishes a bid on `warehouse/order/{id}/bid`. The `OrderAgent` chooses the best bid (ties: smallest identifier) and publishes the chosen robot on `warehouse/order/{id}/assign`.