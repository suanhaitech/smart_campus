# N04 校园地图可视化

[工作流设计](workflow_design.md) · [业务规则与异常处理](../../workflow_and_node_docs/campus_traffic/map_visualization_node.md) · [验收报告](../../../validations/campus_traffic/README.md)

### 功能说明

校验当前任务的完整配车快照，生成供平台结果页加载交互式校园地图的标识文件。

检查清单归属、文件完整性和跨文件引用。完整快照对应的标识内容为 `{"type":"campus-map"}`，供任务页识别交互地图。

- 节点分类为 `result.visualization`，角色为 `sink`，适用领域为 `general`。
- 源代码位置为 [map_visualization.py](../../../nodes/campus_traffic/map_visualization.py)。节点定义为 [`campus_traffic.map_visualization`](../../../nodes/campus_traffic/map_visualization.json)，版本 `2.0.0`。

### 属性

以下属性全部必填，无默认值。

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 校园交通快照清单 | `snapshot_manifest` | `file` | 连接校园车辆优化分配或原一体化节点输出的 snapshot.json。 |
| 任务结果目录 | `storage` | `file` | 必填的可写任务目录，四节点流程由车辆分配节点传入，双节点流程由开始节点传入。 |

### 输出

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 校园地图标识 | `description_file` | `file` | 任务根目录中的 description.json。 |
