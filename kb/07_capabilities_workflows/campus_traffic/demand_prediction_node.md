# N02 校园乘车需求预测

[工作流设计](workflow_design.md) · [业务规则与异常处理](../../workflow_and_node_docs/campus_traffic/demand_prediction_node.md) · [验收报告](../../../validations/campus_traffic/README.md)

### 功能说明

读取预处理清单，按 S2 情景估计起讫点和站点需求。

以 S2 情景估计就餐分流和乘车概率，计算每个窗口的站点及起讫点乘车指标。仅统计运营窗口内的乘车需求，另计非运营出行。

- 节点分类为 `result.metric`，角色为 `compute`，适用领域为 `general`。
- 源代码位置为 [demand_prediction.py](../../../nodes/campus_traffic/demand_prediction.py)。节点定义为 [`campus_traffic.demand_prediction`](../../../nodes/campus_traffic/demand_prediction.json)，版本 `1.0.0`。

### 属性

以下属性全部必填，无默认值。

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 预处理清单 | `preprocessing_manifest` | `file` | 本次运行的 `base_data/manifest.json`，列出空间、行政班、出行、线路副本与参数文件，供 N02 核验。 |

### 输出

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 需求清单 | `demand_manifest` | `file` | 本次运行的 `demand/manifest.json`，列出需求产物并引用上游清单，供 N03 核验。 |
