# N01 校园交通数据预处理

**本地已注册 · 待平台联调**　[工作流设计](campus_traffic_workflow_design.md) · [下游 N02](demand_prediction_node.md)

[本地验收](../../../validations/campus_traffic/README.md)

**相关知识**　[场景边界](../../topics/campus_traffic/01_校园接驳交通的场景与问题边界.md) · [数据预处理](../../topics/campus_traffic/02_业务驱动的校园交通数据预处理.md)

**算例与方法**　[路网与最短路径](../../topics/campus_traffic/08_校园道路网络的图结构建模与最短路径计算.md) · [课程出行链](../../topics/campus_traffic/09_课程驱动的校园出行链建模.md)

## 功能说明

将已筛选的主修课表、学生住宿信息和校园空间数据转换为行政班课程时间线与出行起讫点（OD）人次。每条流向记录的是潜在出行量，乘车人数由 N02 估计。

复用[预处理入口](../../../src/campus_traffic/preprocessing/prepare_data.py)、[住宿汇总](../../../src/campus_traffic/preprocessing/build_dorm_distribution.py)和[时间线构建](../../../src/campus_traffic/preprocessing/build_class_timeline.py)。现有一体化节点的七个输入名称保持不变。本地节点 [`campus_traffic.preprocessing`](../../../nodes/campus_traffic/preprocessing.json) 版本 `1.0.0`，分类 `dataio.convert`。[节点入口](../../../nodes/campus_traffic/preprocessing.py) · [计算实现](../../../src/campus_traffic/workflows/serial_stages.py)

## 属性

全部为 `file`，平台运行时必填，无默认路径。开始节点只需向本节点提供工作簿和任务目录。

| 属性标题 | 端口名 | 内容与要求 |
| --- | --- | --- |
| 排课数据 | `course_schedule` | `Sheet1`，标准 15 列，含课程编号、班级、楼栋、起止周、星期和起止节次。使用已完成主修筛选的排课表 |
| 学生及住宿数据 | `student_data` | 默认 `sheet1`，必需列为班级、楼栋名称。学号列存在时检查空值和重复，无需性别 |
| 校园地点数据 | `locations` | 教学楼、宿舍区和食堂的编号、名称与坐标 |
| 道路节点数据 | `road_nodes` | 道路节点编号与坐标 |
| 道路边数据 | `road_edges` | 有效节点之间的道路连接 |
| 小白站点数据 | `xiaobai_stops` | 站点位置、服务建筑和道路映射 |
| 小白固定线路数据 | `route_table` | 三条线路的有序区段。保留受控副本并登记哈希，交 N03 解析 |
| 任务结果目录 | `storage` | 平台分配的可写目录，用于创建本次运行的独立工作目录 |

## 处理规则

1. 课表按实际周次展开，行政班按顿号拆分。先匹配标准楼栋名，兼容旧版“楼栋-教室”。按宿舍区汇总行政班人数，选课人数仅作对照，超过班级人数或容量不据此剔除。
2. 在同班、同周、同日内识别相互重叠的课程组。同楼同区间去重，有完整覆盖区间时保留最长课次。同楼无完整覆盖区间的组排除并标记待核查。异楼冲突只排除该行政班当次涉及的课次，保留合班内其他班级和无冲突课程。
3. 接受第 1–11 节内有序的起止节次，按[秋季作息](../../../src/campus_traffic/configs/semester_2026_fall.json)映射。跨阶段课程在第 4、8 节后分段，保留来源编号。同阶段相邻课程同楼续课、异楼直达，其余按宿舍往返处理。
4. 从宿舍出发按上课前 30 分钟计算，跨楼或返宿按实际下课时间出发。保留全部有效出行，供 N02 处理就餐与运营时段。

## 输出

| 输出标题 | 端口名 | 类型 | 用途 |
| --- | --- | --- | --- |
| 预处理清单 | `preprocessing_manifest` | `file` | 指向 `base_data/manifest.json`，连接 N02 同名输入 |

清单引用空间目录、`class_dorm_distribution.csv`、`class_schedule_timeline.csv`、`post_class_flows.csv`、固定线路副本和运行参数。课前流向、建筑进出事件和异常报告用于核验。下游只接收班级与宿舍区汇总，禁止发布学生姓名或学号。

## 验收与异常

缺少必要字段、宿舍区无法匹配或人数不守恒时，停止发布清单并记录原因。对照本次秋季算例，12,009 条排课展开为 50,296 课次，涉及 963 个行政班和 14 栋教学楼。294 组冲突中同楼去重 268 组、保留最长 8 组、异楼排除 18 组。课前、课后各 6,977,830 人次。以上数字仅用于同一数据版本的回归测试。
