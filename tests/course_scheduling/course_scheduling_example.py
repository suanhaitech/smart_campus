# planner:
# domain: opt
# goal: 使用元启发式算法求解课程排课问题
# title: 课程排课工作流程
# keywords: 排课, 课程调度, 元启发式算法

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cgraph

from nodes.course_scheduling.course_data_load import CourseDataLoadNode
from nodes.course_scheduling.course_file_read import CourseFileReadNode
from nodes.course_scheduling.course_problem_build import CourseProblemBuildNode
from nodes.course_scheduling.course_scheduling_algorithm import CourseSchedulingAlgorithmNode
from nodes.course_scheduling.course_scheduling_repair import CourseSchedulingRepairNode
from nodes.course_scheduling.course_timetable_export import CourseTimetableExportNode


def main(storage=REPO_ROOT / "results"):
    data_dir = REPO_ROOT / "src" / "course_scheduling"
    read_node = CourseFileReadNode.construct()
    read_node.subs(
        teacher_task_path=str(data_dir / "教师任务落实.xlsx"),
        semester_task_path=str(data_dir / "学期任务落实.xlsx"),
        class_student_map_path=str(data_dir / "教学班学生构成情况中间表2.csv"),
        priority_courses_path=str(data_dir / "先行排课课程.xlsx"),
        dormitory_distance_path=str(data_dir / "宿舍区到教学区距离表.xlsx"),
        room_info_path=str(data_dir / "教室信息表.xlsx"),
        class_info_path=str(data_dir / "班级信息表.xlsx"),
        calendar_path=str(data_dir / "Calendar.json"),
    )

    load_node = CourseDataLoadNode.construct()
    load_node.subs(load=read_node["load"])
    read_node.link(load_node)

    problem_node = CourseProblemBuildNode.construct()
    problem_node.subs(course_data=load_node["course_data"])
    load_node.link(problem_node)

    algorithm_node = CourseSchedulingAlgorithmNode.construct()
    algorithm_node.subs(
        options=problem_node["options"],
        population_size=300,
        max_iterations=3000,
    )
    problem_node.link(algorithm_node)

    repair_node = CourseSchedulingRepairNode.construct()
    repair_node.subs(
        scheduling=algorithm_node["scheduling"],
        optimal_sol=algorithm_node["optimal_sol"],
    )
    algorithm_node.link(repair_node)

    export_node = CourseTimetableExportNode.construct()
    export_node.subs(
        scheduling=repair_node["scheduling"],
        repair_result=repair_node["repair_result"],
        storage=str(storage),
    )
    repair_node.link(export_node)

    graph = cgraph.graph(
        [read_node],
        outputs={
            "timetable_file": export_node["timetable_file"],
            "timetable_json": export_node["timetable_json"],
        },
    )
    run_graph = graph.lambdify()
    print(run_graph())


if __name__ == "__main__":
    main()
