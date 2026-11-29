"""独立 V6 实验：自身建立服务基准，在基准内最小化运营车时。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from campus_traffic.contracts import SERVICE_WINDOWS
from .models.dynamic_window_capacity import PeakWindowProblem
from .models.short_gap_capacity import ShortGapProblem, SHORT_GAP_WINDOWS
from .models.flexible_capacity import (
    flexible_supply_details, service_feasible_allocations, vehicle_adjustment,
)
from .models.vehicle_allocations import FLOAT_TOLERANCE
from .read_scheduling_inputs import window_demand_matrix
from .scheduling_types import SchedulingError
from .solvers.exact_enumeration import PeakWindowExactEnumerationSolver
from .solvers.exact_short_gap import ShortGapExactEnumerationSolver
from .solvers.flexible_fleet import FlexibleFeasibleSpace

V6_TABLES = ("daily_schedule_v6.csv", "time_window_schedule_v6.csv", "short_gap_transition_v6.csv",
             "v6_validation.csv", "service_baseline_v6.csv", "convergence.csv")


def _calculate(time, lengths, config, ga_provider):
    fleet = config.fleet
    single = PeakWindowExactEnumerationSolver(fleet)
    paired = ShortGapExactEnumerationSolver(fleet, config.max_reassigned)
    pair_indices = [i for i, (start, _) in enumerate(SERVICE_WINDOWS) if start in SHORT_GAP_WINDOWS]
    rows, bases, transitions, validations, curves, days = [], [], [], [], [], []
    for (week, day), group in time.groupby(["week", "day_of_week"], sort=True):
        key = (int(week), int(day))
        matrix = window_demand_matrix(group)
        problems = [PeakWindowProblem(tuple(map(float, values)), lengths, config.average_speed_kmh,
                                     config.window_duration_hours) for values in matrix]
        joint = paired.solve(ShortGapProblem(problems[pair_indices[0]], problems[pair_indices[1]], config.max_reassigned), fleet)
        baseline = {i: single.solve(p, fleet).allocation for i, p in enumerate(problems) if i not in pair_indices}
        baseline.update(zip(pair_indices, (joint.first_allocation, joint.second_allocation)))
        allocations, ran = {}, {}
        units = [(i,) for i in range(len(problems)) if i not in pair_indices] + [tuple(pair_indices)]
        for indices in units:
            label = "+".join(SERVICE_WINDOWS[i][0] for i in indices)
            zero = sum(problems[i].total_demand for i in indices) <= FLOAT_TOLERANCE
            if zero:
                exact = ga = (fleet.min_vehicles_per_line,) * (3*len(indices))
                curve = np.full(config.ga.max_iters, sum(ga), dtype=float)
            else:
                candidates = [
                    np.asarray([[fleet.min_vehicles_per_line]*3], dtype=np.int64)
                    if problems[i].total_demand <= FLOAT_TOLERANCE
                    else service_feasible_allocations(problems[i], baseline[i], fleet)
                    for i in indices
                ]
                space = FlexibleFeasibleSpace(*candidates, max_reassigned=config.max_reassigned)
                exact = space.exact()
                ga, curve = ga_provider(key, label, space)
                # 不信任求解器返回值，配置必须属于完整可行域。
                if len(ga) != len(exact) or space.project(ga) != tuple(ga):
                    raise SchedulingError("V6 GA 返回不可行配置")
                if sum(ga) < sum(exact):
                    raise SchedulingError("V6 GA 投入非法优于精确最优值")
            curve = np.asarray(curve, dtype=float)
            if curve.shape != (config.ga.max_iters,) or not np.isfinite(curve).all() or (curve < sum(exact)).any():
                raise SchedulingError("V6 收敛记录无效")
            if abs(float(curve[-1])-sum(ga)) > FLOAT_TOLERANCE:
                raise SchedulingError("V6 收敛终值与配置不一致")
            for iteration, value in enumerate(curve, 1):
                curves.append(dict(week=key[0], day_of_week=key[1], window=label,
                                   iteration=iteration, best_fitness=float(value), ga_ran=not zero))
            for j, i in enumerate(indices):
                allocations[i] = (tuple(ga[j*3:j*3+3]), tuple(exact[j*3:j*3+3]))
                ran[i] = problems[i].total_demand > FLOAT_TOLERANCE
        daily = dict(week=key[0], day_of_week=key[1], full_fleet_vehicle_hours=fleet.total_vehicles*len(SERVICE_WINDOWS)*config.window_duration_hours)
        for i, (start, end) in enumerate(SERVICE_WINDOWS):
            problem = problems[i]
            base_unmet = flexible_supply_details(baseline[i], problem, fleet)[2]
            base = dict(week=key[0], day_of_week=key[1], window_start=start, window_end=end,
                        short_gap_constraint_applies=i in pair_indices)
            row = dict(base, ga_ran=ran[i], total_demand=problem.total_demand,
                       window_duration_hours=config.window_duration_hours,
                       fleet_limit=fleet.total_vehicles, min_vehicles_per_line=fleet.min_vehicles_per_line,
                       vehicle_capacity=fleet.vehicle_capacity, average_speed_kmh=config.average_speed_kmh,
                       **{f"line_{line}_length_m": lengths[line-1] for line in (1,2,3)})
            valid = True
            decomposition_valid = True
            fleet_valid = True
            for line in range(1, 4):
                base[f"line_{line}_vehicles"] = baseline[i][line-1]
                base[f"line_{line}_demand"] = problem.demand[line-1]
                base[f"line_{line}_unmet_demand"] = base_unmet[line-1]
                row[f"line_{line}_demand"] = problem.demand[line-1]
                row[f"line_{line}_baseline_unmet_demand"] = base_unmet[line-1]
            bases.append(base)
            for role, allocation in zip(("ga", "exact"), allocations[i]):
                capacity, served, unmet = flexible_supply_details(allocation, problem, fleet)
                valid &= bool(np.all(unmet <= base_unmet + FLOAT_TOLERANCE))
                decomposition_valid &= bool(np.allclose(served+unmet, problem.demand_vector,
                                                        rtol=0, atol=FLOAT_TOLERANCE))
                fleet_valid &= min(allocation) >= fleet.min_vehicles_per_line and sum(allocation) <= fleet.total_vehicles
                row[f"v6_{role}_active_vehicles"] = sum(allocation)
                row[f"v6_{role}_idle_vehicles"] = fleet.total_vehicles-sum(allocation)
                row[f"v6_{role}_vehicle_hours"] = sum(allocation)*config.window_duration_hours
                for metric, values in (("vehicles", allocation), ("capacity", capacity),
                                       ("served_demand", served), ("unmet_demand", unmet)):
                    for line, value in enumerate(values, 1):
                        row[f"v6_{role}_line_{line}_{metric}"] = value
                for line in range(1, 4):
                    row[f"v6_{role}_line_{line}_fulfillment_rate"] = 1.0 if problem.demand[line-1] <= FLOAT_TOLERANCE else served[line-1]/problem.demand[line-1]
                row[f"v6_{role}_total_served_demand"] = float(served.sum())
                row[f"v6_{role}_total_unmet_demand"] = float(unmet.sum())
                row[f"v6_{role}_fulfillment_rate"] = 1.0 if problem.total_demand <= FLOAT_TOLERANCE else float(served.sum())/problem.total_demand
                for name in ("active_vehicles", "vehicle_hours", "total_unmet_demand"):
                    column = f"v6_{role}_{name}"
                    daily[column] = daily.get(column, 0) + row[column]
            row["ga_vehicle_hours_gap"] = row["v6_ga_vehicle_hours"]-row["v6_exact_vehicle_hours"]
            rows.append(row)
            validations.append(dict(week=key[0], day_of_week=key[1], window_start=start,
                                    service_guarantee_valid=valid, fleet_constraints_valid=fleet_valid,
                                    supply_decomposition_valid=decomposition_valid,
                                    all_constraints_valid=valid and fleet_valid and decomposition_valid))
            if not (valid and fleet_valid and decomposition_valid):
                raise SchedulingError("V6 逐窗口逐线服务保障失败")
        transition = dict(week=key[0], day_of_week=key[1], from_window_start=SHORT_GAP_WINDOWS[0],
                          to_window_start=SHORT_GAP_WINDOWS[1], max_reassigned_vehicles=config.max_reassigned,
                          from_window_end=dict(SERVICE_WINDOWS)[SHORT_GAP_WINDOWS[0]],
                          to_window_end=dict(SERVICE_WINDOWS)[SHORT_GAP_WINDOWS[1]],
                          gap_start=dict(SERVICE_WINDOWS)[SHORT_GAP_WINDOWS[0]], gap_end=SHORT_GAP_WINDOWS[1],
                          gap_duration_minutes=10)
        for role_index, role in enumerate(("ga", "exact")):
            first, second = (allocations[i][role_index] for i in pair_indices)
            move, enter, leave = vehicle_adjustment(first, second)
            if move > config.max_reassigned:
                raise SchedulingError("V6 短间隔换线超限")
            for endpoint, allocation in (("from", first), ("to", second)):
                for line, value in enumerate(allocation, 1):
                    transition[f"v6_{role}_{endpoint}_line_{line}_vehicles"] = value
            transition.update({f"v6_{role}_reassigned_vehicles": move, f"v6_{role}_entered_vehicles": enter,
                               f"v6_{role}_exited_vehicles": leave})
            saved = daily["full_fleet_vehicle_hours"]-daily[f"v6_{role}_vehicle_hours"]
            daily[f"v6_{role}_saved_vehicle_hours"] = saved
            daily[f"v6_{role}_saving_rate"] = saved/daily["full_fleet_vehicle_hours"]
        daily["ga_vehicle_hours_gap"] = daily["v6_ga_vehicle_hours"]-daily["v6_exact_vehicle_hours"]
        daily["is_ga_optimal"] = abs(daily["ga_vehicle_hours_gap"]) <= FLOAT_TOLERANCE
        transitions.append(transition)
        days.append(daily)
    return tuple(pd.DataFrame(values) for values in (days, rows, transitions, validations, bases, curves))


def run_v6(time, lengths, config):
    from .solvers.flexible_fleet import FealpyFlexibleFleetSolver
    solver = FealpyFlexibleFleetSolver(config.ga, config.fleet)
    return _calculate(time, lengths, config, lambda key, label, space: solver.solve(space))


def validate_v6_tables(time, lengths, config, tables):
    daily, windows, transitions, validation, baseline, convergence = tables
    if daily.empty or windows.duplicated(["week", "day_of_week", "window_start"]).any():
        raise SchedulingError("V6 结果为空或窗口重复")
    indexed = windows.set_index(["week", "day_of_week", "window_start"])

    def recorded(key, label, space):
        allocation = tuple(indexed.loc[(*key, start), f"v6_ga_line_{line}_vehicles"]
                           for start in label.split("+") for line in (1, 2, 3))
        if any(not isinstance(value, (int, np.integer)) for value in allocation):
            raise SchedulingError("V6 GA 车辆数必须为整数")
        curve = convergence.loc[convergence.week.eq(key[0]) & convergence.day_of_week.eq(key[1])
                                & convergence.window.eq(label)].sort_values("iteration").best_fitness.to_numpy()
        return allocation, curve

    expected = _calculate(time, lengths, config, recorded)
    for name, actual, wanted in zip(V6_TABLES, tables, expected):
        try:
            pd.testing.assert_frame_equal(actual.reset_index(drop=True), wanted, check_dtype=False,
                                          rtol=0, atol=FLOAT_TOLERANCE)
        except AssertionError as error:
            raise SchedulingError(f"V6 落盘验收失败：{name}: {error}") from error
    return {"days": len(daily), "windows": len(windows), "solver": "v6_ga_and_exact"}
