"""调度应用接口；运行目录生命周期由编排统一管理。"""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import json
import numpy as np
import pandas as pd
from campus_traffic.file_io import atomic_path, filesystem_path
from .scheduling_types import SchedulingError
from .write_scheduling_outputs import write_tables

ROUTE_FILES = (
    "route_segments.csv",
    "route_length_summary.csv",
    "route_segments.geojson",
    "station_line_mapping.csv",
)
ALLOCATION_FILES = (
    "line_demand_by_time.csv",
    "daily_line_demand.csv",
    "daily_line_demand_wide.csv",
    "od_line_allocation.csv",
    "station_service_coverage.csv",
)
from .calculate_flexible_schedule import V6_TABLES
SCHEDULE_DATA_FILES = (*V6_TABLES, "v6_summary.md")
CONVERGENCE_PLOT = "v6_convergence.png"
SCHEDULE_FILES = (*SCHEDULE_DATA_FILES, CONVERGENCE_PLOT)


def allocation_files(method):
    return ALLOCATION_FILES if method == "od_direct_equal" else ALLOCATION_FILES[:3]


@dataclass(frozen=True)
class SchedulingInputs:
    demand_run: Path
    preprocessing_run: Path
    scenario_id: str
    route_table: Path

    @property
    def demand_dir(self):
        return self.demand_run / "scenarios" / self.scenario_id


@dataclass(frozen=True)
class SchedulingArtifacts:
    directory: Path
    allocation_method: str = "od_direct_equal"
    include_convergence_plot: bool = True

    @property
    def paths(self):
        return tuple(
            self.directory / folder / name
            for folder, names in (
                ("routes", ROUTE_FILES),
                ("allocation", allocation_files(self.allocation_method)),
                ("v6", SCHEDULE_FILES if self.include_convergence_plot else SCHEDULE_DATA_FILES),
            )
            for name in names
        )


