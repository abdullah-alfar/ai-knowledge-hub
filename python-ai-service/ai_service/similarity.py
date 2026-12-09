"""Cosine similarity using only Python's standard library."""

import math
from collections.abc import Sequence


def _unit_vector(vector: Sequence[float]) -> list[float]:
    if not isinstance(vector, (list, tuple)) or not vector:
        raise ValueError("A vector must be a nonempty list or tuple of numbers")
    for number in vector:
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise ValueError("Vector coordinates must be finite numbers")
        try:
            finite = math.isfinite(number)
        except OverflowError as exc:
            raise ValueError("Vector coordinate exceeds supported numeric range") from exc
        if not finite:
            raise ValueError("Vector coordinates must be finite numbers")
    scale = max(abs(number) for number in vector)
    if scale == 0:
        raise ValueError("A zero vector has no direction; cosine similarity is undefined")
    # Scaling cancels in the cosine formula and prevents overflow/underflow
    # when squaring unusually large or small coordinates.
    scaled = [number / scale for number in vector]
    length = math.sqrt(math.fsum(number * number for number in scaled))
    return [number / length for number in scaled]


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Return dot(a, b) / (length(a) * length(b)), bounded to [-1, 1]."""
    unit_left = _unit_vector(left)
    unit_right = _unit_vector(right)
    if len(unit_left) != len(unit_right):
        raise ValueError("Vectors must have equal dimensions")
    score = math.fsum(a * b for a, b in zip(unit_left, unit_right, strict=True))
    # Floating-point rounding can otherwise produce e.g. 1.0000000000000002.
    return max(-1.0, min(1.0, score))
