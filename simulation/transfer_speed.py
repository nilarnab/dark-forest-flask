"""Analytic speed envelope shared by scheduled player transfers."""


PLAYER_SPEED_BOOST = 50.0


def transfer_profile(length, velocity, boost=PLAYER_SPEED_BOOST):
    ramp = min(3.0, length / (2 * velocity + boost))
    duration = (length + boost * ramp) / (velocity + boost)
    return duration, ramp


def curve_distance(curve, elapsed):
    velocity = float(curve.get("velocity", 0))
    boost = float(curve.get("speed_boost", 0))
    ramp = float(curve.get("speed_ramp_seconds", 0))
    if boost <= 0 or ramp <= 0:
        return velocity * max(0.0, elapsed)
    duration = float(curve["valid_till"]) - float(curve["valid_from"])
    t = max(0.0, min(duration, elapsed))

    def integral(x):
        if x <= 0:
            return 0.0
        if x >= ramp:
            return x - ramp / 2
        u = x / ramp
        return ramp * (u**3 - u**4 / 2)

    return velocity * t + boost * (integral(t) - integral(t - (duration - ramp)))


def player_transfer_profile(universe, object_id, length, velocity):
    owner = universe["objects"][object_id].get("owner")
    participant = (universe.get("participants") or {}).get(owner) or {}
    if not owner or participant.get("type") == "AGENT" or owner.startswith("agent_"):
        return length / velocity, {}
    duration, ramp = transfer_profile(length, velocity)
    return duration, {"speed_boost": PLAYER_SPEED_BOOST, "speed_ramp_seconds": ramp}
