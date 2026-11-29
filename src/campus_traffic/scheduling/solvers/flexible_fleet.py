"""V6 精确枚举和真实 FEALPy GA，二者共用同一可行域。"""
from __future__ import annotations

import numpy as np

from ..models.flexible_capacity import decode_flexible_allocation
from ..scheduling_types import SchedulingError


class FlexibleFeasibleSpace:
    """完整可行域按窗口保留；联合精确选择和投影按下界剪枝。"""

    def __init__(self, first, second=None, max_reassigned=2):
        self.first = np.asarray(first, dtype=np.int64)
        self.second = None if second is None else np.asarray(second, dtype=np.int64)
        self.max_reassigned = max_reassigned
        self.dimensions = 3 if second is None else 6
        self._projection_cache = {}
        if not len(self.first) or (self.second is not None and not len(self.second)):
            raise SchedulingError("V6 无可行配置")

    def _select(self, first_cost, second_cost=None, *, exact=False):
        if self.second is None:
            return tuple(map(int, self.first[int(np.argmin(first_cost))]))
        best_key, best = None, None
        lower_second = int(second_cost.min())
        for index in np.argsort(first_cost, kind="stable"):
            if best_key is not None and first_cost[index]+lower_second > best_key[0]:
                break
            a = self.first[index]
            delta = self.second-a
            moves = np.minimum(np.maximum(delta,0).sum(axis=1), np.maximum(-delta,0).sum(axis=1))
            feasible = np.flatnonzero(moves <= self.max_reassigned)
            if not len(feasible):
                continue
            feasible = feasible[second_cost[feasible] == second_cost[feasible].min()]
            if exact:
                feasible = feasible[moves[feasible] == moves[feasible].min()]
            j = int(feasible[0])
            allocation = tuple(map(int, np.concatenate((a,self.second[j]))))
            key = (int(first_cost[index]+second_cost[j]), int(moves[j]), allocation) if exact else (int(first_cost[index]+second_cost[j]), allocation)
            if best_key is None or key < best_key:
                best_key, best = key, allocation
        if best is None:
            raise SchedulingError("V6 联合窗口没有可行配置对")
        return best

    def exact(self):
        return self._select(self.first.sum(axis=1),
                            None if self.second is None else self.second.sum(axis=1), exact=True)

    def project(self, allocation):
        key = tuple(allocation)
        if key not in self._projection_cache:
            first_cost = np.abs(self.first-np.asarray(allocation[:3])).sum(axis=1)
            second_cost = None if self.second is None else np.abs(self.second-np.asarray(allocation[3:])).sum(axis=1)
            self._projection_cache[key] = self._select(first_cost, second_cost)
        return self._projection_cache[key]


class FealpyFlexibleFleetSolver:
    name = "fealpy_flexible_fleet_genetic_alg"

    def __init__(self, config, fleet):
        from fealpy.backend import backend_manager as bm
        self.config, self.fleet = config, fleet
        bm.set_backend("numpy")
        bm.random.seed(config.seed)

    def solve(self, space):
        from fealpy.backend import backend_manager as bm
        from fealpy.opt import GeneticAlg, opt_alg_options

        dimensions = space.dimensions // 3 * 4

        def decode(weights):
            target = tuple(v for i in range(0, dimensions, 4)
                           for v in decode_flexible_allocation(weights[i:i+4], self.fleet))
            return space.project(target)

        def objective(population):
            return np.asarray([sum(decode(row)) for row in population], dtype=float)

        options = opt_alg_options(bm.random.rand(self.config.population_size, dimensions), objective,
                                  (bm.zeros(dimensions), bm.ones(dimensions)),
                                  NP=self.config.population_size, MaxIters=self.config.max_iters, Print=False)
        optimizer = GeneticAlg(options)
        if optimizer.run(params={"pc": self.config.crossover_probability,
                                 "pm": self.config.mutation_probability}) is not None:
            raise SchedulingError("当前 FEALPy GeneticAlg.run() 预期返回 None")
        allocation = decode(np.asarray(optimizer.gbest))
        if abs(float(optimizer.gbest_f)-sum(allocation)) > 1e-10:
            raise SchedulingError("V6 GA 目标值与解码结果不一致")
        return allocation, np.asarray(optimizer.curve, dtype=float)
