from __future__ import annotations
from dataclasses import dataclass
import math
import pandas as pd

from campus_traffic.demand.data_contracts import ACTIVITY_FLOW_COLUMNS
from campus_traffic.demand.data_contracts import FLOW_KEY_COLUMNS
from campus_traffic.demand.scenarios.walking_distances import WalkingNetwork
from campus_traffic.demand.scenarios.scenario_config import ScenarioConfig
from campus_traffic.preprocessing.build_dorm_distribution import build_class_dorm_totals

MEALS = {4: "11:50", 8: "18:20"}

@dataclass(frozen=True)
class ActivityResult:
    flows: pd.DataFrame
    cohorts: pd.DataFrame
    legs: pd.DataFrame

def _allocate(group: pd.DataFrame, share: float, dorm_ids: dict[str, str]) -> dict[int, int]:
    """使用最大余数法，并以宿舍 ID 作为可复现的同分排序依据。"""
    total = int(group["student_count_dorm"].sum())
    target = math.floor(total * share + 0.5)
    exact = {index: int(row.student_count_dorm) * share for index, row in group.iterrows()}
    result = {index: math.floor(value) for index, value in exact.items()}
    order = sorted(group.index, key=lambda index: (-(exact[index] - result[index]), dorm_ids[group.at[index, "dormitory_name"]]))
    for index in order[:target - sum(result.values())]:
        result[index] += 1
    if sum(result.values()) != target:
        raise ValueError("食堂目标人数整数分配失败")
    return result

