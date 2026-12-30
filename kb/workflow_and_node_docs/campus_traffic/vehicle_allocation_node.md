# 现有双节点 N01 校园交通分析与车辆配置

**现行接口，供兼容与复算使用。** 四节点方案将此节点拆为 [N01 数据预处理](preprocessing_node.md)、[N02 需求预测](demand_prediction_node.md)、[N03 车辆分配](fleet_allocation_node.md)。本文中的 N02 指现有[地图节点](map_visualization_node.md)。

工作流连线与验证计划见[校园配车地图工作流设计](campus_traffic_workflow_design.md)。编写规范与测试入口见[校园交通研发文档索引](README.md#规范与验证)。

**相关知识**　[数据预处理](../../topics/campus_traffic/02_业务驱动的校园交通数据预处理.md) · [乘车需求](../../topics/campus_traffic/03_从活动OD到潜在乘车需求.md) · [分层建模](../../topics/campus_traffic/04_需求驱动的校园交通调度分层建模/README.md) · [V6 弹性配置](../../topics/campus_traffic/07_基于服务保障的弹性车辆配置.md)

## 功能说明

根据七份校园工作簿，估计三条小白固定线路的乘车需求，计算秋季第 2–18 周共 765 个服务窗口的车辆配置。节点输出配车结果及本次运行的完整地图快照，供 N02 校验及交互式结果页读取。

节点使用当前 Python 解释器启动独立应用进程。空间、课表和住宿数据经清洗后，在 S2 情景下估计起讫需求。S2 的目标就餐参与比例为 40%。可由同一条有向线路直达的需求在候选线路间均分。V6 弹性配车以满编 30 辆时逐线逐窗口的直达未满足需求为上限，使用 FEALPy 遗传算法搜索运营车时较少的方案，并与精确解对照。每线至少投入 4 辆，合计至多 30 辆。18:50–19:00 的短间隔最多换线 2 辆。应用完成校验后只发布 8 个快照文件，计算中间文件随临时目录清理。 [应用执行入口](../../../src/campus_traffic/workflows/run_and_publish.py) · [V6 配车实现](../../../src/campus_traffic/scheduling/calculate_flexible_schedule.py)

| 声明项 | 值 |
| --- | --- |
| 节点 ID | `campus_traffic.vehicle_allocation` |
| 版本 | `3.0.0` |
| 节点分类 | `optimization.result` |
| 语义角色（`semantic_role`） | `solver` |
| 物理域（`physics_domains`） | `general` |
| 源代码位置 | [vehicle_allocation.py](../../../nodes/campus_traffic/vehicle_allocation.py) |
| 导出定义 | [vehicle_allocation.json](../../../nodes/campus_traffic/vehicle_allocation.json) |

## 属性

| 属性标题 | 端口名 | 类型 | 默认值与要求 | 含义 |
| --- | --- | --- | --- | --- |
| 排课数据 | `course_schedule` | `file` | 无默认值，必填 | 提供 `.xlsx` 工作簿的 `Sheet1`，含教学周、星期、节次、班级和上课地点 |
| 学生及住宿数据 | `student_data` | `file` | 无默认值，必填 | 从 `.xls` 或 `.xlsx` 的 `sheet1` 读取班级和楼栋名称，按行政班汇总人数，无需性别 |
| 校园地点数据 | `locations` | `file` | 无默认值，必填 | 提供教学楼、宿舍和食堂等地点的标识、坐标 |
| 道路节点数据 | `road_nodes` | `file` | 无默认值，必填 | 提供道路节点标识、坐标，供道路边引用 |
| 道路边数据 | `road_edges` | `file` | 无默认值，必填 | 提供路段及其端点连接关系，用于构建路径和计算距离 |
| 小白站点数据 | `xiaobai_stops` | `file` | 无默认值，必填 | 提供站点标识、坐标、服务建筑和道路映射 |
| 小白固定线路数据 | `route_table` | `file` | 无默认值，必填 | 从 `Sheet1` 读取三条线路的站点和道路边序列 |
| 任务结果目录 | `storage` | `file` | 无默认路径，地图工作流中必须连接，本地独立运行可留空 | 传入已存在且可写的任务目录路径，平台从「开始」的「存储」提供 |

## 输出

| 输出标题 | 端口名 | 类型 | 结果及用途 |
| --- | --- | --- | --- |
| 分时线路车辆配置结果 | `result` | `dict` | 本次完成运行的标识、可选地图网页链接，以及连接任务目录时可用的结果相对路径 |
| 校园交通快照清单 | `snapshot_manifest` | `file` | 本次生成的 `snapshot.json` 绝对路径，连接到 N02 的同名属性。天工任务中的文件位置为 `<storage>/snapshot.json` |

`result` 的字段如下。

| 字段 | 值类型 | 出现条件与含义 |
| --- | --- | --- |
| `run_id` | 字符串 | 始终包含，标识本次完成的应用运行 |
| `map_url` | 字符串或 `null` | 始终包含。启用网页快照发布时为带 `run` 参数的链接。平台已传入 `storage` 且未设网页发布目录时为 `null` |
| `snapshot_dir` | 字符串 | 传入 `storage` 时包含，值为 `.`，表示快照位于任务目录根部 |

从 `3.0.0` 起，分时配车结果从快照中的 `v6-scheduling.json` 获取，原 `result.schedule_csv` 字段已移除。运行目录与发布配置见[节点接入说明](../../../nodes/campus_traffic/README.md)。
