# ==================================================================================================
# SECOND SERVICE - Processor
# calc.py: distance, energy and cost of a trip (the assumptions of the report).
# ==================================================================================================
"""Trip computations: distance, energy and cost (project spec, section 2.1).

Used by the T2 Workers. Pure functions.
"""
from __future__ import annotations

import math

from .config import env

EARTH_RADIUS_KM = 6371.0

# Energy and reference tariff: assumptions, from .env (see .env.example)
EBIKE_WH_PER_KM = float(env("EBIKE_WH_PER_KM"))              # electric bikes only, straight-line distance
MEMBER_INCLUDED_MIN = int(env("MEMBER_INCLUDED_MIN"))
MEMBER_EXTRA_PER_MIN_USD = float(env("MEMBER_EXTRA_PER_MIN_USD"))
CASUAL_UNLOCK_USD = float(env("CASUAL_UNLOCK_USD"))          # includes CASUAL_INCLUDED_MIN
CASUAL_INCLUDED_MIN = int(env("CASUAL_INCLUDED_MIN"))
CASUAL_EXTRA_PER_MIN_USD = float(env("CASUAL_EXTRA_PER_MIN_USD"))
EBIKE_SURCHARGE_PER_MIN_USD = {"member": float(env("EBIKE_SURCHARGE_MEMBER_PER_MIN_USD")),
                               "casual": float(env("EBIKE_SURCHARGE_CASUAL_PER_MIN_USD"))}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance (km) between two points. Same point gives 0."""
    if lat1 == lat2 and lng1 == lng2:
        return 0.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def energy_kwh(rideable_type: str, distance_km: float | None) -> float | None:
    """kWh used: EBIKE_WH_PER_KM for electric_bike, 0 for classic_bike. None if the distance is unknown."""
    if rideable_type != "electric_bike":
        return 0.0
    if distance_km is None:
        return None
    return EBIKE_WH_PER_KM * distance_km / 1000.0


def billed_minutes(duration_s: int) -> int:
    """Started minutes are billed: 61 s is 2 minutes."""
    return max(0, math.ceil(duration_s / 60))


def trip_cost_usd(member_casual: str, rideable_type: str, duration_s: int) -> float:
    """Estimated cost. Minutes are rounded up. The e-bike surcharge applies to every minute."""
    minutes = billed_minutes(duration_s)
    if member_casual == "member":   # members: minutes after the included ones
        cost = MEMBER_EXTRA_PER_MIN_USD * max(0, minutes - MEMBER_INCLUDED_MIN)
    else:                           # casual users: unlock fee, then minutes after the included ones
        cost = CASUAL_UNLOCK_USD + CASUAL_EXTRA_PER_MIN_USD * max(0, minutes - CASUAL_INCLUDED_MIN)
    if rideable_type == "electric_bike":
        cost += EBIKE_SURCHARGE_PER_MIN_USD[member_casual] * minutes
    return round(cost, 2)
