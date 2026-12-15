"""Small-sample statistics for pass rates in the report."""
from math import sqrt


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """Wilson score interval for k successes in n trials (Wilson 1927)."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def rule_of_three(n: int) -> float | None:
    """Approximate upper 95% bound on the failure rate after 0 failures in n trials."""
    return 3 / n if n else None


def max_failure_rate(n: int) -> float | None:
    """Exact one-sided upper 95% bound on the failure rate after 0 failures in n trials: 1 - 0.05^(1/n).
    The rule of three (3/n) approximates it for large n but exceeds 1 for n < 3."""
    return 1 - 0.05 ** (1 / n) if n else None


def fmt_ci(k: int, n: int) -> str:
    ci = wilson(k, n)
    return f"{k}/{n} —" if ci is None else f"{k}/{n} [{ci[0]:.3f}, {ci[1]:.3f}]"
