"""从清洗表生成排课表。python src/campus_traffic/preprocessing/convert_teaching_tasks.py 清洗表.xlsx 参考表.xlsx 输出.xlsx
依赖同目录 clean_teaching_tasks.py、openpyxl 和 Codex Node 运行时（可设置 TEACHING_NODE_ROOT）。
传入 --verify 只读核对已有输出。不会覆盖已有文件。
"""

import argparse
import json
import os
import subprocess
from collections import Counter, defaultdict
from itertools import groupby, zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl
if __package__:
    from .clean_teaching_tasks import building, parse
else:
    from clean_teaching_tasks import building, parse

HEADER = "session_id course course_type order classes student_count teachers teacher_ids teacher_names room start_week end_week day start_slot end_slot".split()
TRACE = "session_id source_row teaching_class teaching_class_id course original_time original_room building".split()


def intervals(weeks):
    for _, pairs in groupby(enumerate(sorted(weeks)), lambda pair: pair[1] - pair[0]):
        values = [w for _, w in pairs]
        yield values[0], values[-1]


def teachers(row):
    ids, names = (
        [s.strip() for s in row[field].split(",")] for field in ("教工号", "教师名称")
    )
    if not all(ids + names):
        raise ValueError("教师编号或姓名为空")
    pairs = [a + b for a, b in zip(ids, names, strict=True)]
    return ["、".join(col) for col in (pairs, ids, names)]


def convert(source, catalog):
    tasks = openpyxl.load_workbook(source, read_only=True)
    sheet = tasks["sheet1"]
    sheet.reset_dimensions()
    rows = sheet.values
    fields = next(rows)
    main, trace = [HEADER], [TRACE]
    expected = Counter()
    task_ids = set()
    for index, values in enumerate(rows, 2):
        r = dict(zip(fields, values, strict=True))
        uid = r["教学班ID"]
        if not uid or uid in task_ids:
            raise ValueError(f"第{index}行教学班ID重复或为空")
        task_ids.add(uid)
        course = r["课程名称"]
        classes = r["教学班组成"].replace(";", "、")
        count = int(r["选课人数"])
        kind = r["学时类型"].removesuffix("学时")
        staff = teachers(r)
        grouped = defaultdict(set)
        times, rooms = r["上课时间"], r["教学地点"]
        for t, room in zip(times.split(";"), rooms.split(";"), strict=True):
            name = building(room)
            if name not in catalog:
                raise ValueError(f"第{index}行地点不在教学楼目录中：{room}")
            # 保持原排课分段和编号，主表只输出标准楼栋。
            label = (name, room)
            weekday, slots, weeks = parse(t)
            day = "一二三四五".index(weekday) + 1
            for start, end in slots:
                grouped[day, start, end, label].update(weeks)
                for w in weeks:
                    expected[uid, w, day, start, end, name, classes, count] += 1
        blocks = sorted(
            (lo, hi, d, a, room, b)
            for (d, a, b, room), weeks in grouped.items()
            for lo, hi in intervals(weeks)
        )
        orders = {}
        for lo, hi, d, a, (name, _), b in blocks:
            order = orders.setdefault((lo, hi), len(orders) + 1)
            sid = len(main)
            main.append(
                [
                    sid,
                    course,
                    kind,
                    order,
                    classes,
                    count,
                    *staff,
                    name,
                    lo,
                    hi,
                    d,
                    a,
                    b,
                ]
            )
            trace.append(
                [
                    sid,
                    index,
                    r["教学班"],
                    uid,
                    course,
                    times,
                    rooms,
                    name,
                ]
            )
    tasks.close()
    if len(task_ids) != len({r[3] for r in trace[1:]}) or any(
        n != 1 for n in expected.values()
    ):
        raise ValueError("存在未转换任务或重复课次，请核对清洗表")
    print(
        "任务、排课行、周课次", len(task_ids), len(main) - 1, len(expected), flush=True
    )
    return {"Sheet1": main, "排课来源": trace}, expected


def verify(file, tables, expected, types):
    wb = openpyxl.load_workbook(file, read_only=True)
    if wb.sheetnames != list(tables):
        raise ValueError("工作表不匹配")
    for s in wb:
        s.reset_dimensions()
    actual = Counter()
    for i, (row, link, ref, origin) in enumerate(
        zip_longest(
            wb["Sheet1"].rows,
            wb["排课来源"].values,
            tables["Sheet1"],
            tables["排课来源"],
        )
    ):
        if (
            row is None
            or link is None
            or [v.value for v in row] != ref
            or list(link) != origin
        ):
            raise ValueError(f"第{i + 1}行数据不匹配")
        if not i:
            continue
        data = [v.value for v in row]
        if [v.data_type for v in row] != types or data[0] != i or link[0] != i:
            raise ValueError(f"第{i + 1}行类型或编号不符")
        for week in range(data[10], data[11] + 1):
            actual[
                link[3], week, data[12], data[13], data[14], data[9], data[4], data[5]
            ] += 1
    wb.close()
    if actual != expected:
        raise ValueError("实际课次与源数据不一致")
    print("逐单元格、来源与逐周课次验证通过")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "reference", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--locations",
        type=Path,
        default=Path(__file__).resolve().parents[3] / "data/raw/locations.xlsx",
    )
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    template = openpyxl.load_workbook(args.reference, read_only=True)
    it = template["Sheet1"].rows
    if [c.value for c in next(it)] != HEADER:
        raise ValueError("参考表列名或顺序已变化")
    types = [v.data_type for v in next(it)]
    template.close()
    places = openpyxl.load_workbook(args.locations, read_only=True)
    catalog = {r[1] for r in places["Sheet1"].values if str(r[0]).startswith("T")}
    places.close()
    tables, expected = convert(args.source, catalog)
    if args.verify:
        return verify(args.output, tables, expected, types)
    if args.output.exists():
        raise FileExistsError(args.output)
    root = Path(
        os.environ.get(
            "TEACHING_NODE_ROOT",
            Path.home()
            / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node",
        )
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        staged = Path(tmp) / "schedule.xlsx"
        subprocess.run(
            [
                root / "bin/node.exe",
                "--max-old-space-size=5500",
                Path(__file__).with_suffix(".mjs"),
                root,
                staged,
            ],
            input=json.dumps(tables, ensure_ascii=False).encode(),
            check=True,
        )
        verify(staged, tables, expected, types)
        staged.rename(args.output)


if __name__ == "__main__":
    main()
