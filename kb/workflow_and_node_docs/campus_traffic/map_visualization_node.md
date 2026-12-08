# N02 校园地图可视化

工作流连线与验证计划见[校园配车地图工作流设计](campus_traffic_workflow_design.md)。编写规范与测试入口见[校园交通研发文档索引](README.md#规范与验证)。

## 功能说明

从 N01 已完成运行的快照读取指定窗口和线路，生成一张校园配车地图。用户可在 N02 节点面板调整教学周、星期、时段和线路。

节点校验清单版本、配套文件的大小和哈希，以及需求、配车、线路和站点之间的引用关系。通过校验后，使用 Matplotlib Agg 绘制校园道路、道路节点、教学楼、宿舍、食堂与地名，叠加对应路线、服务站点和配车摘要。PNG 与校园地图网页共用配色。单线路模式保留校园底图与取景范围，仅绘制所选线路及其服务站点。中文地名字形缺失时以地点编号回退。参数或快照校验失败时，已存在的有效图片保留原样。 [快照校验](../../../src/campus_traffic/visualization/validate_snapshot.py) · [地图渲染](../../../src/campus_traffic/visualization/render_map_preview.py) · [地图配色](../../../src/campus_traffic/campus-map/src/map-palette.json)

| 声明项 | 值 |
| --- | --- |
| 节点 ID | `campus_traffic.map_visualization` |
| 版本 | `1.0.0` |
| 节点分类 | `result.visualization` |
| 语义角色（`semantic_role`） | `sink` |
| 物理域（`physics_domains`） | `general` |
| 源代码位置 | [map_visualization.py](../../../nodes/campus_traffic/map_visualization.py) |
| 导出定义 | [map_visualization.json](../../../nodes/campus_traffic/map_visualization.json) |

## 属性

| 属性标题 | 端口名 | 类型 | 默认值与要求 | 含义及范围 |
| --- | --- | --- | --- | --- |
| 校园交通快照清单 | `snapshot_manifest` | `file` | 无默认值，必填 | N01 输出的 `snapshot.json`，同目录的快照文件应可读取 |
| 任务结果目录 | `storage` | `file` | 无默认值，必填 | 已存在且可写的任务目录。平台使用与 N01 同一个「存储」 |
| 教学周 | `week` | `int` | `1` | 最小值 `1`，最大值 `18` |
| 星期 | `day_of_week` | `int` | `1` | 最小值 `1`，最大值 `5`。从周一至周五依次编号 |
| 时段开始时间 | `window_start` | `menu` | `07:30` | 值为窗口开始时间。可选 `07:30`、`09:40`、`11:50`、`14:00`、`16:10`、`18:20`、`19:00`、`21:10`。每个窗口 30 分钟 |
| 线路 | `line` | `menu` | `all` | `all` 展示全部线路。字符串 `1`、`2`、`3` 各自展示对应线路及其服务站点 |

## 输出

成功出图后，节点在任务结果目录根部同时保存 `description.json`，内容为 `{"type": "campus-map"}`，供平台识别校园地图可视化。

| 输出标题 | 端口名 | 类型 | 结果及用途 |
| --- | --- | --- | --- |
| 校园配车地图 | `map_image` | `file` | `<storage>/campus-map.png` 的绝对路径。该文件为平台工作流的最终展示产物，成功重绘时原子替换同名 PNG |
