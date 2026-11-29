"""解析权威小白路线工作簿的结构。"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd


EXPECTED_LINE_COLUMNS = {0: 1, 2: 2, 4: 3}
LINE_HEADER_PATTERN = re.compile(r"(\d+)号线")
EDGE_SEQUENCE_PATTERN = re.compile(r"\(\s*(E\d+(?:\s*,\s*E\d+)*)\s*\)")


class RouteTableError(ValueError):
    """路线工作簿不符合声明的契约时抛出。"""


@dataclass(frozen=True)
class ParsedRoutes:
    station_occurrences: pd.DataFrame
    segments: pd.DataFrame


def _text(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip().replace("（", "(").replace("）", ")")


def parse_edge_sequence(value: object) -> tuple[str, ...]:
    normalized = _text(value)
    match = EDGE_SEQUENCE_PATTERN.fullmatch(normalized)
    if not match:
        raise RouteTableError(f"道路边序列格式错误：{value!r}")
    return tuple(part.strip() for part in match.group(1).split(","))


def parse_route_table(raw: pd.DataFrame) -> ParsedRoutes:
    """解析 A/C/E 路线列中交替排列的站点行和道路边行。"""

    if raw.empty:
        raise RouteTableError("路线表为空")

    actual_headers: dict[int, int] = {}
    for column in range(raw.shape[1]):
        match = LINE_HEADER_PATTERN.fullmatch(_text(raw.iat[0, column]))
        if match:
            actual_headers[column] = int(match.group(1))
    if actual_headers != EXPECTED_LINE_COLUMNS:
        raise RouteTableError(
            "路线表首行必须在 A、C、E 列依次填写 1号线、2号线、3号线；"
            f"实际识别为 {actual_headers}"
        )

    spacer_columns = [
        column for column in range(raw.shape[1]) if column not in EXPECTED_LINE_COLUMNS
    ]
    populated_spacers = [
        column + 1
        for column in spacer_columns
        if any(_text(raw.iat[row, column]) for row in range(1, len(raw)))
    ]
    if populated_spacers:
        raise RouteTableError(
            f"路线表分隔列必须为空，存在数据的列：{populated_spacers}"
        )

    station_records: list[dict[str, object]] = []
    segment_records: list[dict[str, object]] = []
    for column, line_id in EXPECTED_LINE_COLUMNS.items():
        column_values = [_text(raw.iat[row, column]) for row in range(1, len(raw))]
        last_populated = max(
            (index for index, value in enumerate(column_values) if value),
            default=-1,
        )
        blank_rows = [
            index + 2
            for index, value in enumerate(column_values[: last_populated + 1])
            if not value
        ]
        if blank_rows:
            raise RouteTableError(
                f"{line_id}号线数据中间存在空行：Sheet1 第 {blank_rows} 行"
            )
        values = [
            (index + 2, value)
            for index, value in enumerate(column_values[: last_populated + 1])
        ]
        if len(values) < 3 or len(values) % 2 == 0:
            raise RouteTableError(
                f"{line_id}号线必须按站点—道路边序列交替填写，并以站点结束"
            )

        stations: list[str] = []
        edge_sequences: list[tuple[str, ...]] = []
        for position, (excel_row, value) in enumerate(values):
            if position % 2 == 0:
                if EDGE_SEQUENCE_PATTERN.fullmatch(value):
                    raise RouteTableError(
                        f"{line_id}号线 Sheet1 第 {excel_row} 行应为站点名称"
                    )
                stations.append(value)
            else:
                try:
                    edge_sequences.append(parse_edge_sequence(value))
                except RouteTableError as error:
                    raise RouteTableError(
                        f"{line_id}号线 Sheet1 第 {excel_row} 行：{error}"
                    ) from error

        if stations[0] != stations[-1]:
            raise RouteTableError(
                f"{line_id}号线未闭环：首站为 {stations[0]}，末站为 {stations[-1]}"
            )
        if len(edge_sequences) != len(stations) - 1:
            raise RouteTableError(f"{line_id}号线站点数与道路区段数不匹配")

        station_records.extend(
            {
                "line_id": line_id,
                "station_sequence": index,
                "station_name": station_name,
            }
            for index, station_name in enumerate(stations, start=1)
        )
        segment_records.extend(
            {
                "line_id": line_id,
                "segment_index": index,
                "from_station_name": stations[index - 1],
                "to_station_name": stations[index],
                "edge_ids": edge_ids,
            }
            for index, edge_ids in enumerate(edge_sequences, start=1)
        )

    return ParsedRoutes(
        station_occurrences=pd.DataFrame.from_records(station_records),
        segments=pd.DataFrame.from_records(segment_records),
    )
