"""Exact, seed-balanced scoring shared by formal ranking and optional self-tests."""
from collections import defaultdict
from fractions import Fraction

def quantize(value):
    scaled = (value if isinstance(value, Fraction) else Fraction(str(value))) * 1000000
    magnitude = abs(scaled)
    rounded = (2 * magnitude.numerator + magnitude.denominator) // (2 * magnitude.denominator)
    return rounded if scaled >= 0 else -rounded


def aggregate(rows):
    by_seed = defaultdict(list)
    for row in rows:
        by_seed[row["seed"]].append(Fraction(str(row.get("score", 0))))
    return quantize(sum(sum(scores) / len(scores) for scores in by_seed.values()) / len(by_seed))


