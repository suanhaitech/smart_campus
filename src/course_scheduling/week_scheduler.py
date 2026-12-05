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

        group_nodes = defaultdict(list)

        for nid in self.graph.topo_order:

            node = self.graph.nodes[nid]

            group_nodes[
                node["logic_group_id"]
            ].append(nid)

        group_orders = {}

        for gid, nids in group_nodes.items():

            items = []

            for nid in nids:

                node = self.graph.nodes[nid]

                tpl_id = node["id"]

                items.append({
                    "nid": nid,
                    "tpl_id": tpl_id,
                    "order": node["order"],
                    "start": start[tpl_id],
                    "end": end[tpl_id]
                })

            group_orders[gid] = items

        blocked_weeks = {}

        # class -> training weeks
        training_weeks = defaultdict(set)

        for tb in self.training_blocks:

            weeks = range(
                tb.teaching_start_week,
                tb.teaching_end_week + 1
            )

            for cls in tb.class_set:

                training_weeks[cls].update(
                    weeks
                )

        for gid, items in group_orders.items():

            course_classes = set(gid[1])

            train_weeks = set()

            for cls in course_classes:

                train_weeks.update(
                    training_weeks.get(cls, set())
                )

            group_start = min(
                start[item["tpl_id"]]
                for item in items
            )

            group_end = max(
                end[item["tpl_id"]]
                for item in items
            )
            
            overlap_weeks = sorted(
                w
                for w in train_weeks
                if group_start <= w <= group_end
            )

            if not overlap_weeks:
                continue

            train_start = min(train_weeks)
            train_end = max(train_weeks)

            course_len = (
                group_end
                - group_start
                + 1
            )

            valid_weeks = [
                w
                for w in range(
                    group_start,
                    group_end + 1
                )
                if w not in train_weeks
            ]

            need = course_len - len(valid_weeks)

            right_capacity = 0

            w = max(group_end, train_end) + 1

            gap = train_end - train_start + 1

            right_capacity = self.weeks - max(group_end, train_end)

            right_take = min(gap, right_capacity)

            left_take = gap - right_take  

            if group_start < train_start:

                orders = sorted(
                    {item["order"] for item in items}
                )

                first_order = orders[0]
                last_order = orders[-1]

                for item in items:

                    tpl_id = item["tpl_id"]

                    if item["order"] == first_order:

                        start[tpl_id] -= left_take

                    if item["order"] == last_order:

                        end[tpl_id] += right_take

                    blocked_weeks.setdefault(
                        tpl_id,
                        set()
                    ).update(train_weeks)

                order_groups = defaultdict(list)

                for item in items:

                    order_groups[item["order"]].append(item)

                cursor = start[
                    order_groups[first_order][0]["tpl_id"]
                ]

                for order in orders:

                    order_items = order_groups[order]

                    stage_len = (
                        order_items[0]["end"]
                        - order_items[0]["start"]
                        + 1
                    )

                    if cursor in train_weeks:

                        cursor = train_end + 1

                    new_start = cursor
                    new_end = cursor + stage_len - 1

                    cursor = new_end + 1

                    for item in order_items:

                        tpl_id = item["tpl_id"]

                        start[tpl_id] = new_start
                        end[tpl_id] = new_end

                continue

            else:

                gap = train_end - train_start + 1

                new_group_start = train_end + 1

                new_group_end = (
                    new_group_start
                    + course_len
                    - 1
                )

                overflow = max(
                    0,
                    new_group_end - self.weeks
                )

                if overflow == 0:

                    new_group_start -= overflow
                    new_group_end -= overflow


                    shift = (
                        new_group_start
                        - group_start
                    )

                    for item in items:

                        tpl_id = item["tpl_id"]

                        start[tpl_id] += shift
                        end[tpl_id] += shift

                        blocked_weeks.setdefault(
                            tpl_id,
                            set()
                        ).update(train_weeks)

                else:

                    right_take = self.weeks - max(group_end, train_end)

                    left_take = overflow

                    new_group_start = train_start - left_take

                    new_group_end = self.weeks

                    orders = sorted(
                        {item["order"] for item in items}
                    )

                    first_order = orders[0]
                    last_order = orders[-1]

                    for item in items:

                        tpl_id = item["tpl_id"]

                        if item["order"] == first_order:

                            start[tpl_id] = new_group_start

                        if item["order"] == last_order:

                            end[tpl_id] = new_group_end

                        blocked_weeks.setdefault(
                            tpl_id,
                            set()
                        ).update(train_weeks)

                    order_groups = defaultdict(list)

                    for item in items:

                        order_groups[item["order"]].append(item)

                    cursor = start[
                        order_groups[first_order][0]["tpl_id"]
                    ]

                    for order in orders:

                        order_items = order_groups[order]

                        stage_len = (
                            order_items[0]["end"]
                            - order_items[0]["start"]
                            + 1
                        )

                        if cursor in train_weeks:

                            cursor = train_end + 1

                        new_start = cursor
                        new_end = cursor + stage_len - 1

                        cursor = new_end + 1

                        for item in order_items:

                            tpl_id = item["tpl_id"]

                            start[tpl_id] = new_start
                            end[tpl_id] = new_end

                continue
                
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