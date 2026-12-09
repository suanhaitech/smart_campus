# 校园交通地图前端

本目录沿用 Qizhi 的 Vue、TypeScript、Leaflet 地图源码。先在仓库根目录安装本仓 Python 包并运行应用，再将该次完成结果发布到地图。

```powershell
python -m campus_traffic.visualization.command_line publish --run-dir runs/completed/<run_id> --data-dir src/campus_traffic/campus-map/public/data
cd src/campus_traffic/campus-map
npm ci
npm run dev
```

将 `<run_id>` 替换为本次真实运行编号。发布命令读取并校验运行目录中的 8 个快照文件，在网页的 `public/data/` 下保存数据和读取索引。发布天工产物时，将 `--run-dir` 指向包含 `snapshot.json` 的任务根目录。`npm test` 运行前端测试，`npm run build` 校验活动快照、检查类型并生成静态页面。

在本目录执行 `npm run build:data` 可按 `../configs/application.local.json` 重新计算应用。该配置关闭自动发布，计算完成后在仓库根目录使用上述发布命令。前端数据校验调用当前环境的 Python，需先安装本仓包。

网页和 N02 图片的底图、线路及地标配色统一在 [map-palette.json](src/map-palette.json) 中维护。

生成的 `public/data/`、`node_modules/` 和 `dist/` 由 Git 忽略。地图通过 HTTPS 或 localhost 运行，以支持文件哈希校验。
