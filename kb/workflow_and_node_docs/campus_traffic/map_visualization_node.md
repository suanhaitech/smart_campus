# N04 校园地图可视化

**四节点设计中复用现有双节点的 N02**　[工作流设计](campus_traffic_workflow_design.md) · [上游 N03](fleet_allocation_node.md)

[本地验收](../../../validations/campus_traffic/README.md)

**相关知识**　[场景边界](../../topics/campus_traffic/01_校园接驳交通的场景与问题边界.md) · [乘车需求](../../topics/campus_traffic/03_从活动OD到潜在乘车需求.md) · [分层建模](../../topics/campus_traffic/04_需求驱动的校园交通调度分层建模/README.md) · [V6 弹性配置](../../topics/campus_traffic/07_基于服务保障的弹性车辆配置.md)

**算例与方法**　[服务水平](../../topics/campus_traffic/13_校园接驳交通服务水平评价.md) · [时空可视化](../../topics/campus_traffic/14_校园交通时空数据的地图可视化.md)

## 功能说明

校验当前任务已完成的地图快照，发布平台识别交互地图所需的标识。用户打开结果页后可以切换教学周、星期、时段和线路，无需重新调度。

节点 ID 为 `campus_traffic.map_visualization`，版本 `2.0.0`，分类 `result.visualization`。[Python 实现](../../../nodes/campus_traffic/map_visualization.py) · [节点定义](../../../nodes/campus_traffic/map_visualization.json) · [快照校验](../../../src/campus_traffic/visualization/validate_snapshot.py)

## 属性

| 属性标题 | 端口名 | 类型 | 默认值与要求 |
| --- | --- | --- | --- |
| 校园交通快照清单 | `snapshot_manifest` | `file` | 必填，无默认值。传入本任务根目录 `snapshot.json` 的绝对路径或相对路径 |
| 任务结果目录 | `storage` | `file` | 必填，无默认值。传入当前任务可写根目录 |

四节点方案中两个输入均由 N03 提供。现有双节点工作流中，清单由[一体化计算节点](vehicle_allocation_node.md)提供，目录由开始节点提供。两种接线都要求清单解析后位于本任务根目录。

## 输出

| 输出标题 | 端口名 | 类型 | 用途 |
| --- | --- | --- | --- |
| 校园地图标识 | `description_file` | `file` | 返回 `<storage>/description.json` 的绝对路径，连接工作流结束端口 |

校验清单、七个配套文件的路径、大小、SHA-256、版本及站点与线路引用。校验通过后原子写入 `{"type":"campus-map"}`。重复执行应得到相同标识。若文件被篡改或引用其他任务，应报错并保持已发布的有效标识不变。此节点只处理完整快照，运行中预览需另行接入。

## 交互验收

按 `task_id` 加载地图，读取 `metadata.default_event` 初始化选择，按 `教学周|星期|窗口开始时间` 关联需求与配车。以下为秋季算例，不应写死在页面中。

| 教学周与星期 | 服务窗口 | 1 号线 | 2 号线 | 3 号线 |
| --- | --- | ---: | ---: | ---: |
| 第 2 周周一 | 07:30–08:00 | 9 | 11 | 10 |
| 第 2 周周一 | 09:40–10:10 | 5 | 15 | 10 |
| 第 18 周周五 | 22:05–22:35 | 4 | 5 | 4 |

切换线路应同步更新配车数与高亮站点。兼容旧任务日历，详见[前端接入说明](../../../src/campus_traffic/campus-map/README.md)。如需离线预览，可在仓库根目录单独导出 PNG，图片不计入平台交付文件。

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python -m campus_traffic.visualization.render_map_preview "<任务根目录>" "<图片输出路径>.png" --week 2 --day-of-week 1 --window-start 09:40 --line 2
```
