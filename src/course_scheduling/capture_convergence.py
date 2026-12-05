# -*- coding: utf-8 -*-
"""
收敛数据采集脚本：按 timetable_example.py 的建模流程运行一次元启发式排课，
保存 optimizer.curve（每代最优适应度）与最终 gbest 到 CSV，并输出关键统计。
不修改 timetable_example.py 本体。

用法（在 fastApi/algorithm 目录下）：
    python capture_convergence.py
"""
import csv
import time
from pathlib import Path

from fealpy.backend import backend_manager as bm
from fealpy.opt import opt_alg_options, initialize, HybridCrossoverKangarooEscapeOpt

from verify_timetable_gbest import build_scheduling
from timetable_example import DEFAULT_POPULATION_SIZE, DEFAULT_MAX_ITERATIONS


def main():
    t0 = time.perf_counter()
    scheduling, _ = build_scheduling()
    print(f"问题重建耗时: {time.perf_counter() - t0:.1f} s")

    num_units = scheduling.problem.n_course
    lb, ub = scheduling.get_bounds()
    x0 = initialize(DEFAULT_POPULATION_SIZE, num_units, ub, lb)
    evaluate = lambda candidate: scheduling.evaluate(candidate)
    optimizer_option = opt_alg_options(
        x0, evaluate, (lb, ub), DEFAULT_POPULATION_SIZE, MaxIters=DEFAULT_MAX_ITERATIONS
    )
    optimizer = HybridCrossoverKangarooEscapeOpt(optimizer_option)
    optimizer.run()

    elapsed = time.perf_counter() - t0
    print(f"fitness: {optimizer.gbest_f}")
    print(f"Running time: {elapsed:.2f} s")

    curve = bm.to_numpy(optimizer.curve)
    zero_iters = [i + 1 for i, v in enumerate(curve) if v == 0]
    first_zero = zero_iters[0] if zero_iters else None
    print(f"首次 fitness 为 0 的迭代号: {first_zero}")
    print(f"收敛曲线长度: {len(curve)}, 末值: {curve[-1]}")

    out_dir = Path(__file__).resolve().parent
    curve_path = out_dir / "convergence_curve.csv"
    with open(curve_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["iteration", "best_fitness"])
        for i, v in enumerate(curve, start=1):
            writer.writerow([i, v])
    print(f"收敛曲线已导出: {curve_path}")

    gbest_path = out_dir / "convergence_gbest.csv"
    gbest = bm.to_numpy(optimizer.gbest)
    with open(gbest_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["var_index", "value"])
        for i, v in enumerate(gbest, start=1):
            writer.writerow([i, v])
    print(f"gbest 已导出: {gbest_path}")


if __name__ == "__main__":
    main()
