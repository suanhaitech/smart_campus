# 校园交通交互地图

用户打开任务结果页即可看到默认时段的配车地图。教学周、星期、时段和线路都可以在页面上切换，整个过程使用同一次计算的快照。

## 平台前端如何读取任务

1. 通过平台已有的任务文件接口定位当前 `task_id` 的根目录。读取 `description.json`，类型为 `campus-map` 时打开校园地图组件。
2. 读取同目录的 `snapshot.json`，按 `artifacts[].path` 在同一任务中加载七个数据文件。清单同时给出每个文件的 `size`（字节）和 `sha256`。容器路径用于节点间传递，浏览器使用平台提供的文件地址。
3. 用 `v6-scheduling.json` 中的 `metadata.default_event` 初始化教学周、星期和时段，默认显示全部线路。从 `metadata.weeks`、`weekdays`、`windows` 和 `line_ids` 生成筛选项。
4. 按 `教学周|星期|时段开始时间` 读取同一事件。例如 `events["2|1|09:40"]` 表示第 2 周周一 09:40。配车文件中的 `lines[].line_id` 和 `vehicles` 给出每条线的配车数，需求文件中同键的记录按 `station_id` 关联站点。线路 GeoJSON 的 `line_id`、`from_station_id` 和 `to_station_id` 用来高亮该线及其服务站点。

| 任务根目录文件 | 用途 |
| --- | --- |
| `description.json` | 前端标识，内容为 `{"type":"campus-map"}` |
| `snapshot.json` | 快照清单、来源运行、配套文件的相对路径和校验信息 |
| `locations.geojson` | 校园地点 |
| `road-nodes.geojson`、`road-edges.geojson` | 校园道路节点和路段 |
| `xiaobai-stops.geojson`、`xiaobai-routes.geojson` | 摆渡车站点和线路区段 |
| `station-demand.json` | 各时段的站点需求 |
| `v6-scheduling.json` | 各时段、各线路的投入车辆数、运力和需求 |

## 运行交接样例

在交接包的 `campus-map/` 目录执行以下命令。包内 `public/example-task/` 包含一次真实运行的九个文件。在仓库中运行时，也可以将本次任务的九个文件复制到这个示例目录。

```powershell
npm ci
npm run dev
```

打开开发服务器显示的地址，附加 `/?taskRoot=/example-task/`。教学周和星期保持为第 2 周周一，将 07:30 切换至 09:40，三条线路的配车数应从 9、11、10 更新为 5、15、10。选择 2 号线后应显示 15 辆。页面也支持查看站点需求。

`taskRoot` 是参考前端支持的同源任务文件目录地址。平台可把带此参数的网页嵌入结果页，打开另一项任务时更新嵌入地址；也可将组件的文件读取接到平台已有下载接口。旧任务缺少根快照且含有 `campus-map.png` 时展示历史图片。新快照校验失败时显示加载错误。

任务版前端用 `npm run build:task` 构建，用 `npm test` 运行前端测试。任务样例由任务文件接口或本地开发服务器单独提供。

## 独立发布模式

在仓库根目录激活 `campus-traffic` 环境，先运行应用，再执行以下命令发布该次快照。将 `<run_id>` 换成真实运行编号。

```powershell
python -m campus_traffic.visualization.command_line publish --run-dir runs/completed/<run_id> --data-dir src/campus_traffic/campus-map/public/data
cd src/campus_traffic/campus-map
npm ci
npm run dev
```

独立网页支持 `?run=<run_id>`，从已发布的 `/data/` 读取快照索引。`npm run build` 校验活动快照并构建独立页面。`npm run build:data` 可根据 `../configs/application.local.json` 重新计算数据。地图配色见 [map-palette.json](src/map-palette.json)。
