"""清洗教学任务，保持一行一项任务。用法：python src/campus_traffic/preprocessing/clean_teaching_tasks.py 输入.xlsx 新输出目录
默认仅保留主修课程。追加 --all-course-types 可按原规则处理所有开课类型。
依赖 openpyxl（只读）和 Codex 自带 Node/@oai/artifact-tool，或设置 TEACHING_NODE_ROOT。
"""

import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from itertools import groupby, zip_longest
from pathlib import Path

import openpyxl

ALIASES = {
    "北山": "北山阶梯",
    "南山": "南山阶梯",
    "逸夫楼": "逸夫楼",
    "信息科技大楼": "信息科技大楼",
    "兴教楼": "兴湘新教学楼",
    "兴湘学院三教": "兴湘旧教学楼",
    "一教楼": "第一教学楼",
    "计算中心": "计算中心",
    "外语楼": "外语楼",
    "尚美楼": "尚美楼",
    "经管楼": "经管楼",
    "行远楼": "行远楼",
    "图书馆南": "图书馆",
    "第三教学楼": "文科楼",
    "专业画室": "尚美楼",
    "设计构成室": "尚美楼",
}
EXTRA = [
    "原始行号",
    "异常类型",
    "异常原因",
    "涉及时间",
    "涉及地点",
    "处理方式",
    "处理后上课时间",
    "处理后教学地点",
]
TIME, ROOM = "上课时间", "教学地点"


def building(room):
    return next(
        (b for p, b in ALIASES.items() if room.startswith(p)),
        room if room in ALIASES.values() else None,
    )


def parse(t):
    match = re.fullmatch(r"星期([一二三四五六日])第(\d+-\d+(?:,\d+-\d+)*)节\{(.+)\}", t)
    if not match:
        raise ValueError(f"未识别时间 {t}")
    day, periods, spec = match.groups()
    weeks = set()
    for part in spec.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?周(?:\(([单双])\))?", part)
        if not m:
            raise ValueError(part)
        start, stop, parity = m.groups()
        lo, hi = int(start), int(stop or start)
        if not 1 <= lo <= hi <= 53:
            raise ValueError(part)
        weeks.update(
            w for w in range(lo, hi + 1) if not parity or w % 2 == int(parity == "单")
        )
    slots = [tuple(map(int, token.split("-"))) for token in periods.split(",")]
    if not weeks or any(not 1 <= a <= b for a, b in slots):
        raise ValueError(t)
    return day, slots, weeks


def spans(weeks, suffix=""):
    parts = []
    for _, group in groupby(enumerate(sorted(weeks)), lambda v: v[1] - v[0]):
        seq = [w for _, w in group]
        parts.append((str(seq[0]) if len(seq) == 1 else f"{seq[0]}-{seq[-1]}") + suffix)
    return ",".join(parts)


