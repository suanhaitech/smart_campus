# 校园交通工作流与计算节点文档

本目录维护校园配车地图工作流设计及其两个计算节点的接口说明。

## 工作流文档索引

- [校园配车地图工作流设计](campus_traffic_workflow_design.md)

## 计算节点文档索引

- [N01 校园交通分析与车辆配置](vehicle_allocation_node.md)
- [N02 校园地图可视化](map_visualization_node.md)

## 关联目录

- [工作流与计算节点文档](../README.md)
- [校园交通专业知识](../../topics/campus_traffic/README.md)
- [校园配车地图工作流验证与验收报告](../../../validations/campus_traffic_map_validation_acceptance_report.md)

## 规范与验证

- 节点注册、属性和输出遵守 CGraph 节点库协议。修改节点类后，用 `python tools/export_node_json.py --clean` 同步导出，使用 `python tools/export_node_json.py --check` 检查定义。 [节点开发规范导航](https://github.com/suanhaitech/tiangong/blob/develop/guides/节点开发规范导航.md) · [节点库协议](https://github.com/suanhaitech/tiangong/blob/develop/kb/explanation/node-library-protocol.md)
- 节点分类按主职责和主产物确定，属性与输出沿用导出的类型、显示名称及默认值。 [节点分类定义](https://github.com/suanhaitech/tiangong/blob/develop/kb/reference/node_taxonomy_definition.md) · [计算节点文档规范](https://github.com/suanhaitech/tiangong/blob/develop/kb/explanation/compute_node_documentation_spec.md)
- 自定义场景节点的接口检查、异常用例和双节点端到端验证由现有测试覆盖。 [校园交通测试与复现](../../../tests/campus_traffic/README.md) · [工作流验证与验收报告](../../../validations/campus_traffic_map_validation_acceptance_report.md)
