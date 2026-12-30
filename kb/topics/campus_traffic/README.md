# 校园交通专业知识

课表能告诉我们什么时候下课。要判断哪条线路需要增加车辆，还得知道学生的去向、乘车意愿、线路方向和窗口内的运力。本主题以湘潭大学校园接驳为例，讲解从课程记录到线路级车辆配置的过程。

## 1. 知识点与阅读顺序

| 顺序 | 知识点 | 阅读后应能回答 |
| ---: | --- | --- |
| 01 | [校园接驳交通的场景与问题边界](01_校园接驳交通的场景与问题边界.md) | 120 人下课，为什么只知道上车人数仍无法决定各线需求？ |
| 02 | [业务驱动的校园交通数据预处理](02_业务驱动的校园交通数据预处理.md) | 怎样用班级时间线和宿舍分布核对一栋楼的 1,222 名离楼学生的去向？ |
| 03 | [从活动 OD 到潜在乘车需求](03_从活动OD到潜在乘车需求.md) | 100 人出行，为什么期望乘车量是 28.35 人次？如何分配整数人数？ |
| 04 | [需求驱动的校园交通调度分层建模](04_需求驱动的校园交通调度分层建模/README.md) | 同一窗口，为什么直达满足率为 90%，总体满足率却为 70%？ |
| 05 | [有限车队车辆配置的精确求解](05_有限车队车辆配置的精确求解.md) | 怎样证明 12 辆车的 28 种满编配置中只有一个最优解？ |
| 06 | [有限车队车辆配置的遗传算法求解](06_有限车队车辆配置的遗传算法求解.md) | 如何把连续权重还原为车辆数，修复超过换线上限的候选？ |
| 07 | [基于服务保障的弹性车辆配置](07_基于服务保障的弹性车辆配置.md) | 如何在各线服务不退化的条件下，把教学算例的投入从 8 降至 4.5 车时？ |
| 08 | [校园道路网络的图结构建模与最短路径计算](08_校园道路网络的图结构建模与最短路径计算.md) | 逸夫楼到北苑的大圆距离约 284 米，为什么路网距离约 609 米？ |
| 09 | [课程驱动的校园出行链建模](09_课程驱动的校园出行链建模.md) | 12 人、五条课次记录，怎样得到七个出发时刻和 84 人次？ |
| 10 | [考虑就餐行为的校园出行情景构建](10_考虑就餐行为的校园出行情景构建.md) | 同一班学生在午餐和晚餐时为什么会选择不同的食堂？ |
| 11 | [基于有向线路可达性的 OD 需求分配](11_基于有向线路可达性的OD需求分配.md) | 同一站的 10 人次需求，为什么只给线路分到 7 人次？ |
| 12 | [固定线路的理论运力与有效运力建模](12_固定线路的理论运力与有效运力建模.md) | 9 辆车半小时的理论运力如何算？折减情景改变了什么？ |
| 13 | [校园接驳交通服务水平评价](13_校园接驳交通服务水平评价.md) | 直达满足率是 87.84%，为何总体满足率只有 77.05%？ |
| 14 | [校园交通时空数据的地图可视化](14_校园交通时空数据的地图可视化.md) | 19 个空间站点为何只有 15 个需求站点？怎样复核需求圆大小？ |

共 14 个知识点。04 由统一入口和三篇正文组成，按一个知识点统计。可按问题选择阅读顺序。

- **理解出行来源**　01 → 02 → 09 → 08 → 10 → 03。从课表推导基础流向，再判断就餐去向与乘车需求。
- **比较优化方案**　11 → 12 → 04 → 05 → 06 → 07。先固定线路需求与运力，再比较满编求解和弹性投入。
- **复核地图数字**　11 → 12 → 13 → 14。对齐站点和线路需求，逐线核对缺口，再查地图事件与显示口径。

## 2. 从计算结果反查依据

| 发现的问题 | 优先检查 | 工作流位置 |
| --- | --- | --- |
| 下课人数与离楼人数不同 | [同楼续课与返宿拆分](09_课程驱动的校园出行链建模.md)、课次冲突及事件守恒 | [N01 数据预处理](../../workflow_and_node_docs/campus_traffic/preprocessing_node.md) |
| 站点人数与逐条四舍五入的结果不同 | [路网距离](08_校园道路网络的图结构建模与最短路径计算.md)、[就餐分流](10_考虑就餐行为的校园出行情景构建.md)、运营时刻与站点取整 | [N02 乘车需求预测](../../workflow_and_node_docs/campus_traffic/demand_prediction_node.md) |
| 线路合计少于潜在需求，或投入少于车队规模 | [同站排除与直达分配](11_基于有向线路可达性的OD需求分配.md)、[理论运力](12_固定线路的理论运力与有效运力建模.md)与待命车辆 | [N03 车辆优化分配](../../workflow_and_node_docs/campus_traffic/fleet_allocation_node.md) |
| 地图上的缺口和满足率看起来不一致 | [直达与总体分母](13_校园接驳交通服务水平评价.md)、[事件键与图层取值](14_校园交通时空数据的地图可视化.md) | [N04 地图可视化](../../workflow_and_node_docs/campus_traffic/map_visualization_node.md) |

