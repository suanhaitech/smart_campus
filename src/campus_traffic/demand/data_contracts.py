"""需求模块拥有的人流与产物字段契约，供相关计算和读写接口共用。"""
from campus_traffic.contracts import GRID_KEY_COLUMNS

BASE_OUTPUT_COLUMNS = (
    *GRID_KEY_COLUMNS,
    "expected_boarding_count",
    "predicted_boarding_count",
)

SIMULATION_OUTPUT_COLUMNS = (
    "simulation_run_id",
    *GRID_KEY_COLUMNS,
    "simulated_boarding_count",
)

FLOW_REQUIRED_COLUMNS = (
    "week",
    "day_of_week",
    "time",
    "origin_id",
    "destination_id",
    "student_count",
    "flow_type",
)

FLOW_KEY_COLUMNS = (
    "week",
    "day_of_week",
    "time",
    "origin_id",
    "destination_id",
    "flow_type",
)

ACTIVITY_FLOW_COLUMNS = (
    "week", "day_of_week", "time", "origin_id", "origin_name",
    "destination_id", "destination_name", "student_count", "flow_type",
)
