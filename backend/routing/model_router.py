"""Multi-model complexity router tracking capability tier, latency, and inference cost."""

from typing import Any


MODEL_TIERS: dict[str, dict[str, Any]] = {
    "fast_deterministic": {"model": "nova-planner-fast", "unit_cost_usd": 0.004},
    "mid_tier": {"model": "gemini-2.5-flash / gpt-4o-mini", "unit_cost_usd": 0.025},
    "frontier": {"model": "claude-3.5-sonnet / gpt-4o", "unit_cost_usd": 0.140},
}


class MultiModelRouter:
    """Routes planning & exception resolution to the optimal model tier based on risk and conflicts."""

    @staticmethod
    def select_tier(conflicts_found: int, changes_found: int, ui_healed: bool = False) -> tuple[str, float]:
        if conflicts_found > 0 or ui_healed:
            cfg = MODEL_TIERS["mid_tier"]
            return cfg["model"], float(cfg["unit_cost_usd"])
        if changes_found > 6:
            cfg = MODEL_TIERS["frontier"]
            return cfg["model"], float(cfg["unit_cost_usd"])
        cfg = MODEL_TIERS["fast_deterministic"]
        return cfg["model"], float(cfg["unit_cost_usd"])
