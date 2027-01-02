from __future__ import annotations

import random
from dataclasses import replace

from career.config import CareerGenerationConfig
from career.levels.level_1 import AGENT_USER_ID
from schema.factories import new_empty_universe, new_membership
from schema.models import UniverseRecord
from universe_factory.config import UniverseGenerationConfig
from universe_factory.generator import create_star, create_ship, mount_gun, mount_radar, spawn_config


def create_level_two_universe(user_id: str, config: UniverseGenerationConfig, career: CareerGenerationConfig, seed: int | None = None) -> tuple[str, UniverseRecord, dict]:
    rng = random.Random(seed)
    universe_id = str(rng.randrange(1000, 10000))
    config = replace(config, star_count=6, ship_count=3, ship_orbit_velocity=100)
    universe = new_empty_universe(spawn_config(config), active=False)
    universe.update({
        "name": f"CAREER_2_{universe_id}", "career": True, "career_owner": user_id,
        "darkforest": True, "career_level": 2,
        "participants": {user_id: {"type": "HUMAN"}, AGENT_USER_ID: {"type": "AGENT"}},
        "career_state": {"current_step": "level_2_search", "status": "BRIEFING", "opening_briefing": {
            "step": 0, "completed": False,
            "messages": ["There is an enemy hidden in one of the stars. Find and destroy it."],
        }},
    })
    locations = [(0, 0), (1060, 300), (700, -400), (720, 240), (-260, 500), (320, 480)]
    ids = [create_star(universe, {"x": x, "y": y}, config.star_life, config.star_border_radius) for x, y in locations]
    player_star, enemy_star = ids[:2]
    ships = []
    for owner, star, count in ((user_id, player_star, 3), (AGENT_USER_ID, enemy_star, 1)):
        universe["objects"][star]["owner"] = owner
        universe["objects"][star]["life"] = 500
        universe["objects"][star]["max_life"] = 500
        mount_radar(universe, star, config.radar_radius if owner == user_id else config.radar_radius * 0.72)
        for index in range(count):
            ship = create_ship(universe, star, config, rng, owner, orbit_radius=config.ship_orbit_radius * (index + 1) / count)
            gun_id = mount_gun(universe, ship, config.gun_velocity, config.gun_hit_radius, config.gun_range)
            if owner == AGENT_USER_ID:
                universe["objects"][ship]["objects"][gun_id]["blast_impact"] = 20
            mount_radar(universe, ship, config.radar_radius if owner == user_id else config.radar_radius / 2)
            if owner == user_id:
                ships.append(ship)
    return universe_id, universe, new_membership(player_star, ships, 0, universe_type="CAREER")