def prepare_routes(inputs, config, output_dir):
    from .read_scheduling_inputs import read_spatial_catalogs
    from .routes.parse_route_table import parse_route_table
    from .routes.build_route_catalogs import calculate_route_metrics
    from .allocation.aggregate_line_demand import build_station_line_mapping

    from .read_scheduling_inputs import check_output_directory

    check_output_directory(
        output_dir, (inputs.demand_run, inputs.preprocessing_run, inputs.route_table)
    )
    stations, edges = read_spatial_catalogs(inputs.preprocessing_run / "spatial")
    raw = pd.read_excel(filesystem_path(inputs.route_table), sheet_name="Sheet1", header=None)
    parsed = parse_route_table(raw)
    segments, summary, geojson, _ = calculate_route_metrics(
        parsed, stations, edges, config.snap_tolerance_m
    )
    mapping, diagnostics = build_station_line_mapping(
        raw, stations[["station_id", "station_name"]]
    )
    if diagnostics.unmatched_route_stations:
        raise SchedulingError("线路存在未知站点")
    write_tables(
        output_dir,
        {
            "route_segments.csv": segments,
            "route_length_summary.csv": summary,
            "station_line_mapping.csv": mapping,
        },
    )
    with atomic_path(output_dir / "route_segments.geojson") as path:
        filesystem_path(path).write_text(
            json.dumps(geojson, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return segments, mapping


def prepare_allocation(inputs, config, routes_dir, output_dir):
    from .allocation.allocate_od_demand import allocate_od
    from .allocation.aggregate_line_demand import (
        allocate_and_aggregate,
        aggregate_line_table,
        validate_station_coverage,
        validate_results,
    )

    from .read_scheduling_inputs import check_output_directory

    check_output_directory(
        output_dir,
        (inputs.demand_run, inputs.preprocessing_run, inputs.route_table, routes_dir),
    )
    base = pd.read_csv(
        filesystem_path(inputs.demand_dir / "station_demand_base.csv"), encoding="utf-8-sig"
    )
    mapping = pd.read_csv(filesystem_path(routes_dir / "station_line_mapping.csv"), encoding="utf-8-sig")
    segments = pd.read_csv(filesystem_path(routes_dir / "route_segments.csv"), encoding="utf-8-sig")
    if (
        base.empty
        or base.duplicated(
            ["week", "day_of_week", "demand_event_time", "station_id"]
        ).any()
    ):
        raise SchedulingError("站点需求为空或主键重复")
    values = base[["expected_boarding_count", "predicted_boarding_count"]].to_numpy(
        dtype=float
    )
    if (
        not np.isfinite(values).all()
        or (values < 0).any()
        or base.predicted_boarding_count.mod(1).ne(0).any()
    ):
        raise SchedulingError("站点需求必须为非负有限数，预测人数必须为整数")
    if config.allocation_method == "od_direct_equal":
        od = pd.read_csv(filesystem_path(inputs.demand_dir / "od_demand_base.csv"), encoding="utf-8-sig")
        audit, coverage, time = allocate_od(
            base,
            od,
            segments,
            inputs.preprocessing_run / "spatial/xiaobai-stops.geojson",
            mapping,
        )
        time, daily, wide = aggregate_line_table(time)
        direct = coverage[
            [
                "week",
                "day_of_week",
                "demand_event_time",
                "station_id",
                "direct_predicted",
            ]
        ].rename(columns={"direct_predicted": "predicted_boarding_count"})
        validate_results(direct, time, daily, 1e-6)
    else:
        catalog = json.loads(
            (filesystem_path(inputs.preprocessing_run / "spatial/xiaobai-stops.geojson")).read_text(
                encoding="utf-8"
            )
        )
        stations = pd.DataFrame(
            [{"station_id": f["properties"]["stop_id"]} for f in catalog["features"]]
        )
        if any(validate_station_coverage(base, stations, mapping)):
            raise SchedulingError("需求站点缺少目录或线路映射")
        time, daily, wide = allocate_and_aggregate(base, mapping)
        validate_results(base, time, daily, 1e-6)
        audit = coverage = None
    tables = dict(zip(ALLOCATION_FILES[:3], (time, daily, wide)))
    if config.allocation_method == "od_direct_equal":
        tables.update(
            {"od_line_allocation.csv": audit, "station_service_coverage.csv": coverage}
        )
    write_tables(output_dir, tables)
    return time, daily, wide


def solve_schedule(config, routes_dir, allocation_dir, output_dir, *, include_convergence_plot=True):
    from .read_scheduling_inputs import load_time_demand, load_route_lengths

    from .read_scheduling_inputs import check_output_directory

    check_output_directory(output_dir, (routes_dir, allocation_dir))
    time = load_time_demand(allocation_dir / "line_demand_by_time.csv")
    lengths = load_route_lengths(routes_dir / "route_length_summary.csv")
    return solve_prepared_schedule(
        config, time, lengths, output_dir, include_convergence_plot=include_convergence_plot
    )


def solve_prepared_schedule(config, time, lengths, output_dir, *, include_convergence_plot=True):
    from .calculate_flexible_schedule import run_v6, V6_TABLES, validate_v6_tables
    from .write_scheduling_outputs import write_text

    tables = run_v6(time, lengths, config)
    write_tables(output_dir, dict(zip(V6_TABLES, tables)))
    daily = tables[0]
    write_text(output_dir / "v6_summary.md", "\n".join([
        "# 校园交通调度 V6 | Report | 弹性投入实验", "",
        "基准在本实验内按满编精确规则计算；逐窗口逐线路保障，不读取 V5 实验结果。", "",
        f"- 满编投入：{daily.full_fleet_vehicle_hours.sum():.6g} 车时。",
        f"- GA 投入：{daily.v6_ga_vehicle_hours.sum():.6g} 车时。",
        f"- 精确最少投入：{daily.v6_exact_vehicle_hours.sum():.6g} 车时。",
        f"- GA 节省：{daily.v6_ga_saved_vehicle_hours.sum():.6g} 车时。",
        f"- 精确节省：{daily.v6_exact_saved_vehicle_hours.sum():.6g} 车时。",
        f"- GA 与精确差距：{daily.ga_vehicle_hours_gap.sum():.6g} 车时。", "",
        "待命、上线准备、调车和窗口外时间不计入运营车时；不折算金额。",
        "上线与退出不占换线额度；假定车辆能够及时到位。", "",
    ]))
    if include_convergence_plot:
        from .plot_scheduling_results import plot_lines

        representative = tables[5].groupby(["week", "day_of_week", "window"], sort=True)
        _, curve = next(iter(representative))
        plot_lines([("V6 GA", curve.iteration, curve.best_fitness)], output_dir / CONVERGENCE_PLOT,
                   xlabel="迭代", ylabel="投入车辆数之和", title="V6 GA 收敛")
    validate_v6_tables(time, lengths, config, tables)
    return tables


def prepare_schedule(inputs, config, output_dir):
    from .read_scheduling_inputs import check_output_directory

    check_output_directory(
        output_dir, (inputs.demand_run, inputs.preprocessing_run, inputs.route_table)
    )
    output_dir = Path(output_dir)
    prepare_routes(inputs, config, output_dir / "routes")
    prepare_allocation(inputs, config, output_dir / "routes", output_dir / "allocation")
    solve_schedule(
        config, output_dir / "routes", output_dir / "allocation", output_dir / "v6"
    )
    artifacts = SchedulingArtifacts(output_dir, config.allocation_method)
    validate_written_schedule(inputs, config, artifacts)
    return artifacts


def validate_written_schedule(inputs, config, artifacts):
    from .read_scheduling_inputs import load_time_demand, load_route_lengths, load_result_table
    from .calculate_flexible_schedule import validate_v6_tables
    missing = [str(path) for path in artifacts.paths if not filesystem_path(path).is_file()]
    if missing:
        raise SchedulingError(f"调度产物缺失：{missing}")
    directory = artifacts.directory
    time = load_time_demand(directory / "allocation/line_demand_by_time.csv")
    lengths = load_route_lengths(directory / "routes/route_length_summary.csv")
    tables = tuple(load_result_table(directory / "v6" / name) for name in V6_TABLES)
    metrics = validate_v6_tables(time, lengths, config, tables)
    return {**metrics, "application_solver": "v6_ga"}
