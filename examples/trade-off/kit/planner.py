"""A made-up planner for a day of deliveries: which orders ride together, and
which vehicle drives them when. The "application" of this example.

It stands in for a real one and takes milliseconds. Everything in it is
invented; what matters is that its measures pull against each other: more
vehicles finish the day sooner and cost more, and fuller trips save kilometres
and let people wait.
"""

import heapq
import math
import random

__version__ = "1.0"

SPEED_KMH = 32.0
TOGETHER_MIN = 40.0
"""Orders ride together when they are ready within so many minutes of the first."""
TRAFFIC_SD = 0.03
"""How much the time of one leg varies from run to run (a share of it)."""
PER_VEHICLE, PER_KM, PER_HOUR = 55.0, 0.8, 20.0


def _trips(orders, batch, detour):
    """The orders in trips: each joins the first trip it fits, in the order they
    are ready. It fits by its size, and when it lies no more than `detour` of a
    half turn away from the trip's first order."""
    trips = []
    for order in sorted(orders, key=lambda o: (o["ready_min"], o["order_id"])):
        angle = math.atan2(order["y"], order["x"])
        for trip in trips:
            apart = abs(angle - trip["angle"])
            if (trip["load"] + order["size"] <= batch and min(apart, 2 * math.pi - apart) <= detour * math.pi
                    and order["ready_min"] - trip["first_min"] <= TOGETHER_MIN):
                break
        else:
            trip = {"angle": angle, "first_min": order["ready_min"], "load": 0.0, "orders": []}
            trips.append(trip)
        trip["load"] += order["size"]
        trip["orders"].append(order)
    return trips


def _route(orders):
    """The nearest order next, from the depot at (0, 0): (order, km) each, then (None, km) home."""
    x, y, left, legs = 0.0, 0.0, list(orders), []
    while left:
        nearest = min(left, key=lambda o: (math.hypot(o["x"] - x, o["y"] - y), o["order_id"]))
        left.remove(nearest)
        legs.append((nearest, math.hypot(nearest["x"] - x, nearest["y"] - y)))
        x, y = nearest["x"], nearest["y"]
    return legs + [(None, math.hypot(x, y))]


def plan(orders, vehicles, batch, detour, buffer_min, seed):
    """The day's plan: its trips, when each order is dropped, and the totals.
    The same seed gives the same traffic, whatever the settings are."""
    rng = random.Random("traffic/{}".format(seed))
    traffic = {o["order_id"]: max(0.5, rng.gauss(1.0, TRAFFIC_SD)) for o in sorted(orders, key=lambda o: o["order_id"])}
    drop_min = 2.0 + 4.0 * math.exp(-buffer_min / 8.0)  # a van that is loaded in a hurry is slow to unload
    free = [(0.0, number) for number in range(1, int(vehicles) + 1)]
    heapq.heapify(free)
    trips, drops, km, hours, ended = [], [], 0.0, 0.0, 0.0
    grouped = _trips(orders, batch, detour)
    for trip_id, trip in enumerate(sorted(grouped, key=lambda t: (t["orders"][-1]["ready_min"], t["orders"][0]["order_id"])), 1):
        at, vehicle = heapq.heappop(free)
        start = at = max(at, trip["orders"][-1]["ready_min"]) + buffer_min
        length = 0.0
        for order, leg in _route(trip["orders"]):
            length += leg
            at += 60.0 * leg / SPEED_KMH * (traffic[order["order_id"]] if order else 1.0)
            if order:
                at += drop_min
                drops.append({"order_id": order["order_id"], "trip_id": trip_id, "waited_min": at - order["ready_min"]})
        heapq.heappush(free, (at, vehicle))
        trips.append({"trip_id": trip_id, "vehicle": vehicle, "start_min": start, "end_min": at, "km": length})
        km, hours, ended = km + length, hours + (at - start) / 60.0, max(ended, at)
    return {
        "trips": trips, "drops": drops, "deliveries": len(drops), "day_hours": ended / 60.0, "km": km,
        "cost": PER_VEHICLE * int(vehicles) + PER_KM * km + PER_HOUR * hours,
    }
