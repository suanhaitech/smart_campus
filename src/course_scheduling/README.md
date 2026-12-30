# 智慧校园排课

仓库中的工作流为 `workflows/2129763580420165632/graph.json`。

## 数据与参数

通过“读取排课文件”提供教师任务、学期任务、教学班学生构成、先行排课、宿舍到教学区距离、教室信息、班级信息及校历 JSON。

`CourseFileReadNode.run()` 先加载业务表，再依次解析课程组、课程组成和课程子序，将标准化课程表保存在 `loader.canonical_df`。两个节点只需连接 `load` 端口。`CourseDataLoadNode` 将该 DataFrame 直接交给 `CourseDataLoader`，无需生成或读取中间 Excel 文件。

“准备排课数据”沿用 18 个教学周、每周 5 天、每天 10 节的配置。执行节点保留种群规模 100、迭代 1000 次的默认配置。需要复现 APS 示例的计算规模时分别设为 300 和 3000。

## 导出

`CourseSchedulingAlgorithmNode` 输出的 `optimal_sol` 和 `optimal_val` 分别是优化器的原始编码和修复前的适应度。`CourseSchedulingRepairNode` 接收同一次求解的 `scheduling` 和 `optimal_sol`，调用 `RepairEngine` 按课次修复冲突，再将原模型和 `repair_result` 传给 `CourseTimetableExportNode`。导出节点直接使用修复后的 `day` 和 `start_slot` 生成课表，并根据同一份修复结果生成报告。

- `timetable_file` 与 `timetable_json` 返回教师课表 Excel 和 JSON 路径。
- 课程总表、教师课表和班级课表使用教学周，`教师任务落实_排课回填.xlsx` 使用校历周。校历第 2 周对应教学第 1 周。各表共用授课明细，跳过实训周。多教师共用单一课型和教室类型时，按教师顺序分配剩余任务学时，允许在课次内交接。
- 修复后在任务输出目录的 `report` 子目录中导出修复失败明细、硬约束和软约束报告。APS 软约束报告中的达成度为固定模板值，不能用于判断实际达成情况。
- 独立批处理入口仍可用 `filepath` 指定已有课程数据集。未指定时从业务表生成课程，返回的 `output_files` 提供各个产物的路径。

## 验证

在项目根目录使用已安装 CGraph 和 FEALPy 的环境执行以下命令。

```powershell
python -m unittest discover -s tests/course_scheduling -p "test_*.py"
python tools/export_node_json.py --check --node-root nodes/course_scheduling
```
