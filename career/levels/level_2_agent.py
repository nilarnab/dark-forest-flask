from __future__ import annotations

import random
from copy import deepcopy

from career.levels.level_1 import AGENT_USER_ID
from career.levels.level_3_agent import distance, intercept_rotation, is_ship
from simulation.collision import collision_radius
from simulation.movement import active_curve, curve_items, position_for_object_at_time
from simulation.projectile import ProjectileError
from simulation.shots import prepare_shot
from simulation.transfer import TransferError, apply_transfer_plan, build_transfer_plan


def _orbit(obj, now):
    selected = active_curve(obj.get("curves"), now)
    return selected[1] if selected and selected[1].get("motion_type") == "ORBIT" else None


def _safe_plan(universe, ship_id, destination, radius, now):
    """Check the planned transit and destination against existing trajectories."""
    try:
        plan = build_transfer_plan(universe, ship_id, destination, radius, now=now)
    except TransferError:
        return None
    objects = universe["objects"]
    ship = objects[ship_id]
    centre = objects[destination]["location"]
    obstacles = [(oid, obj) for oid, obj in objects.items() if oid != ship_id and obj.get("sub_type") != "PROJECTILE" and (obj.get("life", 1) > 0 or obj.get("type") == "NATURAL")]
    for oid, obj in obstacles:
        clearance = (collision_radius(ship, obj) or 2) + 8
        if obj.get("type") == "NATURAL":
            if abs(distance(centre, obj["location"]) - radius) <= clearance:
                return None
        # Reject destination rings intersecting any scheduled circular orbit.
        for _, curve in curve_items(obj.get("curves")):
            if curve.get("motion_type") != "ORBIT" or (curve.get("valid_till", -1) != -1 and curve["valid_till"] <= plan.arrival_time):
                continue
            focus = objects.get(curve.get("focus1"), {}).get("location")
            if not focus:
                continue
            other_radius = float(curve.get("major_axis", 0))
            separation = distance(centre, focus)
            if abs(radius - other_radius) - clearance <= separation <= radius + other_radius + clearance:
                return None
    candidate = deepcopy(universe)
    apply_transfer_plan(candidate, plan)
    planned_ship = candidate["objects"][ship_id]
    # Sample the known moving objects through departure, transit and arrival.
    # Include a speed-dependent margin between samples.
    end = plan.arrival_time + 2
    steps = max(1, int((end - now) / .025) + 1)
    interval = (end - now) / steps
    speed = max((float(c.get("velocity", 0)) for _, c in curve_items(planned_ship.get("curves"))), default=0)
    for _, obj in obstacles:
        other_speed = max((float(c.get("velocity", 0)) for _, c in curve_items(obj.get("curves"))), default=0)
        clearance = (collision_radius(ship, obj) or 2) + (speed + other_speed) * interval + 2
        for index in range(steps + 1):
            t = now + index * interval
            a = position_for_object_at_time(planned_ship, candidate["objects"], t)
            b = position_for_object_at_time(obj, objects, t)
            if a and b and distance(a, b) <= clearance:
                return None
    return plan


# Enable these independently when tuning the difficulty of the mission.
EVASION_ENABLED = False
SEARCH_ENABLED = False


