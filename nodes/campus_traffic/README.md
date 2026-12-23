# 校园交通节点

节点通过 `from nodes.campus_traffic import catalog` 加载，平台使用同名 JSON 节点定义。

## 四节点本地运行

[工作流与节点接口](../../kb/07_capabilities_workflows/campus_traffic/workflow_design.md) · [本地验收报告](../../validations/campus_traffic/README.md)

在仓库根目录使用已装好项目依赖的 campus-traffic 环境。脚本会自动定位本仓库源码和节点目录。

```powershell
python tests/campus_traffic/run_workflow.py
```

默认读取 `src/campus_traffic/configs/application.local.json`。新工作区可复制[示例配置](../../src/campus_traffic/configs/application.example.json)并核对七表路径。每次运行在配置的 `output_root/serial/<运行编号>` 下创建独立目录，启动时打印绝对路径。相对的 output_root 按配置文件所在目录解析。

可用 `--config` 选择其他配置，或用 `--storage` 指定尚不存在的任务目录。显式指定时直接写入该目录，无需再拼接运行编号，已有目录不会被覆盖。

[串行图](../../tests/workflows/campus_traffic_serial.json)由[运行器](../../tests/campus_traffic/run_workflow.py)加载，通过 CGraph 按图执行 N01 → N02 → N03 → N04。每次用独立进程启动，读取版本 2 配置的七份工作簿，沿用 sheet1、S2 和默认配车参数。

| 顺序 | 节点 ID | 输入 | 输出 |
| --- | --- | --- | --- |
| N01 | [`campus_traffic.preprocessing`](preprocessing.py) · [JSON](preprocessing.json) | 七表和 storage | preprocessing_manifest |
| N02 | [`campus_traffic.demand_prediction`](demand_prediction.py) · [JSON](demand_prediction.json) | preprocessing_manifest | demand_manifest |
| N03 | [`campus_traffic.fleet_allocation`](fleet_allocation.py) · [JSON](fleet_allocation.json) | demand_manifest | snapshot_manifest、storage |
| N04 | [`campus_traffic.map_visualization`](map_visualization.py) · [JSON](map_visualization.json) | snapshot_manifest、storage | description_file |

前三个节点版本均为 1.0.0，N04 复用 2.0.0。每个节点使用同名的 Python 和 JSON 文件，JSON 由工具导出。各节点自行声明输入输出端口。前三个节点共用[进程调用入口](../../src/campus_traffic/workflows/node_runner.py)。计算、校验和文件交接在 src/campus_traffic/workflows/serial*.py。

### 执行上下文与排错

- 本地脚本提供 `CAMPUS_TASK_ROOT` 和 `CAMPUS_RUN_ID`，由脚本在 N04 成功后清理。两个变量应同时设置或同时省略。
- 同步 CGraph 直接执行时，N01 从开始节点的 `storage` 取得已创建的可写任务目录，并生成独立运行编号。N02、N03 从同一执行上下文接收这两个值。仅向各自的工作子进程传入变量，清单路径仍须匹配本次任务。N03 验证快照后清理本次工作目录。
- 三个节点须在同一同步执行上下文且使用同一节点库。如平台跨进程独立调度节点，执行器需为各节点注入同一对可信变量并在任务结束时清理。仅凭清单路径无法校验任务归属。
- 节点异常会附带工作子进程最后一行错误。若提示内部计算阶段失败，可由有权限的人员查看任务内 `_campus_traffic/<运行编号>/logs/pipeline.log`。请勿公开学生数据或完整任务目录。

控制台显示阶段进度。成功后删除本次专用工作目录并复核九个文件。失败时在任务目录内查看 `_campus_traffic/<run_id>/logs/pipeline.log`（若已开始计算），修正后换新目录重跑。失败目录可能含班级数据，仅限本地排查。回退时使用下方双节点样例及原命令。

## 双节点兼容入口

| 节点 | ID | 版本 | 产物 |
| --- | --- | --- | --- |
| N01 校园交通分析与车辆配置 | [`campus_traffic.vehicle_allocation`](vehicle_allocation.py) · [JSON](vehicle_allocation.json) | `3.0.0` | 本次运行的 8 个地图快照文件 |
| N02 校园地图可视化 | [`campus_traffic.map_visualization`](map_visualization.py) · [JSON](map_visualization.json) | `2.0.0` | 交互地图标识 `description.json` |

修改节点类后，在仓库根目录运行 `python tools/export_node_json.py --clean` 重新生成节点定义，并用 `python tools/export_node_json.py --check` 检查同步情况。运行环境使用项目声明的 `cgraph==0.1.0`。

## 原双节点平台工作流

「智慧校园交通」应用使用[校园交通工作流](../../workflows/2127935765332758528/graph.json)。自建画布可对照[联调样例](../../tests/workflows/campus_traffic_map.json)接线。

1. 将【开始】的【存储】连到 N01 和 N02 的【任务结果目录】，再把七份工作簿连到 N01。
2. 将 N01 的【校园交通快照清单】连到 N02 的同名输入，并把 N01 的执行出口连到 N02 的执行入口。
3. 刷新 N02 定义，接出文件端口 `description_file`。应用提交页提供七份输入工作簿，教学周、星期、时段和线路由用户打开结果页后选择。

N01 在任务根目录写入 8 个快照文件，N02 校验成功后写入 `description.json`。平台按 `task_id` 读取这九个文件，选择 `campus-map` 组件展示结果。文件格式、默认窗口和样例见[前端接入说明](../../src/campus_traffic/campus-map/README.md)。


## 独立运行 N01

接入任务结果目录且未配置地图发布目录时，`map_url` 为 `null`。本地运行可省略【任务结果目录】，快照将保存到 `runs/completed/<run_id>/visualization/`。已有部署配置可以继续使用以下环境变量：

| 变量 | 平台配置 | 本地默认值（相对于仓库根目录） |
| --- | --- | --- |
| `CAMPUS_TRAFFIC_OUTPUT_ROOT` | 未连接【任务结果目录】时可指定可写输出目录 | `runs/` |
| `CAMPUS_TRAFFIC_MAP_DATA_DIR` | 计算容器可写的共享目录，由地图服务映射为 `/data/` | `src/campus_traffic/campus-map/public/data/` |
| `CAMPUS_TRAFFIC_MAP_URL` | 用户浏览器可访问的地图页面地址 | `http://127.0.0.1:5173/` |

地图发布目录须与平台任务结果目录分开。配置地图发布目录后，地图服务从 `/data/snapshots/<run_id>/map-data-manifest.json` 加载本次快照。
