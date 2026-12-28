from __future__ import annotations

import os
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class UniverseGenerationConfig:
    star_count: int = 20
    star_distance_target: float = 500
    star_distance_min: float = 100
    star_distance_max: float = 2000
    star_placement_attempts: int = 100
    ship_count: int = 3
    ship_count_max: int = 3
    ship_orbit_radius: float = 150
    ship_orbit_velocity: float = 20
    gun_velocity: float = 300
    gun_hit_radius: float = 20
    gun_range: float = 400
    radar_radius: float = 300
    star_life: float = 1000
    ship_life: float = 200
    star_border_radius: float = 2
    ship_border_radius: float = 2
    gun_power: float = 50

    @classmethod
    def from_environment(cls) -> "UniverseGenerationConfig":
        config = cls(
            star_count=int(os.getenv("UNIVERSE_STAR_COUNT", "20")),
            star_distance_target=float(os.getenv("UNIVERSE_STAR_DISTANCE_TARGET", "500")),
            star_distance_min=float(os.getenv("UNIVERSE_STAR_DISTANCE_MIN", "100")),
            star_distance_max=float(os.getenv("UNIVERSE_STAR_DISTANCE_MAX", "2000")),
            star_placement_attempts=int(os.getenv("UNIVERSE_STAR_PLACEMENT_ATTEMPTS", "100")),
            ship_count=int(os.getenv("UNIVERSE_SHIP_COUNT", "3")),
            ship_count_max=int(os.getenv("UNIVERSE_SHIP_COUNT_MAX", "3")),
            ship_orbit_radius=float(os.getenv("UNIVERSE_SHIP_ORBIT_RADIUS", "150")),
            ship_orbit_velocity=float(os.getenv("UNIVERSE_SHIP_ORBIT_VELOCITY", "20")),
            gun_velocity=float(os.getenv("UNIVERSE_GUN_VELOCITY", "300")),
            gun_hit_radius=float(os.getenv("UNIVERSE_GUN_HIT_RADIUS", "20")),
            gun_range=float(os.getenv("UNIVERSE_GUN_RANGE", "400")),
            gun_power=float(os.getenv("UNIVERSE_GUN_POWER", os.getenv("PROJECTILE_BLAST_IMPACT", "50"))),
            radar_radius=float(os.getenv("UNIVERSE_RADAR_RADIUS", "300")),
            star_life=float(os.getenv("UNIVERSE_STAR_LIFE", "1000")),
            ship_life=float(os.getenv("UNIVERSE_SHIP_LIFE", "200")),
            star_border_radius=float(os.getenv("UNIVERSE_STAR_BORDER_RADIUS", "2")),
            ship_border_radius=float(os.getenv("UNIVERSE_SHIP_BORDER_RADIUS", "2")),
        )
        config.validate()
        return config

    def with_options(self, options: object) -> "UniverseGenerationConfig":
        if options is None:
            return self
        if not isinstance(options, dict):
            raise ValueError("Generation options must be an object.")
        star_count = options.get("star_count", self.star_count)
        ship_count = options.get("ship_count", self.ship_count)
        gun_range = options.get("gun_range", self.gun_range)
        radar_radius = options.get("radar_radius", self.radar_radius)
        if isinstance(star_count, bool) or not isinstance(star_count, int):
            raise ValueError("star_count must be a whole number.")
        if isinstance(ship_count, bool) or not isinstance(ship_count, int):
            raise ValueError("ship_count must be a whole number.")
        if isinstance(gun_range, bool) or not isinstance(gun_range, (int, float)):
            raise ValueError("gun_range must be a number.")
        if isinstance(radar_radius, bool) or not isinstance(radar_radius, (int, float)):
            raise ValueError("radar_radius must be a number.")
        custom_stats = {}
        for field in ("gun_power", "ship_life", "star_life", "ship_orbit_velocity"):
            value = options.get(field, getattr(self, field))
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{field} must be a positive finite number.")
            custom_stats[field] = float(value)
        config = UniverseGenerationConfig(**{
            **self.__dict__, "star_count": star_count, "ship_count": ship_count,
            "gun_range": float(gun_range), "radar_radius": float(radar_radius),
            **custom_stats,
        })
        config.validate()
        return config

    def validate(self) -> None:
        if not math.isfinite(self.gun_power) or self.gun_power <= 0:
            raise ValueError("Gun power must be positive and finite.")
        if self.star_count < 1:
            raise ValueError("UNIVERSE_STAR_COUNT must be at least 1.")
        if not 0 < self.star_distance_min <= self.star_distance_target <= self.star_distance_max:
            raise ValueError("Star distances must satisfy 0 < min <= target <= max.")
        if self.star_placement_attempts < 1:
            raise ValueError("UNIVERSE_STAR_PLACEMENT_ATTEMPTS must be at least 1.")
        if not 0 <= self.ship_count <= self.ship_count_max:
            raise ValueError(f"ship_count must be between 0 and {self.ship_count_max}.")
        if self.ship_orbit_radius <= 0 or self.ship_orbit_velocity <= 0 or self.gun_velocity <= 0 or self.gun_hit_radius <= 0 or self.gun_range <= 0 or self.radar_radius <= 0:
            raise ValueError("Starter ship and gun settings must be positive.")
        if self.star_life < 0 or self.ship_life < 0:
            raise ValueError("Starter object life values cannot be negative.")
        if self.star_border_radius < 0 or self.ship_border_radius < 0:
            raise ValueError("Starter object border radii cannot be negative.")