def advance_defender(universe_id, universe, now, now_ms, runner):
    objects = universe.get("objects", {})
    owner = universe.get("career_owner")
    living = {oid: obj for oid, obj in objects.items() if obj.get("life", 1) > 0}
    enemy = next(((oid, obj) for oid, obj in living.items() if obj.get("owner") == AGENT_USER_ID and is_ship(obj)), None)
    home = next((oid for oid, obj in living.items() if obj.get("owner") == AGENT_USER_ID and obj.get("type") == "NATURAL"), None)
    players = {oid: obj for oid, obj in living.items() if obj.get("owner") == owner and is_ship(obj)}
    if not enemy or not home or not players:
        return False
    ship_id, ship = enemy
    source = position_for_object_at_time(ship, objects, now)
    if not source:
        return False
    state = universe.setdefault("agent_state", {}).setdefault("level_two_defender", {})
    previous = dict(state)
    radar = []
    for obj in (ship, objects[home]):
        position = position_for_object_at_time(obj, objects, now)
        if position:
            radar.extend((position, float(a.get("radius", 0))) for a in obj.get("objects", {}).values() if a.get("type") == "RADAR")

    def detected(obj):
        p = position_for_object_at_time(obj, objects, now)
        return p is not None and any(distance(p, centre) <= radius for centre, radius in radar)

    last_hit = max((float(e.get("hit_time", -1)) for e in universe.get("events", {}).values()
        if e.get("type") == "PROJECTILE_HIT" and e.get("target_id") in (home, ship_id)
        and objects.get(e.get("source_objectid"), {}).get("owner") == owner), default=-1)
    contacts = [oid for oid, obj in players.items() if detected(obj)]
    if not state.get("active") and not contacts and last_hit < 0:
        return False
    if not state.get("active"):
        state.update(active=True, last_attack_at=now, next_evasion_at=now + 1)
    if last_hit > state.get("last_attack_at", -1):
        state["last_attack_at"] = last_hit
    player_home = state.get("known_player_star")
    if player_home not in living:
        player_home = next((oid for oid, obj in living.items() if obj.get("type") == "NATURAL" and obj.get("owner") == owner and detected(obj)), None)
        if player_home:
            state["known_player_star"] = player_home
    orbit = _orbit(ship, now)
    focus = orbit.get("focus1") if orbit else None
    visited = set(state.get("visited_stars", []))
    if focus:
        visited.add(focus)
    state["visited_stars"] = sorted(visited)
    intruders = [oid for oid, obj in players.items() if (_orbit(obj, now) or {}).get("focus1") == home]
    searching = SEARCH_ENABLED and (state.get("mode") == "ASSAULT" or now - state["last_attack_at"] >= 30) and not intruders
    state["mode"] = "ASSAULT" if searching and player_home else "SEARCHING" if searching else "DEFENDING"
    if (EVASION_ENABLED or searching) and orbit and float(ship.get("maneuver_blocked_till", -1)) <= now:
        destination = home
        if searching:
            destination = player_home
            if not destination:
                candidates = [oid for oid, obj in living.items() if obj.get("type") == "NATURAL" and oid not in visited]
                destination = min(candidates, key=lambda oid: distance(source, objects[oid]["location"])) if candidates else None
        should_evade = EVASION_ENABLED and focus == destination and (bool(intruders) or state["mode"] == "ASSAULT" or bool(contacts)) and now >= state["next_evasion_at"]
        if destination and (focus != destination or should_evade):
            rng = random.Random(f"{universe_id}:{ship_id}:{now:.3f}")
            radii = list(range(45, 151, 15)) if searching and not player_home else list(range(45, 241, 15))
            rng.shuffle(radii)
            for radius in radii:
                if focus == destination and abs(radius - float(orbit["major_axis"])) < 15:
                    continue
                plan = _safe_plan(universe, ship_id, destination, radius, now)
                if plan:
                    apply_transfer_plan(universe, plan)
                    state["next_evasion_at"] = plan.arrival_time + rng.uniform(1, 2)
                    break
            else:
                state["next_evasion_at"] = now + rng.uniform(1, 2)
    changed = state != previous
    targets = [(distance(source, p), oid) for oid, obj in players.items() if (p := position_for_object_at_time(obj, objects, now)) is not None]
    if not targets:
        return changed
    _, target_id = min(targets)
    for gun_id, gun in ship.get("objects", {}).items():
        if gun.get("type") != "GUN" or now < float(gun.get("last_fired_at", -1e9)) + float(gun.get("cooldown_seconds", 1)):
            continue
        angle = intercept_rotation(source, players[target_id], objects, now, float(gun["velocity"]), float(gun.get("range", runner.projectile_range)))
        if angle is None:
            continue
        try:
            shot = prepare_shot(universe_id, universe, ship_id, gun_id, angle, projectile_range=runner.projectile_range, projectile_blast_impact=runner.projectile_blast_impact, projectile_retention_seconds=runner.projectile_retention_seconds, client_fired_at=now, now_ms=now_ms)
        except ProjectileError:
            continue
        for path, value in shot.updates.items():
            keys = path.split("/")[2:]
            node = universe
            for key in keys[:-1]:
                node = node.setdefault(key, {})
            node[keys[-1]] = value
        changed = True
    return changed
