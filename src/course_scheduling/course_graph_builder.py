import math
from collections import defaultdict, deque, Counter

class CourseGraphBuilder:

    def __init__(self, templates):
        
        self.templates = templates
        self.nodes = []
        self.edges = []
        self.group_map = defaultdict(list)
        self.block_map = {}

    def parse_classes(self, s):

        classes = s.replace("，", ",").split(",")
        classes = [c.strip() for c in classes if c.strip()]
        return tuple(sorted(classes))

    def _compute_priority(self, nodes):

        teachers = set()
        has_sequence = False

        for n in nodes:
            teachers.update(n["teachers"])
            if "实验" in n["course_types"]:
                has_sequence = True

        if len(teachers) > 1:
            return 0

        teacher = next(iter(teachers))
        load = self.teacher_global_load[teacher]

        if load >= 3:
            return 1 + (10 - load) * 0.01
        
        if has_sequence:
            return 2

        return 3

    def topo_sort(self):

        indeg = defaultdict(int)
        adj = defaultdict(list)

        for u, v in self.edges:
            adj[u].append(v)
            indeg[v] += 1

        q = deque([n["id"] for n in self.nodes if indeg[n["id"]] == 0])
        order = []

        while q:
            u = q.popleft()
            order.append(u)

            for v in adj[u]:
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)

        if len(order) != len(self.nodes):
            raise ValueError("Cycle detected in course graph")

        return order
    
    def build(self):

        # -------- Step 1: nodes --------
        # Convert CourseTemplate into normalized graph nodes
        # Each node represents a schedulable unit
        for i, tpl in enumerate(self.templates):

            classes = tuple(sorted([c.strip() for c in tpl.class_names if c.strip()]))

            logic_group_id = (tpl.course_group_id, classes)

            node = {
                "id": i,
                "name": tpl.name,
                "group_id": tpl.course_group_id,
                "logic_group_id": logic_group_id,
                "subtype": tpl.subtype,
                "order": tpl.order,
                "classes": classes,
                "teachers": tuple(sorted(tpl.teacher_names)),
                "prerequisite": tpl.prerequisite,
                "duration": math.ceil(
                    tpl.total_hours / (tpl.session_length * tpl.sessions_per_week)
                ),
                "session_length": tpl.session_length,
                "course_types": tpl.course_types,
                "sessions_per_week": tpl.sessions_per_week
            }

            self.nodes.append(node)
            self.group_map[logic_group_id].append(node)

        # -------- Step 2: block_map --------
        # Aggregate nodes into logical blocks (course_group_id + class set)
        #
        # For each block:
        #   - duration:
        #       If multi-session → take max duration
        #       Else → sum durations
        #
        #   - teachers:
        #       Union of all teachers in the block
        #
        #   - priority:
        #       Computed based on scheduling difficulty
        for lg, nodes in self.group_map.items():

            if any(n["sessions_per_week"] > 1 for n in nodes):
                total_duration = max(n["duration"] for n in nodes)
            else:
                total_duration = sum(n["duration"] for n in nodes)

            teachers = set()
            for n in nodes:
                teachers.update(n["teachers"])

            self.block_map[lg] = {
                "nodes": nodes,
                "duration": total_duration,
                "teachers": tuple(sorted(teachers)),
                # "priority": self._compute_priority(nodes)
            }

        self.teacher_global_load = Counter()

        for block in self.block_map.values():
            for t in block["teachers"]:
                self.teacher_global_load[t] += 1
        
        for lg, block in self.block_map.items():
            block["priority"] = self._compute_priority(block["nodes"])

        # -------- Step 3: order-based precedence --------
        # Multiple nodes may share the same order
        #
        # Example:
        #
        #   order=1:
        #       #1, #2
        #
        #   order=2:
        #       #3, #4
        #
        # Then:
        #
        #   #1 -> #3
        #   #1 -> #4
        #   #2 -> #3
        #   #2 -> #4
        #
        for lg, nodes in self.group_map.items():

            # ---------------------------------
            # ordered nodes only
            # ---------------------------------
            nodes_seq = [
                n for n in nodes
                if n["order"] is not None
            ]

            if len(nodes_seq) <= 1:
                continue

            # ---------------------------------
            # group by order
            # ---------------------------------
            order_groups = defaultdict(list)

            for n in nodes_seq:

                order_groups[n["order"]].append(n)

            # ---------------------------------
            # validate continuity
            # ---------------------------------
            unique_orders = sorted(
                order_groups.keys()
            )

            expected_orders = list(
                range(
                    1,
                    max(unique_orders) + 1
                )
            )

            if unique_orders != expected_orders:

                raise ValueError(
                    f"{lg} order is not continuous: "
                    f"{unique_orders}"
                )

            # ---------------------------------
            # build layer precedence
            # ---------------------------------
            for i in range(len(unique_orders)-1):

                o1 = unique_orders[i]
                o2 = unique_orders[i+1]

                prev_nodes = order_groups[o1]
                next_nodes = order_groups[o2]

                for u in prev_nodes:
                    for v in next_nodes:

                        self.edges.append(
                            (u["id"], v["id"])
                        )

        
        # -------- Step 4: prerequisite edges --------
        # Add edges based on prerequisite relationships
        #
        # If course A is prerequisite of B:
        #   All nodes in group A → node B
        group_to_logic = defaultdict(list)
        for lg in self.group_map:
            group_to_logic[lg[0]].append(lg)

        for node in self.nodes:
            pre = node["prerequisite"]
            if not pre:
                continue

            pres = [p.strip() for p in str(pre).split(",")]

            for p in pres:
                for lg in group_to_logic[p]:
                    for pre_node in self.group_map[lg]:
                        self.edges.append((pre_node["id"], node["id"]))

        # -------- Step 5: topo sort --------
        self.topo_order = self.topo_sort()

        return self