def clean(headers, rows, *, major_only=True):
    original, kept, issues = {}, {}, defaultdict(list)
    stats = Counter()
    occupied = defaultdict(set)
    events = set()
    for i, raw in rows:
        r = dict(zip(headers, raw, strict=True))
        original[i] = r

        def note(kind, detail, t="", room=""):
            issues[i].append((kind, detail, t, room))

        if major_only and (r["开课类型"] or "").strip() != "主修课程":
            note("非主修课程", f"开课类型为{r['开课类型'] or '空'}，本次仅统计主修课程")
        if r["开课状态"] == "停开":
            note("停开", "开课状态为停开")
        if not r[TIME] or not r[ROOM]:
            note(
                "排课信息缺失", "缺少" + "、".join(k for k in (TIME, ROOM) if not r[k])
            )
        if re.fullmatch(r"无|\d{4}|", r["教学班组成"].strip()):
            note("行政班级缺失", "教学班组成为空、无或仅有年份")
        n = r["选课人数"]
        if not n.isdecimal() or int(n) <= 0:
            note("选课人数无效", "选课人数不是正整数")
        exclude = i in issues
        if r["是否排课"] == "不排课" and r[TIME] and r[ROOM]:
            note("排课状态矛盾", "标记不排课但有时间及地点")
        if exclude:
            continue
        times, rooms = r[TIME].split(";"), r[ROOM].split(";")
        if len(times) != len(rooms):
            buildings = {building(v) for v in rooms}
            if len(set(rooms)) == 1:
                target = rooms[0]
            elif len(buildings) == 1 and None not in buildings:
                target = next(iter(buildings))
            else:
                note("地点对应不明", "时间与地点数量不符，无法唯一确定教学楼")
                continue
            note(
                "地点对应修正",
                f"{len(times)}段时间、{len(rooms)}个地点，统一使用{target}",
                r[TIME],
                r[ROOM],
            )
            rooms = [target] * len(times)
        result, all_weeks = [], set()
        for t, room in zip(times, rooms, strict=True):
            day, slots, weeks = parse(t)
            stats["拆分后时间段"] += len(slots)
            if day in "六日":
                stats["周末时间段"] += len(slots)
                note("周末", "不纳入工作日配车", t, room)
                continue
            if not building(room):
                stats["未匹配地点时间段"] += len(slots)
                note("未匹配地点", "暂未确定对应教学楼", t, room)
                continue
            stats["可用时间段（去重前）"] += len(slots)
            pieces = []
            for a, b in slots:
                valid = set()
                stats["展开课次（去重前）"] += len(weeks)
                for w in weeks:
                    key = (r["教学班"], w, day, a, b, room)
                    if key in events:
                        note("重复课次", f"第{w}周星期{day}第{a}-{b}节已存在", t, room)
                        continue
                    events.add(key)
                    valid.add(w)
                    for c in r["教学班组成"].split(";"):
                        for p in range(a, b + 1):
                            occupied[c, w, day, p].add(i)
                if valid:
                    all_weeks.update(valid)
                    pieces.append((a, b, valid))
            if len(pieces) == len(slots) and all(v == weeks for _, _, v in pieces):
                result.append((t, room))
            else:
                result.extend(
                    (f"星期{day}第{a}-{b}节{{{spans(v, '周')}}}", room)
                    for a, b, v in pieces
                )
        if result:
            out = r.copy()
            out[TIME], out[ROOM] = (";".join(col) for col in zip(*result))
            if out[TIME] != r[TIME]:
                out["排课起始结束周"] = spans(all_weeks, "周")
                out["排课起始周"], out["排课结束周"] = (
                    str(min(all_weeks)),
                    str(max(all_weeks)),
                )
            kept[i] = out
    conflicts = defaultdict(set)
    for (c, w, day, p), group in occupied.items():
        if len(group) > 1:
            for i in group:
                conflicts[i, day, p, tuple(sorted(group - {i}))].add(w)
    for (i, day, p, others), weeks in sorted(conflicts.items()):
        issues[i].append(
            (
                "行政班时间重叠",
                "与原表行" + ",".join(map(str, others)) + "有共同班级，可能为分流教学",
                f"星期{day}第{p}节 {spans(weeks, '周')}",
                kept[i][ROOM],
            )
        )
    stats["展开课次（去重后）"] = len(events)
    return original, kept, issues, stats, events


def report(headers, original, kept, issues, stats):
    tabs = {name: [headers + EXTRA] for name in ("整行排除", "部分修正", "保留待核查")}
    counts = Counter()
    for i in sorted(issues):
        r, out = original[i], kept.get(i)
        action = "整行排除" if not out else "部分修正" if out != r else "保留待核查"

        def join(values):
            return "\n".join(dict.fromkeys(v for v in values if v))

        kinds, details, times, places = map(join, zip(*issues[i]))
        counts.update(kinds.splitlines())
        tabs[action].append(
            list(r.values())
            + [
                i,
                kinds,
                details,
                times or r[TIME],
                places or r[ROOM],
                action,
                out[TIME] if out else "",
                out[ROOM] if out else "",
            ]
        )
    summary = [
        ["清洗统计", "数量", "统计口径"],
        ["原始教学任务", len(original), "原表非空数据行"],
        ["清洗后教学任务", len(kept), "一行一个教学任务，包含修正及提示记录"],
        ["任务保留率", len(kept) / len(original), "清洗后教学任务占原始教学任务的比例"],
        ["未修正且无提示", len(original) - len(issues), "不出现在异常明细中"],
    ]
    for title, table in tabs.items():
        summary.append([title, len(table) - 1, "按原始行号互斥归类，修正优先于提示"])
    for name, n in stats.items():
        summary.append([name, n, "通过整行筛选并完成时间地点配对后统计"])
    for kind, n in counts.most_common():
        summary.append([kind, n, "按原始行号计数，同一行可有多个原因"])
    summary.extend(
        [
            ["核对方法", None, "明细表第 BU 列起为异常说明，可用教学班ID关联清洗表"],
            [
                "修正范围",
                None,
                "仅修正时间、地点及受影响的排课周次，其他教务字段保留原值",
            ],
        ]
    )
    return {"清洗统计": summary, **tabs}


