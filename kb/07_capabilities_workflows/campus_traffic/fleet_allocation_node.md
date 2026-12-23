# N03 校园车辆优化分配

[工作流设计](workflow_design.md) · [业务规则与异常处理](../../workflow_and_node_docs/campus_traffic/fleet_allocation_node.md) · [验收报告](../../../validations/campus_traffic/README.md)

### 功能说明

按直达线路均分需求，执行 V6 配车和跨阶段校验，发布完整地图快照。

按直达候选线路均分需求，用 FEALPy 遗传算法降低车时，按精确解对照。校验车队、服务底线与短间隔调动后发布快照。

- 节点分类为 `optimization.result`，角色为 `solver`，适用领域为 `general`。
- 源代码位置为 [fleet_allocation.py](../../../nodes/campus_traffic/fleet_allocation.py)。节点定义为 [`campus_traffic.fleet_allocation`](../../../nodes/campus_traffic/fleet_allocation.json)，版本 `1.0.0`。

### 属性

以下属性全部必填，无默认值。

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 需求清单 | `demand_manifest` | `file` | 本次运行的 `demand/manifest.json`，列出需求产物并引用上游清单，供 N03 核验。 |

### 输出

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 校园交通快照清单 | `snapshot_manifest` | `file` | 本次完成运行的 snapshot.json，可连到校园地图可视化节点。 |
| 任务结果目录 | `storage` | `file` | 本次运行独占的任务根目录。 |
