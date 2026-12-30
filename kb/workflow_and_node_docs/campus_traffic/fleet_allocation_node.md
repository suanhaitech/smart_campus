# N03 校园车辆优化分配

**本地已注册 · 待平台联调**　[工作流设计](campus_traffic_workflow_design.md) · [上游 N02](demand_prediction_node.md) · [下游 N04](map_visualization_node.md)

[本地验收](../../../validations/campus_traffic/README.md)

**相关知识**　[乘车需求](../../topics/campus_traffic/03_从活动OD到潜在乘车需求.md) · [分层建模](../../topics/campus_traffic/04_需求驱动的校园交通调度分层建模/README.md) · [精确求解](../../topics/campus_traffic/05_有限车队车辆配置的精确求解.md) · [满编遗传算法](../../topics/campus_traffic/06_有限车队车辆配置的遗传算法求解.md) · [V6 弹性配置](../../topics/campus_traffic/07_基于服务保障的弹性车辆配置.md)

**算例与方法**　[OD 直达分配](../../topics/campus_traffic/11_基于有向线路可达性的OD需求分配.md) · [线路运力](../../topics/campus_traffic/12_固定线路的理论运力与有效运力建模.md) · [服务水平](../../topics/campus_traffic/13_校园接驳交通服务水平评价.md) · [时空可视化](../../topics/campus_traffic/14_校园交通时空数据的地图可视化.md)

## 功能说明

将出发站和到达站之间的乘车需求分配给三条固定线路，计算各时段每条线路的投入车辆、运力和缺口，汇总运营车时并生成地图快照。

复用[线路与调度入口](../../../src/campus_traffic/scheduling/prepare_schedule.py)、[直达需求分配](../../../src/campus_traffic/scheduling/allocation/allocate_od_demand.py)、[V6 求解](../../../src/campus_traffic/scheduling/calculate_flexible_schedule.py)和[地图数据生成](../../../src/campus_traffic/visualization/prepare_visualization.py)。本地节点 [`campus_traffic.fleet_allocation`](../../../nodes/campus_traffic/fleet_allocation.json) 版本 `1.0.0`，分类 `optimization.result`。[节点入口](../../../nodes/campus_traffic/fleet_allocation.py) · [计算实现](../../../src/campus_traffic/workflows/serial_stages.py)。现有 `campus_traffic.vehicle_allocation` 仍表示[双节点方案的一体化计算](vehicle_allocation_node.md)。

## 属性

| 属性标题 | 端口名 | 类型 | 默认值与要求 |
| --- | --- | --- | --- |
| 需求清单 | `demand_manifest` | `file` | 必填，无默认路径。读取 N02 的 OD 及站点需求，沿上游清单取得空间数据、线路工作簿和参数 |

默认车队 30 辆，单车容量 16 人，速度 30 km/h，窗口时长 0.5 小时，每线至少 4 辆。18:20 和 19:00 两个窗口联合求解，18:50–19:00 最多换线 2 辆。上线与退出不占换线额度。21:10 与 22:05 独立求解。

## 计算与评价

1. 沿线路的有向区段寻找直达路径。同站需求排除，无直达线路的需求单列，存在多条候选线路时均分。有效需求等于直达需求加未覆盖需求，整体缺口等于直达运力缺口加未覆盖需求。
2. 线路理论运力按车辆数 × 单车容量 × 速度 × 窗口时长 ÷ 线路长度计算，长度由米换算为千米。先在满编条件下最小化直达缺口总量，再以该方案逐窗口逐线的缺口作为上限。
3. 用 FEALPy 遗传算法在服务底线内减少运营车时，并保留精确解作对照。现行目标未设置各线统一的最低满足率。即使需求为零仍保留每线最低车辆数。运营车时不含待命、准备及调车时间。
4. 校验需求分解、车队规模、逐线服务底线和换线限制。合并覆盖信息与站点需求，构建地图快照，最后写入快照清单。校验失败时停止交付。

## 输出

| 输出标题 | 端口名 | 类型 | 用途 |
| --- | --- | --- | --- |
| 校园交通快照清单 | `snapshot_manifest` | `file` | 当前任务根目录的 `snapshot.json`，连接 N04 同名输入 |
| 任务结果目录 | `storage` | `file` | 从已核验的本次运行路径取得平台任务根目录，转交 N04 同名输入 |

线路分配审计、分时需求、`time_window_schedule_v6.csv`、每日汇总、满编基准、换线记录、收敛曲线数据和约束校验表均为计算过程文件。平台最终发布的八个快照文件见[工作流设计](campus_traffic_workflow_design.md#32-最终交付)。本地科研复算可单独保留审计数据。

## 验收与异常

秋季算例应有 765 个时段、2,295 条线路记录、85 次短间隔衔接。直达 892,811 人次，未覆盖 121,073 人次，有效需求 1,013,884 人次。遗传算法投入 8,061.5 车时，精确解 7,995.5 车时。以上为相同数据、参数和种子下的模型对照值。缺失时段、路线引用错误、约束违反或快照校验失败时，报告具体周次、星期、窗口或线路。
