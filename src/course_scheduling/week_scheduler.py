import logging
from bisect import bisect_left
from collections import defaultdict

class WeekScheduler:

    def __init__(self, graph, weeks, course_constraints=None, training_blocks=None):

        self.graph = graph
        self.weeks = weeks
        self.course_constraints = course_constraints
        self.training_blocks = training_blocks

        self.teacher_week_load = defaultdict(
            lambda: defaultdict(float)
        )
        self.class_week_load = defaultdict(
            lambda: [0] * (self.weeks + 1)
        )

        self.start = {}
        self.end = {}

        self.teacher_last_end = {}
        self.group_time = {}

        # Initialize teacher availability
        for node in graph.nodes:
            for t in node["teachers"]:
                self.teacher_last_end[t] = 0

        self.teacher_load = {t: 0 for t in self.teacher_last_end}
    
    def _compute_teacher_balance_cost(
        self,
        start,
        duration,
        teachers,
        sessions_per_week
    ):

        cost = 0

        end = start + duration - 1

        for t in teachers:

            loads = self.teacher_week_load[t]

            for w in range(start, end + 1):

                cost += (loads[w] + sessions_per_week) ** 2

        return cost
    
    def _compute_class_balance_cost(self, start, duration, classes):

        end = start + duration - 1

        cost = 0

        for cls in classes:

            loads = self.class_week_load[cls]

            for w in range(start, end + 1):

                cost += loads[w]

        return cost
    
    def _compute_cost(self, start, duration, teachers, classes, sessions_per_week):

        end = start + duration - 1
        overlap = 0
        
        for t in teachers:

            t_end = self.teacher_last_end[t]
            overlap += max(0, min(end, t_end) - start + 1)
        
        overlap_penalty = overlap * 100

        balance_penalty = (
            self._compute_class_balance_cost(
                start,
                duration,
                classes
            )
        )

        teacher_balance_penalty = (
            self._compute_teacher_balance_cost(
                start,
                duration,
                teachers,
                sessions_per_week
            )
        )
        
        lateness_penalty = start * 0
        
        return overlap_penalty + lateness_penalty + balance_penalty * 10 + teacher_balance_penalty
    
    def apply_training_blocks(self, start, end):
        """按有效教学周分配各子序，实训占用的周不计入授课时长。"""
        training_weeks = defaultdict(set)
        for block in self.training_blocks or ():
            first = max(1, block.teaching_start_week)
            last = min(self.weeks, block.teaching_end_week)
            for cls in block.class_set:
                training_weeks[cls].update(range(first, last + 1))

        # 同一子序的多个 Session 共享起止周，只计算一次教学时长。
        groups = defaultdict(lambda: defaultdict(list))
        for nid in self.graph.topo_order:
            node = self.graph.nodes[nid]
            groups[node["logic_group_id"]][node["order"]].append(node["id"])

        blocked_weeks = {}
        for group_id, stages in groups.items():
            blocked = set()
            for cls in group_id[1]:
                blocked.update(training_weeks.get(cls, ()))
            if not blocked:
                continue

            ids = [sid for stage in stages.values() for sid in stage]
            first = min(start[sid] for sid in ids)
            last = max(end[sid] for sid in ids)
            if not any(first <= week <= last for week in blocked):
                continue

            for sid in ids:
                blocked_weeks[sid] = blocked.copy()

            available = [week for week in range(1, self.weeks + 1) if week not in blocked]
            lengths = {}
            for order, stage in stages.items():
                sid = stage[0]
                lengths[order] = self.graph.nodes[sid].get("duration", end[sid] - start[sid] + 1)
            required = sum(lengths.values())
            if required > len(available):
                logging.warning(
                    "实训后教学周不足：%s，需要 %d 周，可用 %d 周，缺少 %d 周",
                    group_id, required, len(available), required - len(available),
                )
                if len(available) < len(stages):
                    # 无法为每个子序分配一周时，保留原区间并由实训掩码排除停课周。
                    continue

            # 优先从原开始周向后顺延，学期末空间不足时才向前借用有效周。
            cursor = min(bisect_left(available, first), max(0, len(available) - required))
            for index, order in enumerate(sorted(stages)):
                # 总周数不足时，给每个后续子序至少留一个有效周。
                later_stages = len(stages) - index - 1
                stop = min(cursor + lengths[order], len(available) - later_stages)
                for sid in stages[order]:
                    start[sid] = available[cursor]
                    end[sid] = available[stop - 1]
                cursor = stop

        return start, end, blocked_weeks

    def run(self):

        # ---------------------------------
        # build order layers
        # ---------------------------------
        layer_groups = defaultdict(list)

        layer_topo_order = []
        seen_layers = set()

        for nid in self.graph.topo_order:

            node = self.graph.nodes[nid]

            layer_key = (
                node["logic_group_id"],
                node["order"]
            )

            layer_groups[layer_key].append(nid)

            if layer_key not in seen_layers:

                layer_topo_order.append(layer_key)

                seen_layers.add(layer_key)
        
        # ---------------------------------
        # topo-order scheduling
        # ---------------------------------        
        for layer_key in layer_topo_order:

            nids = layer_groups[layer_key]

            sample_node = self.graph.nodes[nids[0]]

            duration = sample_node["duration"]

            teachers = sample_node["teachers"]

            classes = sample_node["classes"]

            sessions_per_week = sample_node["sessions_per_week"]

            # ---------------------------------
            # predecessor constraint
            # ---------------------------------
            pred_end = 0

            logic_group_id = sample_node["logic_group_id"]

            constraint = self.course_constraints.get(
                logic_group_id
            )

            constraint = None

            if self.course_constraints is not None:

                constraint = self.course_constraints.get(
                    sample_node["logic_group_id"]
                )

            preds = []
            
            for nid in nids:

                for u, v in self.graph.edges:

                    if v == nid:

                        preds.append(
                            (
                                u,
                                self.graph.nodes[u]["name"],
                                self.end[u]
                            )
                        )

                        pred_end = max(
                            pred_end,
                            self.end[u]
                        )

            # ---------------------------------
            # earliest start
            # ---------------------------------
            if sample_node["order"] == 1:

                if (
                    constraint is not None
                    and
                    constraint["status"] == "OK"
                ):

                    earliest_start = max(
                        constraint["course_start_week"],
                        pred_end + 1
                    )

                else:

                    earliest_start = max(
                        1,
                        pred_end + 1
                    )

            else:

                earliest_start = pred_end + 1
            
            # ---------------------------------
            # continuation stage
            # ---------------------------------
            if sample_node["order"] > 1:

                start = pred_end + 1

                end = start + duration - 1

                if end > self.weeks:

                    raise ValueError(
                        f"课程无法安排："
                        f"{logic_group_id}, "
                        f"pred_end={pred_end}, "
                        f"duration={duration}"
                    )

                for nid in nids:

                    self.start[nid] = start
                    self.end[nid] = end

                for cls in classes:

                    for w in range(start, end + 1):

                        self.class_week_load[cls][w] += (
                            sessions_per_week
                        )

                for t in teachers:

                    self.teacher_last_end[t] = max(
                        self.teacher_last_end[t],
                        end
                    )

                    self.teacher_load[t] += 1

                continue
            
            # ---------------------------------
            # candidate start weeks
            # ---------------------------------
            remaining_duration = 0

            current_order = sample_node["order"]

            future_layer_duration = {}

            for node in self.graph.group_map[logic_group_id]:

                order = node["order"]

                if (
                    order is not None
                    and
                    order > current_order
                ):

                    future_layer_duration[order] = max(
                        future_layer_duration.get(order, 0),
                        node["duration"]
                    )
     
            remaining_duration = sum(future_layer_duration.values())
            
            latest_start = self.weeks - duration - remaining_duration + 1

            if earliest_start > latest_start:

                raise ValueError(
                    f"课程无法安排："
                    f"{logic_group_id}, "
                    f"earliest_start={earliest_start}, "
                    f"latest_start={latest_start}, "
                    f"duration={duration}"
                )
            
            candidates = set()

            candidates.add(pred_end + 1)

            for s in range(
                pred_end + 1,
                latest_start + 1
            ):
                candidates.add(s)
            
            # ---------------------------------
            # select best start
            # ---------------------------------
            
            best_start = None

            best_cost = float("inf")

            for s in candidates:

                s = max(1, s)

                if s < earliest_start:
                        continue
                
                end = s + duration - 1

                # semester boundary
                if end > self.weeks:

                    continue

                cost = self._compute_cost(
                    s,
                    duration,
                    teachers,
                    classes,
                    sessions_per_week
                )
                
                if cost < best_cost:
                
                    best_cost = cost

                    best_start = s

            # ---------------------------------
            # fallback
            # ---------------------------------
            if best_start is None:

                raise ValueError(
                    f"课程无法满足周次约束: "
                    f"{logic_group_id}, "
                    f"pred_end={pred_end}, "
                    f"duration={duration}"
                )

            start = best_start

            end = start + duration - 1

            # ---------------------------------
            # assign
            # ---------------------------------
            for nid in nids:
            
                self.start[nid] = start

                self.end[nid] = end
            
            # ---------------------------------
            # update class load
            # ---------------------------------
            for cls in classes:

                for w in range(start, end + 1):

                    self.class_week_load[cls][w] += sessions_per_week
            
            # ---------------------------------
            # update teacher state
            # ---------------------------------
            for t in teachers:

                self.teacher_last_end[t] = max(
                    self.teacher_last_end[t],
                    end
                )

                self.teacher_load[t] += 1

                for w in range(start, end + 1):

                    self.teacher_week_load[t][w] += (
                        sessions_per_week
                    )
        
        return self.start, self.end