以上编号对应[四节点串行设计](../../workflow_and_node_docs/campus_traffic/campus_traffic_workflow_design.md)。现有双节点接口将前三步合并到[一体化计算节点](../../workflow_and_node_docs/campus_traffic/vehicle_allocation_node.md)，地图节点在该接口中编号为 N02。节点输入、输出及运行方式见[研发文档索引](../../workflow_and_node_docs/campus_traffic/README.md)。

## 3. 版本与验证范围

- **基础模型。** 04—06 讲解 V1—V5 满编约束与求解方法。04 的历史对照每天有八个窗口。当前秋季方案每天有九个窗口，比较结果前需统一输入、时间范围和指标。
- **当前应用。** 07 在同一批需求下先求满编基准，再用逐线缺口上限约束弹性投入。车时衡量模型内车辆投入，候车时间和成本需要额外观测。[本地验收报告](../../../validations/campus_traffic/README.md)说明算例环境和工程检查范围。
- **迁移来源。** 01–07 由 [qizhi 的校园交通专业知识](https://github.com/suanhaitech/qizhi/blob/8c859039db702eb4708edd4c2735c1596356291d/kb/knowledge/campus_traffic/topics/README.md)迁入，逐篇保留原文链接和版本记录。源仓库需要相应访问权限。迁移时据 `smart_campus` 提交 `5581532` 核对实现。教学复算、原项目历史运行和待执行实验分别标注，未据此推断客流预测精度。

## 4. 复算 08–14 的项目算例

08–14 依据本仓库 `5581532` 的代码编写。使用秋季 S2 快照 `runs/serial/fall-03`，清单中的 `source_run_id` 为 `491aaf55cf5b49799fb99cfe3d54e876`。该本地快照未随知识库提交。若使用其他运行，请将 `folder` 改为含 `snapshot.json` 的目录，先按[运行说明](../../../tests/campus_traffic/README.md)确认学期、空间目录、分配方法和参数。不同输入不应沿用本文的数值结论。

| 章节 | 数据范围 | 本次验证 |
| --- | --- | --- |
| 08 | 快照路网与地点，另有直路教学例 | 步行距离、大圆距离、连接与对称性 |
| 09、10 | 合成班级和秋季作息，10 加载快照路网 | 课次衔接、宿舍拆分、S0 与 S2 人次守恒 |
| 11 | 合成 OD 和快照有向区段 | 候选方向、同站排除、未覆盖及均分 |
| 12–14 | 快照第 2 周星期一 07:30 为贯穿算例 | 三线运力、服务指标、站点半径，另按 765 个窗口核对运力和服务分解 |

在仓库根目录启动装有[项目依赖](../../../pyproject.toml)的 Python。先执行下面的准备代码，再在同一会话运行各篇“算例与验证”中展开的代码。09 只需导入 pandas 并把 `src` 加入模块路径，无需加载快照。10 复用 09 的合成班级，须先运行 09。其余各篇可在准备后单独执行。

```python
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path("src").resolve()))
from campus_traffic.visualization.validate_snapshot import validate_snapshot

folder = Path("runs/serial/fall-03")
def load(name):
    return json.loads((folder / name).read_text(encoding="utf-8-sig"))

print(validate_snapshot(folder))
locations = load("locations.geojson")
places = {f["properties"]["location_id"]: f for f in locations["features"]}
nodes = load("road-nodes.geojson")
edges = load("road-edges.geojson")
key = "2|1|07:30"
event = load("v6-scheduling.json")["events"][key]
demand = load("station-demand.json")
records = demand["events"][key]
```

可从仓库根目录在 PowerShell 中运行下列回归测试。第一组检查秋季作息、住宿、课次冲突和分段。第二组检查地图快照、时间选择及需求和调度数据服务，需要先安装地图项目依赖。

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python -B -m unittest discover -s tests/campus_traffic -p test_fall_schedule.py -v
npm --prefix src/campus_traffic/campus-map test
```

上述验证检查已有快照和指定算例，未重新执行全学期原始数据流水线，未检验真实乘车行为或平台部署。

[全部专业主题](../README.md) · [知识库首页](../../README.md)
