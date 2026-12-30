# 智慧校园排课系统

本主题说明如何将教务业务表转换为一学期的课表，以及怎样判定排课结果能否交付。文档覆盖 [Python 示例](../../../tests/course_scheduling/course_scheduling_example.py) 串联的六个节点。

- **理解排课规则**　从[专业知识主题](../../topics/course_scheduling/README.md)查阅约束模型、手算示例和合成案例。
- **了解流程**　阅读[工作流设计](workflow_design.md)或打开[工作流图](course_scheduling_workflow.svg)。
- **准备数据**　按[读取排课文件](compute_nodes/course_file_read.md)检查表头与关联键，再核对[先行课与实训周](compute_nodes/course_data_load.md)。
- **接入节点**　从[节点索引](compute_nodes/README.md)查找节点 ID、端口、默认值及源码。
- **复核结果**　先看[修复统计](compute_nodes/course_scheduling_repair.md)，再按[课表核对步骤](compute_nodes/course_timetable_export.md)检查教室、教师学时和周次。

> 归档的[平台执行图](../../../workflows/2129763580420165632/graph.json)保留五节点接线。当前导出节点要求修复结果，复用旧图前须按工作流设计更新接线。

返回[工作流与计算节点文档](../README.md) · [场景知识库](../../README.md)
