from typing import List, Dict
import math
import pprint
from collections import defaultdict

class WeekConstraintBuilder:

    def __init__(self, templates, config):
        self.templates = templates
        self.config = config

    def build(self):

        unique_templates = {}

        for tpl in self.templates:

            key = (tpl.group_id, tpl.order)

            if key not in unique_templates:
                unique_templates[key] = tpl

        groups = defaultdict(list)

        for tpl in unique_templates.values():
            groups[tpl.group_id].append(tpl)

        course_constraints = {}

        for group_id, group in groups.items():

            group = sorted(
                group,
                key=lambda x: x.order
            )

            stages = []

            for tpl in group:

                base = tpl.session_length * tpl.sessions_per_week

                duration = tpl.total_hours // base

                stages.append({
                    "order": tpl.order,
                    "course_types": tpl.course_types,
                    "duration": duration
                })

            teacher_requests = []

            for tpl in group:

                if (
                    tpl.required_start_week is None
                    and 
                    tpl.required_end_week is None
                ):
                    continue

                teacher_requests.append({
                    "teacher": ";".join(tpl.teacher_names),
                    "stage_order": tpl.order,
                    "required_start_week": tpl.required_start_week,
                    "required_end_week": tpl.required_end_week,
                    "hours": tpl.total_hours
                })

            result = self.build_course_week_constraints(
                course_name=group[0].course_group_id,
                stages=stages,
                teacher_requests=teacher_requests
            )

            base_tpl = group[0]
            
            logic_group_id = (
                base_tpl.course_group_id,
                tuple(sorted(base_tpl.class_names))
            )

            course_constraints[logic_group_id] = result

        print(f"课程组总数: {len(course_constraints)}")   
        
        status_counter = defaultdict(int)

        for result in course_constraints.values():

            status_counter[
                result["status"]
            ] += 1

        status_counter = defaultdict(int)

        invalid_count = 0

        invalid_examples = []

        for result in course_constraints.values():

            status_counter[
                result["status"]
            ] += 1

            for item in result["stage_validity"]:

                if not item["valid"]:

                    invalid_count += 1

                    if len(invalid_examples) < 20:

                        invalid_examples.append({
                            "course":
                                result["course_name"],
                            **item
                        })
        
        self.course_constraints = course_constraints

        return course_constraints

    def build_course_week_constraints(self, course_name: str,
                                      stages: List[Dict],
                                      teacher_requests: List[Dict]):

        # 先计算每阶段的累积offset
        stage_offsets = {}
        offset = 0
        for stage in stages:
            stage_offsets[stage["order"]] = offset
            offset += stage["duration"]

        # 初始化课程整体最早开始周
        course_start_week = 1
        course_end_week = offset  # 暂定，后面可能调整

        stage_validity = []
        candidate_course_starts = []
        weighted_candidates = []

        for req in teacher_requests:
            stage_order = req["stage_order"]
            duration = next(s["duration"] for s in stages if s["order"] == stage_order)
            offset_before = stage_offsets[stage_order]

            # 仅处理required_start_week
            req_start = req.get("required_start_week")
            if req_start is not None:

                candidate_course_start = req_start - offset_before

                candidate_course_end = candidate_course_start + offset - 1 

                if candidate_course_start < 1:
                    # 无效
                    stage_validity.append({
                        "teacher": req["teacher"],
                        "stage_order": stage_order,
                        "valid": False,
                        "reason":
                            f"反推课程开始周={candidate_course_start}<1"
                    })
                elif candidate_course_end > self.config.weeks:

                    # 无效
                    stage_validity.append({
                        "teacher": req["teacher"],
                        "stage_order": stage_order,
                        "valid": False,
                        "reason":
                            f"反推课程结束周={candidate_course_end}>{self.config.weeks}"
                    })
                else:
                    # 有效，反推课程start_week
                    stage_validity.append({
                        "teacher": req["teacher"],
                        "stage_order": stage_order,
                        "valid": True,
                        "course_start": candidate_course_start
                    })

                    candidate_course_starts.append(
                        candidate_course_start
                    )
                    weighted_candidates.append({
                        "start": candidate_course_start,
                        "weight": req["hours"]
                    })

            else:
                # 没有起始周要求，默认有效
                stage_validity.append({
                    "teacher": req["teacher"],
                    "stage_order": stage_order,
                    "valid": True
                })

        valid_starts = sorted(set(candidate_course_starts))

        weighted_start = None

        if len(valid_starts) == 0:

            status = "NO_CONSTRAINT"

            course_start_week = None
            course_end_week = None

        elif len(valid_starts) == 1:

            status = "OK"

            course_start_week = valid_starts[0]

            course_end_week = (
                course_start_week
                + offset
                - 1
            )

        else:

            status = "RESOLVED_BY_WEIGHT"

            total_weight = sum(
                x["weight"]
                for x in weighted_candidates
            )

            weighted_start = (
                sum(
                    x["start"] * x["weight"]
                    for x in weighted_candidates
                )
                / total_weight
            )

            course_start_week = math.floor(
                weighted_start + 0.5
            )

            course_end_week = (
                course_start_week
                + offset
                - 1
            )
        

        return {
            "course_name": course_name,

            "status": status,

            "weighted_start": weighted_start,

            "course_start_week": course_start_week,

            "course_end_week": course_end_week,

            "candidate_course_starts":
                candidate_course_starts,

            "stage_validity": stage_validity
        }


# 示例调用
if __name__ == "__main__":
    stages = [
        {"order": 1, "type": "理论", "duration": 2},
        {"order": 2, "type": "理论", "duration": 1},
        {"order": 3, "type": "理论", "duration": 1},
        {"order": 4, "type": "理论", "duration": 1},
        {"order": 5, "type": "理论", "duration": 1},
        {"order": 6, "type": "理论", "duration": 1},
        {"order": 7, "type": "理论", "duration": 1},
        {"order": 8, "type": "理论", "duration": 1},
        {"order": 9, "type": "理论", "duration": 1},
    ]

    teacher_requests = [
        {
            "teacher": "20154401刘祥",
            "stage_order": 2,
            "required_start_week": 5,
            "required_end_week": 6,
            "hours": 4
        },

        {
            "teacher": "20194783李艳丰",
            "stage_order": 3,
            "required_start_week": 7,
            "required_end_week": 8,
            "hours": 4
        }
    ]

    result = WeekConstraintBuilder.build_course_week_constraints(
        "中共党史专题",
        stages,
        teacher_requests
    )

    pprint.pprint(result)