def verify(path, tables):
    book = openpyxl.load_workbook(path, read_only=True)
    if book.sheetnames != list(tables):
        raise ValueError(book.sheetnames)
    for title, data in tables.items():
        sheet = book[title]
        sheet.reset_dimensions()
        for j, (actual, expected) in enumerate(zip_longest(sheet.values, data), 1):
            if actual is None or expected is None:
                raise ValueError((title, j, "行数不一致"))
            for k, (a, b) in enumerate(zip_longest(actual, expected), 1):
                if isinstance(b, float) and isinstance(a, float) and abs(a - b) < 1e-12:
                    continue
                if (a if a != "" else None) != (b if b != "" else None):
                    raise ValueError((title, j, k, "值不一致"))
    book.close()


def main(source, dest):
    print("原表 SHA256", hashlib.sha256(source.read_bytes()).hexdigest(), flush=True)
    book = openpyxl.load_workbook(source, read_only=True)
    sheet = book["sheet1"]
    sheet.reset_dimensions()  # 教务系统导出的维度可能误报为 A1。
    rows = sheet.values
    headers = list(next(rows))
    if len(set(headers)) != 72 or len(headers) != 72:
        raise ValueError("原始字段已变化，请先核对")
    major_only = "--all-course-types" not in sys.argv[3:]
    original, kept, issues, stats, events = clean(
        headers,
        ((i, r) for i, r in enumerate(rows, 2) if any(r)),
        major_only=major_only,
    )
    book.close()
    if len({r["教学班ID"] for r in original.values()}) != len(original):
        raise ValueError("教学班ID不唯一")
    audit = report(headers, original, kept, issues, stats)
    print(audit["清洗统计"][:-2], flush=True)
    if len(kept) + len(audit["整行排除"]) - 1 != len(original):
        raise ValueError("任务数不守恒")
    clean_sheet = {"sheet1": [headers] + [list(r.values()) for r in kept.values()]}
    check = clean(
        headers, enumerate(clean_sheet["sheet1"][1:], 2), major_only=major_only
    )
    if (
        check[0] != check[1]
        or check[4] != events
        or check[3]["展开课次（去重前）"] != len(events)
    ):
        raise ValueError("二次清洗未通过")
    root = Path(
        os.environ.get(
            "TEACHING_NODE_ROOT",
            Path.home()
            / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node",
        )
    )
    dest.mkdir(parents=True, exist_ok=True)
    raw_issues = {
        "sheet1": [headers] + [list(original[i].values()) for i in sorted(issues)]
    }
    for filename, tables in [
        ("教学任务_清洗后.xlsx", clean_sheet),
        ("异常数据.xlsx", audit),
        ("异常数据原表.xlsx", raw_issues),
    ]:
        path = dest / filename
        if filename == "教学任务_清洗后.xlsx" and "--audit-only" in sys.argv[3:]:
            verify(source.parent / filename, tables)
            continue
        if "--verify" not in sys.argv[3:]:
            if path.exists():
                raise FileExistsError(path)
            subprocess.run(
                [
                    root / "bin/node.exe",
                    "--max-old-space-size=5500",
                    Path(__file__).with_suffix(".mjs"),
                    root,
                    path,
                ],
                input=json.dumps(tables, ensure_ascii=False).encode(),
                check=True,
            )
        verify(path, tables)
        print(filename, "逐单元格回读通过", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
