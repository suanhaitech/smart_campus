from __future__ import annotations
from typing import Sequence
from functools import partial
import numpy as np
import pandas as pd
from campus_traffic.contracts import WEEKS, DAYS_OF_WEEK, DEMAND_EVENT_TIMES, GRID_KEY_COLUMNS, make_issue as contract_issue

from campus_traffic.demand.data_contracts import BASE_OUTPUT_COLUMNS
from campus_traffic.demand.diagnostics import BlockingValidationError
STAGE_NAME = 'course_driven_station_demand'
make_issue = partial(contract_issue, stage=STAGE_NAME)

def build_complete_grid(station_ids: Sequence[str]) -> pd.DataFrame:
    """按契约周次、工作日、需求时刻及传入站点生成完整网格。"""

    index = pd.MultiIndex.from_product(
        [WEEKS, DAYS_OF_WEEK, DEMAND_EVENT_TIMES, station_ids],
        names=list(GRID_KEY_COLUMNS),
    )
    grid = index.to_frame(index=False)
    grid["week"] = grid["week"].astype("int64")
    grid["day_of_week"] = grid["day_of_week"].astype("int64")
    return grid

def attach_grid_indices(od_df: pd.DataFrame, grid: pd.DataFrame) -> pd.DataFrame:
    """为每条 OD 记录附加稳定的输出网格位置。"""

    indexed_grid = grid.assign(_grid_index=np.arange(len(grid), dtype="int64"))
    result = od_df.merge(
        indexed_grid,
        on=list(GRID_KEY_COLUMNS),
        how="left",
        validate="many_to_one",
    )
    if result["_grid_index"].isna().any():
        raise BlockingValidationError(
            [
                make_issue(
                    "od_demand",
                    "missing_grid_assignment",
                    "存在无法映射到完整站点网格的 OD",
                    source_id="week|day_of_week|demand_event_time|station_id",
                )
            ]
        )
    result["_grid_index"] = result["_grid_index"].astype("int64")
    return result

def build_base_demand(od_df: pd.DataFrame, grid: pd.DataFrame) -> pd.DataFrame:
    """先汇总 OD 的浮点期望值，再在站点级统一取整。"""

    expected = np.bincount(
        od_df["_grid_index"].to_numpy(dtype="int64"),
        weights=od_df["expected_boarding_count"].to_numpy(dtype="float64"),
        minlength=len(grid),
    )
    result = grid.copy()
    result["expected_boarding_count"] = expected
    result["predicted_boarding_count"] = np.floor(expected + 0.5).astype("int64")
    return result.loc[:, list(BASE_OUTPUT_COLUMNS)]
