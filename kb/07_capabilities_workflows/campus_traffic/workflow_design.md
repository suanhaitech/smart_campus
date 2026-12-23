# smart_campus | Workflow | 校园配车地图工作流设计

- 版本 v0.4，待评审。本地实现已完成，平台接入待验证。
- 入库位置为 `kb/07_capabilities_workflows/campus_traffic/workflow_design.md`。
- 所属场景为湘潭大学校园交通。负责人待指定，四节点正式工作流标识待确定。
- [本地执行图](../../../tests/workflows/campus_traffic_serial.json) · [运行入口](../../../tests/campus_traffic/run_workflow.py) · [验收报告](../../../validations/campus_traffic/README.md)

## 一、目标与范围

根据已筛选的主修课表、行政班住宿分布及空间网络估计乘车需求，为三条固定线路分时配车。用户可在地图切换教学周、星期、服务窗口和线路。秋季算例覆盖第 2–18 周工作日。沿用现有模型，直达需求与无直达线路的需求分开统计，暂不建模换乘和实时客流。

设计依据见[业务规则、运行中展示与文件生命周期](../../workflow_and_node_docs/campus_traffic/campus_traffic_workflow_design.md)。保留双节点回退入口，正式应用不切换。

## 二、整体输入与输出

### 2.1 整体输入

| 输入名称 | 含义及要求 | 来源或提供方式 |
| --- | --- | --- |
| course_schedule、student_data | 主修排课表与学生住宿表，按行政班计算人数 | 配置 inputs 指定的两份工作簿 |
| locations、road_nodes、road_edges | 地点、路网节点与有向边 | 配置 inputs 指定的三份工作簿 |
| xiaobai_stops、route_table | 站点与固定线路序列 | 配置 inputs 指定的两份工作簿 |
| storage | 当前任务独占目录 | 默认在配置的 output_root/serial 下按运行编号新建，可用 --storage 指定 |

### 2.2 最终输出

| 输出名称 | 内容及用途 | 返回或展示方式 |
| --- | --- | --- |
| description_file | 地图标识 description.json | 结束节点唯一暴露的文件路径 |
| 地图快照 | 5 个 GeoJSON、2 个需求与调度文件、snapshot.json | 任务根目录供地图按清单读取 |

## 三、工作流与节点划分

### 3.1 流程说明

开始 → N01 → N02 → N03 → N04 → 结束。各阶段校验通过后再向下游交付。失败时停止执行并保留诊断信息，换新目录重跑。成功后只清理本次工作目录。

### 3.2 节点清单

| 编号 | 节点名称及文档 | 职责 | 开发安排 |
| --- | --- | --- | --- |
| N01 | [校园交通数据预处理](preprocessing_node.md) | 规范数据并生成出行流 | 新增 1.0.0 |
| N02 | [校园乘车需求预测](demand_prediction_node.md) | 估计 OD 和站点需求 | 新增 1.0.0 |
| N03 | [校园车辆优化分配](fleet_allocation_node.md) | 配车、约束核验与地图数据发布 | 新增 1.0.0 |
| N04 | [校园地图可视化](map_visualization_node.md) | 校验快照并写入标识 | 复用 2.0.0 |

## 四、节点连接关系

| 上游 | 输出名称 | 下游 | 属性名称 | 连接说明 |
| --- | --- | --- | --- | --- |
| 开始 | 2.1 所列七表与 storage | N01 | 八个同名端口 | 逐项传路径 |
| N01 | preprocessing_manifest | N02 | preprocessing_manifest | 校验预处理清单 |
| N02 | demand_manifest | N03 | demand_manifest | 通过清单引用追溯 N01 |
| N03 | snapshot_manifest | N04 | snapshot_manifest | 仅传本任务根目录清单 |
| N03 | storage | N04 | storage | 根目录与清单须匹配 |
| N04 | description_file | 结束 | description_file | 返回地图标识路径 |

## 五、验证计划与关联文档

### 5.1 验证计划

用相同七表、参数和种子对照双节点基线。逐窗口、逐线路车辆数及需求记录必须一致。检查跨任务拒绝、清单损坏、重试隔离、清理后九文件完整性和地图选择。平台验收须另测真实共享目录和节点状态。

### 5.2 算法来源与运行条件

复用本仓 S2 需求模型和 [V6 配车](../../../src/campus_traffic/scheduling/calculate_flexible_schedule.py)，使用 FEALPy 4.0.1 与 CGraph 0.1.0。每个计算节点启动独立 Python 进程，共享本任务目录。同步 CGraph 由 N01 从 storage 建立任务上下文。跨执行上下文时须由执行器为各节点提供相同的 CAMPUS_TASK_ROOT 和 CAMPUS_RUN_ID，见[运行说明](../../../nodes/campus_traffic/README.md)。无需 MPI 或 GPU。平台是否支持相同上下文仍需验证。

### 5.3 关联文档

[场景需求](../../scenario_overview.md) · [节点与复算命令](../../../nodes/campus_traffic/README.md) · [验收测试](../../../tests/campus_traffic/README.md) · [双节点历史报告](../../../validations/campus_traffic_map_validation_acceptance_report.md) · [天工工作流设计模板](https://github.com/suanhaitech/tiangong/blob/develop/templates/application_scenarios/workflow_design_document_template.md)

## 附录 A 本文件版本演进记录

2026-12-21，Codex 协作整理 v0.4。沿用原设计 v0.3，补充本地执行图、节点定义、环境约束与验收入口。
