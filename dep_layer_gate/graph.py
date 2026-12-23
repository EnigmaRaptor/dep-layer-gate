"""Directed graph algorithms. All traversals are iterative, even on long chains."""

from collections import deque


def components(graph):
    """Tarjan SCCs. Frames hold the unvisited neighbors of each active call."""
    index, low = {}, {}
    stack, active = [], set()
    result = []

    def enter(v):
        low[v] = index[v] = len(index)
        stack.append(v)
        active.add(v)
        return v, iter(sorted(graph[v]))

    for root in sorted(graph):
        if root in index:
            continue
        frames = [enter(root)]
        while frames:
            v, neighbors = frames[-1]
            for w in neighbors:
                if w not in index:
                    frames.append(enter(w))
                    break
                if w in active:
                    low[v] = min(low[v], index[w])
            else:
                frames.pop()
                if frames:
                    parent = frames[-1][0]
                    low[parent] = min(low[parent], low[v])
                if low[v] == index[v]:
                    group = []
                    while True:
                        w = stack.pop()
                        active.remove(w)
                        group.append(w)
                        if w == v:
                            break
                    result.append(tuple(sorted(group)))
    return sorted(result)


def witness(graph, group):
    """Find a closed path through the first member of this component."""
    allowed = set(group)
    start = group[0]
    queue = deque([start])
    parent = {start: None}
    while queue:
        v = queue.popleft()
        for w in sorted(graph[v] & allowed):
            if w == start:
                path = [(v, w)]
                while v != start:
                    path.append((parent[v], v))
                    v = parent[v]
                return path[::-1]
            if w not in parent:
                parent[w] = v
                queue.append(w)
    raise AssertionError("nontrivial SCC without a cycle")


def reverse(graph):
    incoming = {v: set() for v in graph}
    for v, targets in graph.items():
        for w in targets:
            incoming[w].add(v)
    return incoming


def reachable(graph, start):
    seen = {start}
    pending = [start]
    while pending:
        for w in graph[pending.pop()]:
            if w not in seen:
                seen.add(w)
                pending.append(w)
    seen.remove(start)
    return seen


def reduced(groups, evidence):
    """Reduce the condensation DAG. Retain original endpoints for drawing."""
    owner = {v: i for i, group in enumerate(groups) for v in group}
    dag = {i: set() for i in range(len(groups))}
    internal = [[] for group in groups]
    between = {}
    for v, w in sorted(evidence):
        a, b = owner[v], owner[w]
        edge = dict(source=v, target=w, **evidence[v, w])
        if a == b:
            internal[a].append(edge)
        else:
            dag[a].add(b)
            between.setdefault((a, b), []).append(edge)
    # A direct neighbor is redundant exactly when another neighbor reaches it.
    # Process sinks first so each descendant set is computed only once.
    parents = reverse(dag)
    pending = {v: len(targets) for v, targets in dag.items()}
    ready = [v for v in dag if not pending[v]]
    descendants = {}
    redundant = set()
    while ready:
        v = ready.pop()
        indirect = set().union(*(descendants[w] for w in dag[v]))
        redundant.update((v, w) for w in dag[v] & indirect)
        descendants[v] = dag[v] | indirect
        for parent in parents[v]:
            pending[parent] -= 1
            if not pending[parent]:
                ready.append(parent)
    return {
        "nodes": [dict(id=i, modules=group, internal_edges=internal[i])
                  for i, group in enumerate(groups)],
        "edges": [dict(source=a, target=b, witnesses=between[a, b])
                  for a, b in sorted(between.keys() - redundant)],
    }
