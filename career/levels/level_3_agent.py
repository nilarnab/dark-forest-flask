from __future__ import annotations

import math
import random
import logging
from typing import Any

from career.levels.level_1 import AGENT_USER_ID
from simulation.movement import active_curve, position_for_object_at_time
from simulation.projectile import ProjectileError
from simulation.shots import prepare_shot
from simulation.transfer import TransferError, apply_transfer_plan, build_transfer_plan

logger = logging.getLogger(__name__)


def distance(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def is_ship(obj):
    return obj.get("type") == "ARTIFICIAL" and obj.get("sub_type") != "PROJECTILE"


def intercept_rotation(source, target, objects, now, speed, gun_range):
    """Find the earliest reachable future target position along its trajectory."""
    if speed <= 0 or gun_range <= 0:
        return None
    limit = gun_range / speed
    # Search for the first crossing of distance(target(t), source) = speed*t.
    # Sampling also handles a target crossing a scheduled curve boundary.
    low = 0.0
    for step in range(1, 65):
        high = limit * step / 64
        point = position_for_object_at_time(target, objects, now + high)
        if point is None:
            return None
        if distance(source, point) > speed * high:
            low = high
            continue
        for _ in range(24):
            mid = (low + high) / 2
            point = position_for_object_at_time(target, objects, now + mid)
            if point is None:
                return None
            if distance(source, point) > speed * mid:
                low = mid
            else:
                high = mid
        point = position_for_object_at_time(target, objects, now + high)
        if point is None:
            return None
        return math.degrees(math.atan2(point["y"] - source["y"], point["x"] - source["x"]))
    return None


def advance_fleet(universe_id: str, universe: dict[str, Any], now: float, now_ms: float, runner) -> bool:
    """Apply one shared-intelligence decision to a detached universe snapshot."""
    objects = universe.get("objects", {})
    owner = universe.get("career_owner")
    if not owner or universe.get("active") is not True:
        return False
    living = {oid: obj for oid, obj in objects.items() if isinstance(obj, dict) and obj.get("life", 1) > 0}
    fleet = sorted(oid for oid, obj in living.items() if obj.get("owner") == AGENT_USER_ID and is_ship(obj))
    stars = {oid: obj for oid, obj in living.items() if obj.get("type") == "NATURAL"}
    player_stars = [oid for oid, obj in stars.items() if obj.get("owner") == owner]
    player_ships = [oid for oid, obj in living.items() if obj.get("owner") == owner and is_ship(obj)]
    if not fleet or not player_stars or not player_ships:
        return False
    positions = {oid: position_for_object_at_time(obj, objects, now) for oid, obj in living.items()}
    state = universe.setdefault("agent_state", {}).setdefault("level_three_fleet", {})
    guard_id = state.get("guard_ship_id")
    explorers = [oid for oid in fleet if oid != guard_id]
    previous = dict(state)
    visited = set(state.get("visited_stars", []))
    # A dwell deadline belongs to a particular orbit, not to the latest tick.
    # Copy nested state so change detection and transaction retries stay stable.
    dwell = dict(state.get("explorer_dwell", {}))
    for ship_id in explorers:
        curve = active_curve(living[ship_id].get("curves"), now)
        if not curve or curve[1].get("motion_type") != "ORBIT":
            dwell.pop(ship_id, None)
            continue
        orbit = curve[1]
        focus = orbit.get("focus1")
        arrived = float(orbit.get("valid_from", now))
        entry = dwell.get(ship_id)
        if not entry or entry.get("focus") != focus or entry.get("arrived") != arrived:
            rng = random.Random(f"{universe_id}:{ship_id}:{focus}:{arrived}:dwell")
            dwell[ship_id] = {"focus": focus, "arrived": arrived, "until": arrived + rng.uniform(10, 15)}
    state["explorer_dwell"] = dwell
    for ship_id in fleet:
        curve = active_curve(living[ship_id].get("curves"), now)
        if curve and curve[1].get("motion_type") == "ORBIT" and curve[1].get("focus1") in stars:
            visited.add(curve[1]["focus1"])
    state["visited_stars"] = sorted(visited)
    state.setdefault("last_contact_at", now)

    def detected(target_id, observers=None):
        target = positions.get(target_id)
        if target is None:
            return False
        return any(positions.get(ship_id) is not None and any(
            attachment.get("type") == "RADAR" and distance(positions[ship_id], target) <= float(attachment.get("radius", 0))
            for attachment in living[ship_id].get("objects", {}).values()
        ) for ship_id in (fleet if observers is None else observers))

    # Star locations remain valid intelligence once discovered. Ship positions
    # require live contact from at least one surviving fleet member.
    known_star = state.get("known_player_star")
    if known_star not in player_stars:
        known_star = next((oid for oid in player_stars if detected(oid)), None)
    visible_ship = next((oid for oid in player_ships if detected(oid)), None)
    target_id = known_star or visible_ship
    destinations = []

    # Consume confirmed neutral-star impacts once, including while a higher
    # priority target is available, so stale evidence cannot restart a chase.
    last_evidence = float(state.get("last_evidence_at", -1))
    evidence = []
    for event in universe.get("events", {}).values():
        if not isinstance(event, dict) or event.get("type") != "PROJECTILE_HIT":
            continue
        hit_id = event.get("target_id")
        source = objects.get(event.get("source_objectid"), {})
        hit_time = float(event.get("hit_time", -1))
        if hit_time > last_evidence and hit_id in stars and stars[hit_id].get("owner") is None and source.get("owner") == owner:
            evidence.append((hit_time, hit_id))
    if evidence:
        hit_time, hit_id = max(evidence)
        state["last_evidence_at"] = hit_time
        state["last_contact_at"] = now
        if not target_id and state.get("mode") != "SHIP_CONTACT":
            state["investigation_star"] = hit_id

    if known_star:
        state["known_player_star"] = known_star
        state["mode"] = "STAR_CONTACT"
        destinations = [known_star] * len(explorers)
    elif visible_ship:
        state["last_contact_at"] = now
        state["mode"] = "SHIP_CONTACT"
        state.pop("investigation_star", None)
        curve = active_curve(living[visible_ship].get("curves"), now)
        focus = curve[1].get("focus1") if curve else None
        if focus not in stars:
            focus = min(stars, key=lambda oid: distance(positions[visible_ship], positions[oid]))
        destinations = [focus] * len(explorers)
    else:
        if state.get("mode") == "SHIP_CONTACT":
            state.pop("investigation_star", None)
        investigation = state.get("investigation_star")
        if investigation in stars:
            state["mode"] = "INVESTIGATING"
            destinations = sorted(stars, key=lambda oid: (distance(positions[investigation], positions[oid]), oid))[:len(explorers)]
        else:
            state["mode"] = "HOLDING"

        if now - float(state["last_contact_at"]) >= 5 and (investigation not in stars or all(oid in visited for oid in destinations)):
            state["mode"] = "SEARCHING"
            state.pop("investigation_star", None)
            # Reserve the destinations of ships already transferring, then
            # assign each available ship its closest still-unvisited star.
            reserved = set()
            for ship_id in explorers:
                ship = living[ship_id]
                if float(ship.get("maneuver_blocked_till", -1)) > now:
                    for curve in ship.get("curves", {}).values():
                        if isinstance(curve, dict) and curve.get("motion_type") == "ORBIT" and float(curve.get("valid_from", -1)) > now:
                            reserved.add(curve.get("focus1"))
            destinations = []
            for ship_id in explorers:
                if float(living[ship_id].get("maneuver_blocked_till", -1)) > now or positions.get(ship_id) is None:
                    destinations.append(None)
                    continue
                candidates = [oid for oid in stars if oid not in visited and oid not in reserved and positions.get(oid) is not None]
                if not candidates:
                    destinations.append(None)
                    continue
                destination = min(candidates, key=lambda oid: (distance(positions[ship_id], positions[oid]), oid))
                reserved.add(destination)
                destinations.append(destination)

    changed = state != previous
    for index, (ship_id, destination) in enumerate(zip(explorers, destinations)):
        if destination is None:
            continue
        ship = living[ship_id]
        if not target_id and now < float(dwell.get(ship_id, {}).get("until", -1)):
            continue
        curve = active_curve(ship.get("curves"), now)
        if not curve or curve[1].get("focus1") == destination or float(ship.get("maneuver_blocked_till", -1)) > now:
            continue
        # Keep fleet members on distinct, gun-range-sized destination orbits.
        gun = next((obj for obj in ship.get("objects", {}).values() if obj.get("type") == "GUN"), {})
        radius = min(float(gun.get("range", runner.projectile_range)) * 0.75, 70 + index * 35)
        try:
            apply_transfer_plan(universe, build_transfer_plan(universe, ship_id, destination, radius, now=now))
            changed = True
        except TransferError:
            continue

    for ship_id in fleet:
        firing_target = target_id
        if ship_id == guard_id:
            firing_target = next((oid for oid in player_ships if detected(oid, [ship_id])), None)
        if firing_target and positions.get(firing_target):
            target = positions[firing_target]
            source = positions.get(ship_id)
            if source is None:
                continue
            for gun_id, gun in living[ship_id].get("objects", {}).items():
                if gun.get("type") != "GUN" or distance(source, target) > float(gun.get("range", runner.projectile_range)):
                    continue
                if now < float(gun.get("last_fired_at", -1e9)) + float(gun.get("cooldown_seconds", 1)):
                    continue
                rotation = intercept_rotation(source, living[firing_target], objects, now, float(gun.get("velocity", 0)), float(gun.get("range", runner.projectile_range)))
                if rotation is None:
                    continue
                # A deterministic aim roll keeps transaction retries consistent.
                aim_rng = random.Random(f"{universe_id}:{ship_id}:{gun_id}:{gun.get('last_fired_at', -1)}")
                if aim_rng.random() >= 0.9:
                    # Deliberate occasional inaccurate shot, outside the usual
                    # hit radius for a target at this distance.
                    miss_angle = math.degrees(math.asin(min(1.0, 2 * float(gun.get("hit_radius", 20)) / max(distance(source, target), 1))))
                    rotation += aim_rng.choice((-1, 1)) * miss_angle
                try:
                    if ship_id == guard_id:
                        gun["blast_impact"] = runner.projectile_blast_impact * 4
                    shot = prepare_shot(universe_id, universe, ship_id, gun_id, rotation,
                        projectile_range=runner.projectile_range, projectile_blast_impact=runner.projectile_blast_impact,
                        projectile_retention_seconds=runner.projectile_retention_seconds, client_fired_at=now, now_ms=now_ms)
                except ProjectileError:
                    continue
                for path, value in shot.updates.items():
                    keys = path.split("/")[2:]
                    node = universe
                    for key in keys[:-1]:
                        node = node.setdefault(key, {})
                    node[keys[-1]] = value
                logger.info("Level 3 shot: universe=%s ship=%s target=%s rotation=%.2f time=%.3f", universe_id, ship_id, firing_target, rotation, now)
                changed = True
    return changed
