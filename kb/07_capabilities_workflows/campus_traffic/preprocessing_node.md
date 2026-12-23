# N01 校园交通数据预处理

[工作流设计](workflow_design.md) · [业务规则与异常处理](../../workflow_and_node_docs/campus_traffic/preprocessing_node.md) · [验收报告](../../../validations/campus_traffic/README.md)

### 功能说明

校验七份工作簿，按行政班人数生成空间、课程和出行数据。

将七份工作簿映射为统一空间数据、行政班时间线及出行流。按行政班住宿分布计算人数，处理同楼重复和异楼冲突。原始学生明细只由本阶段读取。

- 节点分类为 `dataio.convert`，角色为 `source`，适用领域为 `general`。
- 源代码位置为 [preprocessing.py](../../../nodes/campus_traffic/preprocessing.py)。节点定义为 [`campus_traffic.preprocessing`](../../../nodes/campus_traffic/preprocessing.json)，版本 `1.0.0`。

### 属性

以下属性全部必填，无默认值。

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 排课数据 | `course_schedule` | `file` | 必填工作簿。提供主修课表，默认第2至18周工作日、第1至11节。地点可直接填标准楼栋名称。 |
| 学生及住宿数据 | `student_data` | `file` | 必填工作簿。从 sheet1 按班级和楼栋名称统计行政班人数及住宿分布，学号仅用于查重。 |
| 校园地点数据 | `locations` | `file` | 必填工作簿。提供教学楼、宿舍和食堂等地点标识和坐标。 |
| 道路节点数据 | `road_nodes` | `file` | 必填工作簿。提供道路节点标识和坐标。 |
| 道路边数据 | `road_edges` | `file` | 必填工作簿。提供路段及其端点连接关系。 |
| 小白站点数据 | `xiaobai_stops` | `file` | 必填工作簿。提供站点标识、坐标及服务建筑关联。 |
| 小白固定线路数据 | `route_table` | `file` | 必填工作簿。从 Sheet1 读取三条线路的站点和道路边序列。 |
| 任务结果目录 | `storage` | `file` | 本次运行独占的任务根目录。 |

### 输出

| 名称 | 端口 | 类型 | 含义与用途 |
| --- | --- | --- | --- |
| 预处理清单 | `preprocessing_manifest` | `file` | 本次运行的 `base_data/manifest.json`，列出空间、行政班、出行、线路副本与参数文件，供 N02 核验。 |
