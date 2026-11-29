"""迁移的调度领域规则，保留原数值与并列选择语义。"""

from __future__ import annotations
from ..models.calculate_capacity import paired_capacity_factors
import numpy as np
from campus_traffic.scheduling.models.vehicle_allocations import FLOAT_TOLERANCE
from campus_traffic.scheduling.scheduling_types import FleetConfig
from campus_traffic.scheduling.scheduling_types import SchedulingError
from campus_traffic.scheduling.models.short_gap_capacity import ShortGapProblem
from campus_traffic.scheduling.models.short_gap_capacity import ShortGapSolution
from campus_traffic.scheduling.models.vehicle_allocations import decode_allocation
from campus_traffic.scheduling.models.vehicle_allocations import (
    enumerate_feasible_allocations,
)


class ShortGapExactEnumerationSolver:
    """枚举所有配置对，仅保留短间隔内可行的配置对。"""

    name = "short_gap_exact_enumeration"

    def __init__(
        self, fleet: FleetConfig = FleetConfig(), max_reassigned_vehicles: int = 2
    ) -> None:
        if not isinstance(max_reassigned_vehicles, int) or max_reassigned_vehicles < 0:
            raise SchedulingError("短间隔最大调动车辆数必须是非负整数")
        self._fleet = fleet
        self._max_reassigned = max_reassigned_vehicles
        feasible = enumerate_feasible_allocations(fleet)
        self._first = np.repeat(feasible, len(feasible), axis=0)
        self._second = np.tile(feasible, (len(feasible), 1))
        movement = np.abs(self._first - self._second).sum(axis=1) // 2
        mask = movement <= max_reassigned_vehicles
        self._first = self._first[mask]
        self._second = self._second[mask]
        self._movement = movement[mask]
        balanced = np.asarray(decode_allocation((1.0, 1.0, 1.0), fleet))
        self._balance_distance = np.abs(self._first - balanced).sum(axis=1) + np.abs(
            self._second - balanced
        ).sum(axis=1)
        self.raw_pair_count = len(feasible) ** 2

    @property
    def feasible_pair_count(self) -> int:
        return len(self._first)

    def _check(self, problem: ShortGapProblem, fleet: FleetConfig) -> None:
        if (
            fleet != self._fleet
            or problem.max_reassigned_vehicles != self._max_reassigned
        ):
            raise SchedulingError("短间隔求解器配置与问题配置不一致")

    def fitness_values(
        self, problem: ShortGapProblem, fleet: FleetConfig
    ) -> np.ndarray:
        self._check(problem, fleet)
        factor = paired_capacity_factors(
            problem.first.route_lengths_m,
            fleet,
            problem.first.average_speed_kmh,
            problem.first.window_duration_hours,
        )
        first = np.maximum(
            0.0, problem.first.demand_vector[None, :] - self._first * factor
        ).sum(axis=1)
        second = np.maximum(
            0.0, problem.second.demand_vector[None, :] - self._second * factor
        ).sum(axis=1)
        return first + second

    def _selected_index(self, fitness: np.ndarray) -> int:
        candidates = np.flatnonzero(
            np.isclose(fitness, float(fitness.min()), atol=FLOAT_TOLERANCE, rtol=0.0)
        )
        balance = self._balance_distance[candidates]
        candidates = candidates[balance == balance.min()]
        movement = self._movement[candidates]
        return int(candidates[np.flatnonzero(movement == movement.min())[0]])

    def solve(self, problem: ShortGapProblem, fleet: FleetConfig) -> ShortGapSolution:
        self._check(problem, fleet)
        if problem.total_demand <= FLOAT_TOLERANCE:
            balanced = decode_allocation((1.0, 1.0, 1.0), fleet)
            return ShortGapSolution(balanced, balanced, 0.0, self.name)
        fitness = self.fitness_values(problem, fleet)
        index = self._selected_index(fitness)
        return ShortGapSolution(
            tuple(map(int, self._first[index])),
            tuple(map(int, self._second[index])),
            float(fitness[index]),
            self.name,
        )

    def optimal_count(self, problem: ShortGapProblem, fleet: FleetConfig) -> int:
        fitness = self.fitness_values(problem, fleet)
        return int(
            np.isclose(fitness, fitness.min(), atol=FLOAT_TOLERANCE, rtol=0.0).sum()
        )

    def project(
        self, first: tuple[int, int, int], second: tuple[int, int, int]
    ) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
        distance = np.abs(self._first - first).sum(axis=1) + np.abs(
            self._second - second
        ).sum(axis=1)
        candidates = np.flatnonzero(distance == distance.min())
        balance = self._balance_distance[candidates]
        candidates = candidates[balance == balance.min()]
        movement = self._movement[candidates]
        index = int(candidates[np.flatnonzero(movement == movement.min())[0]])
        return (
            tuple(map(int, self._first[index])),
            tuple(map(int, self._second[index])),
        )
