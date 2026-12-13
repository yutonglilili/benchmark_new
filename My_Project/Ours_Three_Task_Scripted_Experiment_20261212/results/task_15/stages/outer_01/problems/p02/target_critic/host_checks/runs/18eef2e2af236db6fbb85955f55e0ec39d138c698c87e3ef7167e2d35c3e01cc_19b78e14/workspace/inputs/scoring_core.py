"""Exact, seed-balanced scoring shared by formal ranking and optional self-tests."""
from collections import defaultdict
from fractions import Fraction

def quantize(value):
    scaled = (value if isinstance(value, Fraction) else Fraction(str(value))) * 1000000
    magnitude = abs(scaled)
    rounded = (2 * magnitude.numerator + magnitude.denominator) // (2 * magnitude.denominator)
    return rounded if scaled >= 0 else -rounded


def aggregate_exact(rows):
    by_seed = defaultdict(list)
    for row in rows:
        score = row["score"]
        if type(score) not in (int, float) or score < 0:
            raise ValueError("aggregate requires scored quality rows")
        by_seed[row["seed"]].append(Fraction(str(score)))
    if not by_seed:
        raise ValueError("cannot aggregate an empty quality set")
    return sum(sum(scores) / len(scores) for scores in by_seed.values()) / len(by_seed)


def aggregate(rows):
    return quantize(aggregate_exact(rows))


def threshold_met(score, threshold):
    return score >= Fraction(str(threshold))


