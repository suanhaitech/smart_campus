"""校验覆盖分类及计算统一服务指标。"""

from __future__ import annotations

import math

STATUSES = ("direct", "uncovered", "same_stop_excluded")


def validate_record(row: dict) -> None:
    for metric, total in (
        ("expected", "expected_boarding_count"),
        ("predicted", "predicted_boarding_count"),
    ):
        values = [row[f"{status}_{metric}"] for status in STATUSES]
        for value in [*values, row[total]]:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise ValueError("覆盖人数必须为非负有限数值")
            if metric == "predicted" and int(value) != value:
                raise ValueError("覆盖预测人数必须为整数")
        if not math.isclose(sum(values), row[total], abs_tol=1e-8, rel_tol=1e-12):
            raise ValueError("P = D + U + X 不成立")


def metrics(direct: float, uncovered: float, served: float, unmet: float) -> dict:
    if any(not math.isfinite(x) or x < 0 for x in (direct, uncovered, served, unmet)):
        raise ValueError("服务指标必须为非负有限数值")
    if not math.isclose(served + unmet, direct, abs_tol=1e-7, rel_tol=1e-12):
        raise ValueError("直达需求与供需分解不守恒")
    return {
        "direct_demand": direct,
        "uncovered_demand": uncovered,
        "effective_demand": direct + uncovered,
        "direct_coverage_rate": (
            direct / (direct + uncovered) if direct + uncovered else 1.0
        ),
        "direct_fulfillment_rate": served / direct if direct else 1.0,
        "overall_fulfillment_rate": (
            served / (direct + uncovered) if direct + uncovered else 1.0
        ),
        "overall_unmet_demand": unmet + uncovered,
        "no_effective_demand": direct + uncovered == 0,
    }
