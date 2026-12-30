# 场景知识库

本知识库用于支持新人入门、知识沉淀和人与 AI 协作，收录场景概览、专业知识、共享知识及工作流与计算节点文档。

## 目录结构

```text
kb/
├── README.md
├── scenario_overview.md
├── topics/
│   ├── README.md
│   ├── course_scheduling/
│   │   ├── README.md
│   │   └── <序号>_<知识点>.md
│   └── campus_traffic/
│       ├── README.md
│       ├── <序号>_<知识点>.md
│       └── 04_需求驱动的校园交通调度分层建模/
│           ├── README.md
│           ├── 模型与算法.md
│           ├── 工程经验.md
│           └── 算例与验证.md
├── shared/
│   └── README.md
└── workflow_and_node_docs/
    ├── README.md
    ├── course_scheduling/
    │   ├── README.md
    │   ├── workflow_design.md
    │   ├── course_scheduling_workflow.svg
    │   └── compute_nodes/
    │       ├── README.md
    │       └── <节点名称>.md
    └── campus_traffic/
        ├── README.md
        ├── campus_traffic_workflow_design.md
        ├── preprocessing_node.md
        ├── demand_prediction_node.md
        ├── fleet_allocation_node.md
        ├── vehicle_allocation_node.md
        └── map_visualization_node.md
```

## 内容入口

| 类型 | 入口 | 职责 |
| --- | --- | --- |
| 场景概览 | [场景概览](scenario_overview.md) | 说明场景范围、研究对象和总体能力 |
| 专业知识 | [专业知识主题](topics/README.md) | 按专业方向组织知识点 |
| 共享知识 | [共享知识](shared/README.md) | 收录跨主题复用的模型、算法和基础知识 |
| 研发文档 | [工作流与计算节点文档](workflow_and_node_docs/README.md) | 说明工作流设计、节点职责和接口 |

## 编写约定

- 知识点默认使用单篇 Markdown。需要拆分时，在同一目录下组织相关文档，以 `README.md` 为统一入口。
- 按主题需要说明背景与目标、模型、算法、工程经验、算例与验证、参考与关联。
- 专业主题目录设置 `README.md`，说明范围、知识点索引和必要的阅读顺序。
- 知识点与相关工作流和节点文档相互引用。
- 所统计的知识点来自专业知识和共享知识栏目。场景概览及研发文档在对应栏目维护。

[排课系统专业知识](topics/course_scheduling/README.md)收录 7 个知识点，涵盖教学任务、周次编排、资源约束、优化与修复、教室分配和课表验收。

[校园交通专业知识](topics/campus_traffic/README.md)收录 14 个知识点，涵盖课表与住宿、路网建模、出行链与就餐分流、乘车需求、线路分配与运力、满编与弹性配车、服务评价和地图可视化。

研发文档已收录[排课系统](workflow_and_node_docs/course_scheduling/README.md)和[校园交通](workflow_and_node_docs/campus_traffic/README.md)的工作流设计与计算节点说明。

目录组织参考 [campus_traffic 知识库](http://172.20.163.11:1500/sftg/campus_traffic/-/tree/develop/kb?ref_type=heads)。文档编写遵循 [场景能力仓库知识库建设与知识点编写方式](https://github.com/suanhaitech/tiangong/blob/develop/guides/场景能力仓库知识库建设与知识点编写方式.md) 和 [知识点编写模板与指导](https://github.com/suanhaitech/tiangong/blob/develop/guides/知识点编写模板与指导.md)。
