"""Offline classroom evidence scoring. No provider or microphone access."""
from .scorer import score_trials, nearest_rank

__all__ = ["score_trials", "nearest_rank"]
