"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
from ..models.calculate_capacity import enumerated_line_capacities
import numpy as np
from campus_traffic.scheduling.scheduling_types import AllocationSolution
from campus_traffic.scheduling.models.vehicle_allocations import FLOAT_TOLERANCE
from campus_traffic.scheduling.scheduling_types import FleetConfig
from campus_traffic.scheduling.models.dynamic_window_capacity import PeakWindowProblem
from campus_traffic.scheduling.scheduling_types import SchedulingError
from campus_traffic.scheduling.models.vehicle_allocations import decode_allocation
from campus_traffic.scheduling.models.vehicle_allocations import (
    enumerate_feasible_allocations,
)
from campus_traffic.scheduling.models.vehicle_allocations import (
    select_balanced_optimum_index,
)


class PeakWindowExactEnumerationSolver:
    """求解一个 V4 窗口，并确定性处理并列最优解。"""

    name = "peak_window_exact_enumeration"

    def __init__(self, fleet: FleetConfig = FleetConfig()) -> None:
        self._fleet = fleet
        self._feasible = enumerate_feasible_allocations(fleet)

    @property
    def feasible_count(self) -> int:
        return len(self._feasible)

    def fitness_values(self, problem: PeakWindowProblem) -> np.ndarray:
        capacity = enumerated_line_capacities(
            self._feasible,
            problem.route_lengths_m,
            self._fleet,
            problem.average_speed_kmh,
            problem.window_duration_hours,
        )
        return np.maximum(0.0, problem.demand_vector[None, :] - capacity).sum(axis=1)

    def solve(
        self, problem: PeakWindowProblem, fleet: FleetConfig
    ) -> AllocationSolution:
        return _solve_capacity_enumeration(self, problem, fleet)

    def optimal_count(self, problem: PeakWindowProblem) -> int:
        return _capacity_optimal_count(self, problem)


def _solve_capacity_enumeration(solver, problem, fleet):
    if fleet != solver._fleet:
        raise SchedulingError("精确求解器的车队配置与实验配置不一致")
    if problem.total_demand <= FLOAT_TOLERANCE:
        return AllocationSolution(
            decode_allocation((1.0, 1.0, 1.0), fleet), 0.0, solver.name
        )
    fitness = solver.fitness_values(problem)
    best_index = select_balanced_optimum_index(fitness, solver._feasible, fleet)
    allocation = tuple((int(value) for value in solver._feasible[best_index]))
    return AllocationSolution(allocation, float(fitness[best_index]), solver.name)


def _capacity_optimal_count(solver, problem):
    if problem.total_demand <= FLOAT_TOLERANCE:
        return solver.feasible_count
    fitness = solver.fitness_values(problem)
    return int(
        np.isclose(fitness, float(fitness.min()), atol=FLOAT_TOLERANCE, rtol=0.0).sum()
    )
