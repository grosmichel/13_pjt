"""근무표 수학 엔진 (CP-SAT · Greedy · 완전탐색 · 독립 검사기)."""
from .exhaustive import solve_exhaustive
from .greedy import solve_greedy
from .model import Instance

__all__ = ["Instance", "solve_exhaustive", "solve_greedy"]
