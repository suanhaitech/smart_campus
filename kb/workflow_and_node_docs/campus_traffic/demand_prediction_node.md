# N02 校园乘车需求预测

**本地已注册 · 待平台联调**　[工作流设计](campus_traffic_workflow_design.md) · [上游 N01](preprocessing_node.md) · [下游 N03](fleet_allocation_node.md)

[本地验收](../../../validations/campus_traffic/README.md)

**相关知识**　[数据预处理](../../topics/campus_traffic/02_业务驱动的校园交通数据预处理.md) · [乘车需求](../../topics/campus_traffic/03_从活动OD到潜在乘车需求.md)

**算例与方法**　[路网与最短路径](../../topics/campus_traffic/08_校园道路网络的图结构建模与最短路径计算.md) · [课程出行链](../../topics/campus_traffic/09_课程驱动的校园出行链建模.md) · [就餐分流](../../topics/campus_traffic/10_考虑就餐行为的校园出行情景构建.md)

## 功能说明

在行政班出行流向上模拟就餐选择，估计每个教学周、星期、出发时刻及起讫点的乘车人数，并汇总到上车站点。N03 完成线路匹配后才能统计直达与未覆盖人次。

复用[需求计算入口](../../../src/campus_traffic/demand/prepare_demand.py)、[就餐分流](../../../src/campus_traffic/demand/scenarios/build_meal_flows.py)和[乘车需求估计](../../../src/campus_traffic/demand/prediction/calculate_boarding_demand.py)。本地节点 [`campus_traffic.demand_prediction`](../../../nodes/campus_traffic/demand_prediction.json) 版本 `1.0.0`，分类 `result.metric`。[节点入口](../../../nodes/campus_traffic/demand_prediction.py) · [计算实现](../../../src/campus_traffic/workflows/serial_stages.py)

## 属性

| 属性标题 | 端口名 | 类型 | 默认值与要求 |
| --- | --- | --- | --- |
| 预处理清单 | `preprocessing_manifest` | `file` | 必填，无默认路径。由 N01 提供，读取空间、住宿汇总、时间线、出行流向和本次运行参数 |

首期沿用 S2 情景，目标就餐参与率为 40%。[预测模型](../../../src/campus_traffic/demand/prediction/demand_model_config.py)默认基础乘车率为 15%，再按距离、时段和出行类型调整。22:05 沿用 21:10 的 1.10 倍率。这些数值属于模型假设，暂不新增独立平台参数端口。

## 处理规则

1. 对第 4、8 节结束且原计划返宿的班级进行就餐分流。晚餐后接第 9 节课程时，扣减对应的返宿和宿舍出发流量，避免重复计算。步行段不计入乘车需求。
2. 以出发时刻精确匹配运营窗口，不将非运营时段平移至最近窗口。秋季窗口从 07:30、09:40、11:50、14:00、16:10、18:20、19:00、21:10、22:05 开始，每个持续 30 分钟。
3. 保留 OD 乘车期望与预测人数，按上车站点聚合，补齐无需求窗口。站点期望总量与 OD 期望总量一致。向下游传递 OD 和站点两种粒度，避免仅凭站点总量推断去向。

## 输出

| 输出标题 | 端口名 | 类型 | 用途 |
| --- | --- | --- | --- |
| 需求清单 | `demand_manifest` | `file` | 指向 `demand/manifest.json`，引用 N01 清单及本阶段产物，连接 N03 同名输入 |

`demand/scenarios/S2/` 中的 `od_demand_base.csv` 和 `station_demand_base.csv` 是 N03 的计算输入。活动流向、就餐分组、就餐行程、`non_service_flows.csv` 和 `demand_conservation_report.csv` 用于核对过程。此阶段可提供临时汇总，最终 `station-demand.json` 由 N03 加入线路覆盖信息后发布。

## 验收与异常

校验清单归属、站点引用、就餐分流和运营内外人数守恒。缺失数据或校验失败时停止，不用零值替代缺失输入。秋季算例中，6,977,830 活动人次分为运营内 6,969,429 和运营外 8,401 人次。运营外出行不计入服务缺口。预计乘车期望约 1,048,844.10 人次，与取整后剔除同站出行的有效需求分开报告。
