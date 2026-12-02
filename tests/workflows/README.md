# 联调参考工作流

- [campus_traffic_n01.json](campus_traffic_n01.json) 单独运行 N01，输出配车结果字典。
- [campus_traffic_map.json](campus_traffic_map.json) 将 N01 的配车快照接到 N02，输出任务目录根部的 `campus-map.png`。两节点使用同一个任务结果目录，N02 默认选择第 1 周周一 07:30–08:00 的全部线路。

平台画布接线见 [校园交通节点](../../nodes/campus_traffic/README.md)，验收结果见 [地图工作流验收报告](../../validations/campus_traffic_map_validation_acceptance_report.md)。