def build_activity_result(
    course_flows: pd.DataFrame,
    timeline: pd.DataFrame,
    dorm_distribution: pd.DataFrame,
    location_document: dict,
    road_nodes: dict,
    road_edges: dict,
    scenario: ScenarioConfig,
) -> ActivityResult:
    scenario_id = scenario.id
    locations = {f["properties"]["location_id"]: f for f in location_document["features"]}
    canteens = sorted(k for k, f in locations.items() if f["properties"]["location_category"] == "dining")
    dorm_ids = {f["properties"]["location_name"]: k for k, f in locations.items() if f["properties"]["location_category"] == "dormitory"}
    if not canteens or any(not key.startswith("C") for key in canteens):
        raise ValueError("食堂地点缺失或分类错误")
    if len(dorm_ids) != sum(f["properties"]["location_category"] == "dormitory" for f in locations.values()):
        raise ValueError("宿舍名称不唯一")
    base = course_flows.loc[:, ACTIVITY_FLOW_COLUMNS].copy()
    if base.duplicated(list(FLOW_KEY_COLUMNS)).any() or base["student_count"].lt(0).any():
        raise ValueError("原课程 OD 主键重复或人数为负")
    if set(base.origin_id).union(base.destination_id) - set(locations):
        raise ValueError("原课程 OD 存在未映射地点")
    network = WalkingNetwork(road_nodes, road_edges, locations)
    eligible = timeline.loc[
        timeline["end_slot"].isin(MEALS) & timeline["movement_type"].eq("return_dormitory"),
        ["week", "day_of_week", "class_name", "end_slot", "building_id", "student_count"],
    ].copy()
    group_keys = ["week", "day_of_week", "class_name", "end_slot", "building_id"]
    if eligible.duplicated(group_keys).any():
        raise ValueError("同一班级同一餐次有重复的课后课程链")
    late = timeline.loc[timeline["start_slot"].eq(9), ["week", "day_of_week", "class_name", "building_id"]].copy()
    late_keys = ["week", "day_of_week", "class_name"]
    if late.duplicated(late_keys).any():
        raise ValueError("同一班级存在无法唯一配对的晚课")
    late = late.rename(columns={"building_id": "late_building_id"})
    eligible = eligible.merge(late, on=late_keys, how="left", validate="many_to_one")
    dorms = build_class_dorm_totals(dorm_distribution).sort_values(["class_name", "dormitory_name"], kind="stable").reset_index(drop=True)
    if set(dorms.dormitory_name) - set(dorm_ids):
        raise ValueError("宿舍分布存在未映射地点")
    joined = eligible.merge(dorms, on="class_name", how="left", validate="many_to_many", suffixes=("_course", "_dorm"))
    if joined["student_count_dorm"].isna().any():
        raise ValueError("课程班级缺少宿舍人数")
    class_totals = joined.groupby(group_keys)["student_count_dorm"].sum().sort_index()
    course_totals = eligible.set_index(group_keys)["student_count"].sort_index()
    if not class_totals.equals(course_totals):
        raise ValueError("班级课程人数与宿舍分布不守恒")
    allocations: dict[int, int] = {}
    for _, group in joined.groupby(group_keys, sort=True):
        allocations.update(_allocate(group, scenario.participation_rate, dorm_ids))
    deductions: dict[tuple, int] = {}
    added: list[dict] = []
    cohort_rows: list[dict] = []
    leg_rows: list[dict] = []

    def add_leg(row, count: int, time: str, origin: str, destination: str, flow_type: str, *, walking: bool = False) -> None:
        leg = {
            "week": int(row.week), "day_of_week": int(row.day_of_week), "time": time,
            "origin_id": origin, "origin_name": locations[origin]["properties"]["location_name"],
            "destination_id": destination, "destination_name": locations[destination]["properties"]["location_name"],
            "student_count": count, "flow_type": flow_type,
        }
        if not walking:
            added.append(leg)
        leg_rows.append({"class_name": row.class_name, "dormitory_id": dorm_ids[row.dormitory_name],
                         "end_slot": int(row.end_slot), "depart_time": "" if walking else time,
                         "service_window": "" if walking else time,
                         "travel_mode": "walk" if walking else "shuttle_candidate", **leg})

    for index, row in joined.iterrows():
        start = MEALS[int(row.end_slot)]
        origin = row.building_id
        dorm = dorm_ids[row.dormitory_name]
        late_building = row.late_building_id if int(row.end_slot) == 8 and pd.notna(row.late_building_id) else None
        if not scenario.meal_enabled:
            chosen = ""
            objective_distance = 0.0
        elif late_building is None:
            chosen = min(canteens, key=lambda c: (round(network.distance(dorm, c), 6), c))
            objective_distance = network.distance(dorm, chosen)
        else:
            chosen = min(canteens, key=lambda c: (round(network.distance(origin, c) + network.distance(c, late_building), 6), c))
            objective_distance = network.distance(origin, chosen) + network.distance(chosen, late_building)
        target = allocations[index]
        cohort_count = int(row.student_count_dorm)
        if not 0 <= target <= cohort_count:
            raise ValueError("班级宿舍分流超出人数")
        cohort_rows.append({
            "week": int(row.week), "day_of_week": int(row.day_of_week), "class_name": row.class_name,
            "end_slot": int(row.end_slot), "origin_id": origin, "dormitory_id": dorm,
            "late_building_id": late_building or "", "student_count": cohort_count,
            "scenario": scenario_id, "target_canteen_count": target, "actual_canteen_count": target,
            "dorm_meal_count": 0 if not scenario.meal_enabled else cohort_count-target, "canteen_id": chosen,
            "candidate_canteens": "" if not scenario.meal_enabled else "|".join(canteens), "network_objective_m": objective_distance,
            "feasible": True, "fallback_reason": "", "dining_mode": "baseline" if not scenario.meal_enabled else ("split" if 0 < target < cohort_count else ("canteen" if target else "dormitory")),
        })
        if target == 0:
            continue
        first = (int(row.week), int(row.day_of_week), start, origin, dorm, "return_dormitory")
        deductions[first] = deductions.get(first, 0) + target
        if late_building:
            second = (int(row.week), int(row.day_of_week), "19:00", dorm, late_building, "from_dormitory")
            deductions[second] = deductions.get(second, 0) + target
        add_leg(row, target, start, origin, chosen, "to_canteen")
        if late_building:
            add_leg(row, target, "19:00", chosen, late_building, "canteen_to_class")
        else:
            # 食堂按宿舍位置选择；返宿舍行程记录为步行。
            add_leg(row, target, "", chosen, dorm, "from_canteen", walking=True)
    indexed = base.set_index(list(FLOW_KEY_COLUMNS))
    for key, count in deductions.items():
        if key not in indexed.index or int(indexed.at[key, "student_count"]) < count:
            raise ValueError(f"课程 OD 扣减人数不足或课程链无法配对：{key}")
        indexed.at[key, "student_count"] -= count
    combined = (pd.concat([indexed.reset_index(), pd.DataFrame(added, columns=ACTIVITY_FLOW_COLUMNS)], ignore_index=True)
                if added else indexed.reset_index())
    combined = combined.loc[combined.student_count.gt(0)].groupby(list(FLOW_KEY_COLUMNS), as_index=False, sort=True).agg({
        "origin_name": "first", "destination_name": "first", "student_count": "sum",
    })
    combined = combined.loc[:, ACTIVITY_FLOW_COLUMNS].sort_values(list(FLOW_KEY_COLUMNS)).reset_index(drop=True)
    if combined.duplicated(list(FLOW_KEY_COLUMNS)).any() or combined.student_count.le(0).any():
        raise ValueError("活动 OD 存在重复主键或非正人数")
    cohorts = pd.DataFrame(cohort_rows)
    legs = pd.DataFrame(leg_rows, columns=["class_name", "dormitory_id", "end_slot", "depart_time", "service_window", "travel_mode", *ACTIVITY_FLOW_COLUMNS])
    validate_meal_conservation(combined, cohorts, legs)
    return ActivityResult(combined, cohorts, legs)


def validate_meal_conservation(combined, cohorts, legs):
    """生成后与落盘后的就餐链共用人数守恒判断。"""
    if int(cohorts.target_canteen_count.sum()) != int(cohorts.actual_canteen_count.sum()):
        raise ValueError("食堂目标与实际分流不一致")
    if int(combined.loc[combined.flow_type.eq("to_canteen"), "student_count"].sum()) != int(cohorts.actual_canteen_count.sum()):
        raise ValueError("食堂链首段人数不守恒")
    if int(legs.loc[legs.flow_type.isin(["from_canteen", "canteen_to_class"]), "student_count"].sum()) != int(cohorts.actual_canteen_count.sum()):
        raise ValueError("食堂链次段人数不守恒")
