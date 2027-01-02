from __future__ import annotations

import math
import random
from dataclasses import replace

from career.config import CareerGenerationConfig
from career.levels.level_1 import AGENT_USER_ID
from schema.factories import new_empty_universe, new_membership
from schema.models import UniverseRecord
from universe_factory.config import UniverseGenerationConfig
from universe_factory.generator import create_ship, create_star, mount_gun, mount_radar, spawn_config


def create_level_three_universe(user_id: str, config: UniverseGenerationConfig, career: CareerGenerationConfig, seed: int | None = None) -> tuple[str, UniverseRecord, dict]:
    """Create a broad, irregular star field for the third mission."""
    rng = random.Random(seed)
    universe_id = str(rng.randrange(1000, 10_000))
    config = replace(config, star_count=15)
    universe = new_empty_universe(spawn_config(config), active=False)
    universe.update({
        "name": f"CAREER_3_{universe_id}", "career": True, "career_owner": user_id,
        "darkforest": True, "career_level": 3,
        "career_state": {"current_step": "level_3", "status": "BRIEFING", "opening_briefing": {
            "step": 0, "completed": False, "messages": ["EXPLORE THE STAR FIELD AND LOCATE THE ENEMY."]
        }},
        "participants": {user_id: {"type": "HUMAN"}, AGENT_USER_ID: {"type": "AGENT"}},
    })
    # Sample the full area of a disk, with a minimum separation so stars and
    # starting orbits cannot overlap accidentally. No rows or fixed x slots.
    separation = max(config.star_distance_min, 2 * config.ship_orbit_radius + 30)
    radius = max(2.8 * config.star_distance_target, 3 * separation)
    positions = []
    for _ in range(10000):
        angle = rng.uniform(0, math.tau)
        distance = radius * math.sqrt(rng.random())
        point = (distance * math.cos(angle), distance * math.sin(angle))
        if all(math.dist(point, other) >= separation for other in positions):
            positions.append(point)
            if len(positions) == config.star_count:
                break
    if len(positions) != config.star_count:
        raise ValueError("Could not place all Level 3 stars.")
    ids = [create_star(universe, {"x": x, "y": y}, config.star_life, config.star_border_radius) for x, y in positions]
    player_index = rng.randrange(len(ids))
    enemy_index = max(range(len(ids)), key=lambda i: math.dist(positions[i], positions[player_index]))
    player_star, enemy_star = ids[player_index], ids[enemy_index]
    ships = []
    for owner, star in ((user_id, player_star), (AGENT_USER_ID, enemy_star)):
        universe["objects"][star]["owner"] = owner
        mount_radar(universe, star, config.radar_radius)
        enemy = owner == AGENT_USER_ID
        if enemy:
            universe["objects"][star]["life"] = config.star_life / 4
            universe["objects"][star]["max_life"] = config.star_life / 4
        else:
            universe["objects"][star]["life"] = config.star_life / 2
            universe["objects"][star]["max_life"] = config.star_life / 2
        count = 3
        for index in range(count):
            ship = create_ship(universe, star, config, rng, owner,
                orbit_radius=config.ship_orbit_radius * (0.45 + 0.275 * index),
                velocity=80 if enemy else 100)
            gun = mount_gun(universe, ship, config.gun_velocity, config.gun_hit_radius, config.gun_range)
            mount_radar(universe, ship, config.radar_radius / 2 if enemy else config.radar_radius)
            if enemy:
                universe["objects"][ship]["objects"][gun]["cooldown_seconds"] = 5 / 3
                if index == 0:
                    universe.setdefault("agent_state", {}).setdefault("level_three_fleet", {})["guard_ship_id"] = ship
                else:
                    universe["objects"][ship]["life"] = config.ship_life / 2
                    universe["objects"][ship]["max_life"] = config.ship_life / 2
            else:
                ships.append(ship)
    return universe_id, universe, new_membership(player_star, ships, 0, universe_type="CAREER")
