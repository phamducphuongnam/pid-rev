# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Compare two P&ID revisions and work out what the change does to relief paths and isolation points.

Everything here is topology read from the drawing. It does not check relief sizing, valve position in the field or energy sources
other than piping. Every finding is an item for an engineer to check, never a clearance.

compare(old, new) returns lists of findings:
  relief       an item whose way to a relief device changed: the best way, or any device it reaches directly
  discharge    a relief device whose way out changed
  new_items    equipment that is new on the drawing and has no open way to a relief device
  trapped      piping that valves can now shut in on all sides, with no relief device on it
  isolation    an item whose first manual valves, or branches without one, changed
  structure    what was added, removed, moved or renumbered
  not_checked  what the drawing does not say
Every finding carries `marks`: the node ids to point at in the old and in the new drawing, the item itself first.
"""
import bisect
import collections
import heapq
import itertools

from .graph import BLIND, COLLECTOR, MACHINE, VESSEL, role

CLOSABLE = {"manual", "powered"}
FITTINGS = CLOSABLE | {"check", "relief"}   # what is recognised and compared even without a tag
ENDS = {"equipment", "boundary", "relief"}
FAR = 3          # more closable valves than this on the best path: the device is hardly this item's own protection, so report it in one line
RANK = {"open": 0, "blockable": 1, "closed": 2, "none": 3}
NO_PATH = {"state": "none", "device": None, "valves": [], "shut": 0, "ok": True}


class Net:
    def __init__(self, g):
        self.n, self.adj, self.warnings = g["nodes"], collections.defaultdict(list), list(g.get("warnings") or [])
        for e in g["edges"]:
            d = e.get("dir", True)
            self.adj[e["a"]].append((e["b"], True if d else None, e))
            self.adj[e["b"]].append((e["a"], False if d else None, e))
        self.tag, self.same_tag, self._ends, self._names = {}, collections.defaultdict(list), {}, {}
        self.paired_tags = {}
        for i, n in self.n.items():
            if not n["tag"]: continue
            self.tag.setdefault(n["tag"], i)
            if n["role"] in ENDS | FITTINGS: self.same_tag[n["tag"]].append(i)
        for t, ids in self.same_tag.items(): self.tag[t] = ids[0]
        self._regions()

    def sides(self, i):
        """Separate pressure sides of an item: a vessel is one; a machine has suction and discharge; anything else is split by service."""
        kind, out = self.n[i]["kind"], collections.defaultdict(list)
        for x in self.adj[i]:
            if kind in VESSEL: key = ""
            elif kind in MACHINE: key = "unknown side" if x[1] is None else "discharge" if x[1] else "suction"
            else: key = x[2]["service"] or ""
            out[key].append(x)
        return dict(out)

    def unclear_sides(self, i):
        """Why the pressure sides of an item cannot be told apart, or None."""
        if self.n[i]["kind"] in VESSEL | MACHINE: return None
        sides = self.sides(i)
        if len(sides.get("", ())) > 1: return "no_service"
        if any(s and sum(x[1] is True for x in c) > 1 and sum(x[1] is False for x in c) > 1 for s, c in sides.items()): return "one_service"
        return None

    def through(self, i, came, x):
        """May pressure go on from node i to neighbour x, having arrived by `came` (neighbour, forward, edge)?"""
        n = self.n[i]
        if n["role"] in ("relief", "boundary"): return False
        if n["role"] == "check": return came[1] is not False and x[1] is not False    # direction not drawn: allow, the edge is already unconfirmed
        if n["role"] == "equipment":
            return n["kind"] in VESSEL or (n["kind"] not in MACHINE and came[2]["service"] is not None and came[2]["service"] == x[2]["service"])
        return True

    def _walk(self, start, conns, through, confirmed=False):
        """Every pipe reached from `conns`, best way first: fewest closed valves, fewest valves, fewest unconfirmed readings, shortest."""
        n, q, seen, done, k, push = self.n, [], set(), set(), itertools.count(), heapq.heappush
        for x in conns: push(q, ((0, 0, (not x[2]["ok"]) + (not n[x[0]]["ok"]), 0), next(k), x, None))
        while q:
            (shut, valves, unsure, steps), _, came, path = heapq.heappop(q)
            i, _, e = came
            if i == start or (i, id(e)) in seen or confirmed and unsure: continue           # by pipe, not by item: what lies beyond can depend on how you came in
            seen.add((i, id(e)))
            yield came, (shut, unsure, path)
            if n[i]["role"] in CLOSABLE or n[i]["role"] == "pass" or n[i]["kind"] in VESSEL:       # here it does not matter how you came in, and the first way in was the best
                if i in done: continue
                done.add(i)
            if n[i]["role"] in CLOSABLE: shut, valves, path = shut + n[i]["closed"], valves + 1, (path, i)
            for x in self.adj[i]:
                j, _, f = x
                if f is not e and j != start and (j, id(f)) not in seen and through(i, came, x):
                    push(q, ((shut, valves, unsure + (not f["ok"]) + (not n[j]["ok"]), steps + 1), next(k), x, path))

    @staticmethod
    def _way(i, found):
        """Written out: the way to item i that _walk found. The valves on it come as nested pairs, last one outermost."""
        (shut, unsure, path), valves = found, []
        while path:
            path, v = path
            valves.append(v)
        return {"state": "closed" if shut else "blockable" if valves else "open", "device": i, "valves": valves[::-1], "shut": shut, "ok": not unsure}

    def loose(self, i): return self.n[i]["role"] == "pass" and len(self.adj[i]) < 2     # the drawing goes on where we cannot see

    def relief(self, start, conns, confirmed=False):
        """Best way from one side of an item to the INLET of a relief device. confirmed: follow confirmed readings only."""
        sure = True
        for (i, forward, e), found in self._walk(start, conns, self.through, confirmed):
            n = self.n[i]
            if n["role"] == "relief" and forward is not False: return self._way(i, found)        # reached from its outlet: not protection
            sure = sure and not found[1] and not self.loose(i)
            if n["role"] == "equipment" and n["kind"] not in VESSEL | MACHINE and e["service"] is None: sure = False    # stopped for want of a service
        return {**NO_PATH, "ok": sure}

    def also_closed(self, start, conns, way):
        """Closed valves that block the other ways to a relief device. `way` is the best one and is itself through a closed valve."""
        if way["state"] != "closed": return []
        front = _unique(i for (i, _, _), found in self._walk(start, conns, self.through) if self.n[i]["role"] in CLOSABLE and self.n[i]["closed"] and not found[0])
        def opens(v):       # with every other valve of the front as a wall, does the way through v reach a relief device?
            wall = lambda i, came, x: (i == v or i not in front) and self.through(i, came, x)
            return any(self.n[i]["role"] == "relief" and forward is not False for (i, forward, _), _ in self._walk(start, conns, wall))
        return [v for v in front if v not in way["valves"] and opens(v)]

    def near(self, start, conns, confirmed=False, *, direct=True):
        """Best way to each device, stopping at other equipment by default."""
        ways = {}
        def through(i, came, x):
            return (not direct or self.n[i]["role"] != "equipment") and self.through(i, came, x)
        for (i, forward, _), found in self._walk(start, conns, through, confirmed):
            if self.n[i]["role"] == "relief" and forward is not False and i not in ways: ways[i] = self._way(i, found)
        return ways

    def discharge(self, device, confirmed=False):
        """Best way out of a relief device: to an item, a boundary, or a pipe that leaves the drawing. A flare header or knockout
        drum is not the end: the way goes on from its outlet. `stops`: no outlet of the last header or drum is drawn."""
        def through(i, came, x):
            if self.n[i]["role"] == "relief": return came[1] is not False and x[1] is not False     # rupture disc ahead of a relief valve
            return self.n[i]["role"] != "equipment" and self.through(i, came, x)

        # Rank complete routes, expanding each collector at its cheapest arrival.
        serial, seen, stopped = itertools.count(), set(), None
        queue = [((0, 0, False), next(serial), device, None)]
        while queue:
            _, _, start, prefix = heapq.heappop(queue)
            if start in seen: continue
            if prefix and self.n[start]["kind"] not in COLLECTOR: return prefix
            seen.add(start)
            onward = False
            outlets = [x for x in self.adj[start] if x[1] is not False]
            for (i, forward, _), found in self._walk(start, outlets, through, confirmed):
                n = self.n[i]
                if forward is False or not (n["role"] in ("equipment", "boundary") or self.loose(i)): continue
                if confirmed and self.loose(i): continue
                if prefix and n["kind"] in MACHINE: continue  # liquid pump of a knockout drum
                onward = True
                if i in seen: continue
                way = self._way(i, found)
                way["ok"] = way["ok"] and not self.loose(i)
                if prefix:
                    way["valves"] = prefix["valves"] + way["valves"]
                    way["shut"] += prefix["shut"]
                    way["ok"] = prefix["ok"] and way["ok"]
                    way["state"] = max(prefix["state"], way["state"], key=RANK.get)
                cost = way["shut"], len(way["valves"]), not way["ok"]
                heapq.heappush(queue, (cost, next(serial), i, way))
            if prefix and not onward and stopped is None:
                stopped = {**prefix, "stops": True}
        return stopped or dict(NO_PATH)

    def isolation(self, start):
        """First manual valve on every branch from an item, plus the branches that reach something else with no manual valve."""
        valves, gaps, seen, q, ok = [], [], set(), collections.deque(self.adj[start]), True
        while q:
            i, _, e = q.popleft()
            ok = ok and e["ok"]
            if i == start or i in seen: continue
            seen.add(i)
            n = self.n[i]
            ok = ok and n["ok"]
            if n["role"] == "manual": valves.append(i)
            elif n["role"] in ("equipment", "boundary"): gaps.append(i)
            elif self.loose(i):
                gaps.append(i)
                ok = False
            elif n["role"] != "relief": q.extend(x for x in self.adj[i] if x[2] is not e)
        return valves, gaps, ok

    def shut_in(self, confirmed=False):
        """Piping that can be shut in with no relief device on it: [{walls: {(valve, neighbour inside)}, beside, inside, edges, ok}].
        beside: for each part of it, the (valve, check valve or machine, neighbour inside) at its ends.

        Every manual or powered valve counts as shut. A part is piping that hangs together without a valve, a check valve or a machine. Liquid
        leaves a part at an item that holds pressure by itself (a vessel, a boundary), at a line end we cannot see, through a check valve in its
        direction, and through a machine at rest. A relief device does not protect across a machine. confirmed: relief devices count only
        when they and their inlet line are confirmed readings."""
        n, parent, count = self.n, {}, collections.Counter()

        def find(x):
            while parent.setdefault(x, x) != x: parent[x] = x = parent[parent[x]]
            return x

        def port(i, e):
            """Where pipe e ends at item i: pipes with the same port are one space."""
            if n[i]["role"] == "pass": return i
            if n[i]["role"] == "equipment" and n[i]["kind"] not in VESSEL | MACHINE and e["service"] is not None: return i, e["service"]
            return i, id(e)

        pipes = [e for i in n for _, forward, e in self.adj[i] if e["a"] == i and forward is not False]
        pipes = list({id(e): e for e in pipes}.values())
        for e in pipes:
            for i in (e["a"], e["b"]):
                parent[find(port(i, e))] = find(id(e))
                count[port(i, e)] += 1
        parts = collections.defaultdict(lambda: {"walls": set(), "beside": set(), "inside": set(), "edges": [], "ok": True, "free": False, "relief": False, "out": set(), "machines": set(), "outlets": set()})
        for e in pipes:
            part = parts[find(id(e))]
            part["edges"].append(e)
            part["ok"] = part["ok"] and e["ok"]
            for i, j, into in ((e["a"], e["b"], True), (e["b"], e["a"], False)):           # into: the drawn flow runs from i into this part
                role_, kind, drawn = n[i]["role"], n[i]["kind"], e.get("dir", True)
                part["ok"] = part["ok"] and n[i]["ok"]
                if role_ in CLOSABLE | {"check"} or kind in MACHINE: part["beside"].add((i, j))
                if role_ in CLOSABLE: part["walls"].add((i, j))
                elif role_ == "check":
                    if into or not drawn: part["walls"].add((i, j))
                    if not into or not drawn: part["out"].add(i)
                    part["ok"] = part["ok"] and drawn
                elif role_ == "relief":
                    if into and drawn: part["outlets"].add(i)                              # nothing leaves backwards through its outlet
                    elif not confirmed or n[i]["ok"] and e["ok"]: part["relief"] = True
                elif kind in MACHINE:
                    part["machines"].add(i)
                    part["free"] = part["free"] or len(self.adj[i]) < 2                      # its other side is not drawn
                elif role_ == "pass" or role_ == "equipment" and kind not in VESSEL and e["service"] is not None:
                    if count[port(i, e)] < 2: part["free"] = True
                    elif role_ == "equipment": part["inside"].add(i)
                else: part["free"] = True
        beyond, around = collections.defaultdict(set), collections.defaultdict(set)
        for k, part in parts.items():
            for i in part["machines"]: around[i].add(k)
            for i, _ in part["walls"]:
                if n[i]["role"] == "check": beyond[i].add(k)
        for name, through in (("relief", ()), ("free", ("machines",))):
            todo, back = [k for k, part in parts.items() if part[name]], collections.defaultdict(set)
            for k, part in parts.items():
                for i in part["out"]:
                    for m in beyond[i] - {k}: back[m].add(k)
                for i in part["machines"] if through else ():
                    for m in around[i] - {k}: back[m].add(k)
            while todo:
                for k in back[todo.pop()]:
                    if not parts[k][name]:
                        parts[k][name] = True
                        todo.append(k)
        shut = {k for k, part in parts.items() if not part["relief"] and not part["free"]}
        joined, out = {k: k for k in shut}, {}

        def group(k):
            while joined[k] != k: k = joined[k]
            return k

        for k in shut:                                                                      # one finding for what a machine or a check valve joins
            for i in parts[k]["machines"] | parts[k]["out"]:
                for m in (around[i] | beyond[i]) & shut: joined[group(m)] = group(k)
        for k in parts:
            if k not in shut: continue
            g, part = out.setdefault(group(k), {"walls": set(), "beside": [], "inside": set(), "edges": [], "ok": True, "outlets": set(), "far": set(), "through": []}), parts[k]
            g["walls"] |= part["walls"]
            g["beside"].append(part["beside"])
            g["through"].append({(i, e["service"]) for i in part["inside"] for e in part["edges"] if i in (e["a"], e["b"])} | {(i, "outlet") for i in part["outlets"]})
            g["inside"] |= part["inside"] | part["machines"]
            g["edges"] += part["edges"]
            g["ok"] = g["ok"] and part["ok"]
            g["outlets"] |= part["outlets"]
            todo, met = [k], {k}                                                            # behind a machine: piping with a relief device, itself shut in by these
            while todo:
                m = todo.pop()
                if m not in shut: g["far"] |= {i for i, _ in parts[m]["walls"]}
                new = {x for i in parts[m]["machines"] | parts[m]["out"] for x in around[i] | beyond[i]} - met
                met |= new
                todo += new
        return list(out.values())

    def _regions(self):
        """For every item and each of its pipes: which equipment, boundaries and relief devices are the nearest beyond it, not going back
        over the item. Worked out once for the whole drawing: a header with hundreds of valves is otherwise walked again for each of them.
        Sets are kept as bits. A region is what hangs together without passing one of those ends; depth-first numbers show what an item cuts off."""
        self._ids = [i for i, n in self.n.items() if n["role"] in ENDS]
        self._bit = {i: 1 << k for k, i in enumerate(self._ids)}
        inner = {i: list(dict.fromkeys(x[0] for x in self.adj[i] if x[0] != i and x[0] not in self._bit)) for i in self.n if i not in self._bit}
        own = {i: self._union(self._bit.get(x[0], 0) for x in self.adj[i]) for i in inner}
        self._whole, self._beyond, num = {}, {}, {}
        for root in inner:
            if root in num: continue
            order, low, kids, stack = [root], {root: len(num)}, {root: []}, [(root, iter(inner[root]))]
            num[root] = len(num)
            while stack:
                i, rest = stack[-1]
                x = next(rest, None)
                if x is None:
                    stack.pop()
                    if stack: low[stack[-1][0]] = min(low[stack[-1][0]], low[i])
                elif x in num: low[i] = min(low[i], num[x])
                else:
                    num[x] = low[x] = len(num)
                    order.append(x)
                    kids[i].append(x)
                    kids[x] = []
                    stack.append((x, iter(inner[x])))
            below, above = {}, {root: 0}
            for i in reversed(order): below[i] = own[i] | self._union(below[c] for c in kids[i])
            for i in order:
                after = list(itertools.accumulate((below[c] for c in reversed(kids[i])), int.__or__, initial=0))[::-1]
                before = above[i] | own[i]
                for c, more in zip(kids[i], after[1:]):
                    above[c] = before | more
                    before |= below[c]
                cut = {c for c in kids[i] if i == root or low[c] >= num[i]}
                other, starts = above[i] | self._union(below[c] for c in kids[i] if c not in cut), [num[c] for c in kids[i]]
                for x in inner[i]:
                    c = kids[i][bisect.bisect_right(starts, num[x]) - 1] if num[x] > num[i] else None
                    self._beyond[i, x] = below[c] if c in cut else other
                self._whole[i] = below[root]

    @staticmethod
    def _union(masks):
        out = 0
        for m in masks: out |= m
        return out

    def _beside(self, i, x):
        """The ends beyond neighbour x of item i, as bits."""
        if x == i: return 0
        if x in self._bit: return self._bit[x]
        return self._beyond[i, x] if i not in self._bit else self._whole[x] & ~self._bit[i]

    def _named(self, mask):
        if mask not in self._names: self._names[mask] = tuple(sorted({self.name(self._ids[k]) for k, on in enumerate(reversed(bin(mask)[2:])) if on == "1"}))
        return self._names[mask]

    def ends(self, i):
        """What lies on each side: how an untagged valve is recognised in the other revision."""
        if i not in self._ends: self._ends[i] = tuple(sorted(self._named(self._beside(i, x[0])) for x in self.adj[i]))
        return self._ends[i]

    def links(self, i, conns=None): return set(self._named(self._union(self._beside(i, x[0]) for x in (self.adj[i] if conns is None else conns))))

    def name(self, i): return self.n[i]["tag"] or self.n[i]["kind"].replace("_", " ")

    def lines(self, i): return {x[2]["line"] for x in self.adj[i] if x[2].get("line")}

    def key(self, i):
        tag = self.paired_tags.get(i, self.n[i]["tag"])
        return ("tag", tag) if tag else (self.n[i]["kind"], self.ends(i))

    def untagged(self): return [i for i, n in self.n.items() if not n["tag"] and n["role"] in FITTINGS]


def _flat(key): return {x for side in key[1] for x in side}


def _between(key): return [", ".join(side) or "unnamed end" for side in key[1]]


def _alike(x, y):
    """How well two untagged valves match by place, 0 to 1; 0 when they are not the same valve. Each side is compared with its counterpart,
    so a valve moved to another branch differs."""
    if x[0] != y[0] or not _flat(x) or not _flat(y): return 0
    if len(x[1]) > 3 or len(y[1]) > 3:
        share = len(_flat(x) & _flat(y)) / len(_flat(x) | _flat(y))
        return share if share >= 0.5 else 0
    a, b = (list(k[1]) + [()] * (3 - len(k[1])) for k in (x, y))
    pairs = lambda order: [(set(p), set(q)) for p, q in zip(a, order) if p or q]
    share = max(sum(len(p & q) / len(p | q) for p, q in m) / len(m) for m in map(pairs, itertools.permutations(b)))
    if share > 0.5: return share
    redrawn = len(x[1]) == len(y[1]) and _flat(x) == _flat(y) and 1 in (len(set(x[1])), len(set(y[1])))          # tees of a bypass moved onto the nozzles
    cut = role(x[0]) == "relief" and len(x[1]) != len(y[1]) and set(map(frozenset, x[1])) & set(map(frozenset, y[1]))   # its outlet is gone, or drawn now: discharge says so
    return 0.5 if share == 0.5 and (redrawn or cut) else 0


def _match(old, new):
    """Multiset difference of valve keys, and {old key: new key} for untagged valves whose line only gained or lost a branch."""
    a, b = collections.Counter(old), collections.Counter(new)
    gone, came, moved = sorted((a - b).elements(), key=str), sorted((b - a).elements(), key=str), {}
    kinds, score = collections.defaultdict(list), {}
    for y in dict.fromkeys(came):
        if y[0] != "tag": kinds[y[0]].append(y)
    for x in dict.fromkeys(gone):
        for y in kinds.get(x[0], ()): score[x, y] = _alike(x, y)
    for x in list(gone):
        y = max((y for y in kinds.get(x[0], ()) if y in came and score[x, y] and moved.get(x, y) == y), key=lambda y: score[x, y], default=None)
        if y:
            gone.remove(x)
            came.remove(y)
            moved[x] = y
    return gone, came, moved


def _pair_repeated_tags(a, b):
    """A tag printed on several items: pair them by what they are joined to, and name the extra ones 'TAG (2)', 'TAG (3)'."""
    printed = set(a.tag) | set(b.tag)
    for t in sorted(set(a.same_tag) | set(b.same_tag)):
        old, new = list(a.same_tag.get(t, ())), list(b.same_tag.get(t, ()))
        if max(len(old), len(new)) < 2: continue
        rows, la, lb = [], {i: a.links(i) for i in old}, {j: b.links(j) for j in new}
        fit = lambda p: (a.n[p[0]]["kind"] == b.n[p[1]]["kind"], len(la[p[0]] & lb[p[1]]) - len(la[p[0]] ^ lb[p[1]]))
        for i, j in sorted(itertools.product(old, new), key=fit, reverse=True):
            if i in la and j in lb:
                del la[i], lb[j]
                rows.append((i, j))
        rows += [(i, None) for i in old if i in la] + [(None, j) for j in new if j in lb]
        names = itertools.chain([t], (x for x in ("%s (%d)" % (t, k) for k in itertools.count(2)) if x not in printed))
        for k, ((i, j), name) in enumerate(zip(rows, names), 1):
            for net, x in ((a, i), (b, j)):
                if x is not None:
                    net.tag[name] = x
                    net.paired_tags[x] = name
                elif k == 1: net.tag.pop(t, None)


class _Comparison:
    def __init__(self, ga, gb):
        self.a, self.b = Net(ga), Net(gb)
        self.multiple_devices = sum(n["role"] == "relief" for n in self.a.n.values()) > 1
        self.off = ga.get("off_pipe") or set(), gb.get("off_pipe") or set()
        self.out = {k: [] for k in ("relief", "discharge", "new_items", "trapped", "isolation", "structure", "not_checked")}
        self.out["warnings"] = {"old": self.a.warnings, "new": self.b.warnings}
        self.out["drawings"] = {"old": ga.get("drawings") or [], "new": gb.get("drawings") or []}
        for t in sorted(set(self.a.same_tag) | set(self.b.same_tag)):
            for net in (self.a, self.b):
                if len(net.same_tag.get(t, ())) > 1: net.warnings.append("tag '%s' is on %d items: they are told apart only by what they are joined to" % (t, len(net.same_tag[t])))
        sheets = [len(g.get("sheets") or ()) for g in (ga, gb)]      # by number: two readers may name the same sheet differently
        if all(sheets) and sheets[0] != sheets[1]:
            self.b.warnings.append("the old revision has %d sheet(s), the new one %d: everything on a sheet that is missing counts as changed" % tuple(sheets))
        _pair_repeated_tags(self.a, self.b)
        self._keys = {}
        self.tags()
        self.untagged()
        self.directions()
        self.line_numbers()
        self.items()
        self.devices()
        self.trapped()
        if not any(self.a.n[self.a.tag[x]]["role"] == "equipment" for x, _ in self.pairs): self.out["not_checked"].append({"tag": "", "why": "nothing_in_common"})

    # what changed on the drawing

    def change(self, what, in_old, in_new, **k):
        """in_old, in_new: node ids to point at in each drawing."""
        self.out["structure"].append({"change": what, **k, "marks": {"old": in_old, "new": in_new}})

    def tags(self):
        a, b = self.a, self.b
        gone, came = set(a.tag) - set(b.tag), set(b.tag) - set(a.tag)
        self.renamed = {}
        for x in sorted(gone):                                           # same kind, same neighbours: probably only renumbered
            i = a.tag[x]
            same = [y for y in sorted(came) if y not in self.renamed.values() and b.n[b.tag[y]]["kind"] == a.n[i]["kind"] and a.links(i) and b.links(b.tag[y]) == a.links(i)]
            if len(same) == 1:
                self.renamed[x] = same[0]
                self.change("renumbered?", [i], [b.tag[same[0]]], tag=x, new=same[0])
        beside = lambda net, t, off: net.n[net.tag[t]]["role"] == "pass" and t in off      # same instrument, read once in the pipe and once beside it
        self.gone = sorted(t for t in gone - set(self.renamed) if not beside(a, t, self.off[1]))
        self.came = sorted(t for t in came - set(self.renamed.values()) if not beside(b, t, self.off[0]))
        for x in self.gone: self.change("removed", [a.tag[x]], [], tag=x, kind=a.n[a.tag[x]]["kind"])
        for x in self.came: self.change("added", [], [b.tag[x]], tag=x, kind=b.n[b.tag[x]]["kind"], **({"drawn": "closed"} if "closed" in _position(b.n[b.tag[x]]) else {}))
        self.pairs = [(x, self.renamed.get(x, x)) for x in sorted(a.tag) if self.renamed.get(x, x) in b.tag]
        for x, y in self.pairs:
            i, j = a.tag[x], b.tag[y]
            m, n = a.n[i], b.n[j]
            if m["kind"] != n["kind"]: self.change("kind", [i], [j], tag=y, old=m["kind"], new=n["kind"])
            if _position(m) != _position(n): self.change("position", [i], [j], tag=y, old=_position(m), new=_position(n))
            la, lb = {self.renamed.get(t, t) for t in a.links(i)}, b.links(j)
            if la != lb and (m["role"] == "equipment" or not la & lb): self.change("connections", [i], [j], tag=y, lost=sorted(la - lb), gained=sorted(lb - la))

    def new_name(self, k):
        """Key of an untagged valve in the old drawing, written with the tags of the new one."""
        return k if k[0] == "tag" else (k[0], tuple(sorted(tuple(sorted(self.renamed.get(t, t) for t in side)) for side in k[1])))

    def old_key(self, i): return self.new_name(self.a.key(i))

    def untagged(self):
        a, b = self.a, self.b
        old, new = collections.defaultdict(list), collections.defaultdict(list)
        for i in a.untagged(): old[self.old_key(i)].append(i)
        for i in b.untagged(): new[b.key(i)].append(i)
        spread = lambda m: [k for k, ids in m.items() for _ in ids]
        self.valves_gone, self.valves_came, self.moved = _match(spread(old), spread(new))
        kept = collections.defaultdict(list)                        # old valves under the description they have in the new drawing
        for k, ids in old.items(): kept[self.moved.get(k, k)] += ids
        self.valves = kept, new
        for k in self.valves_gone: self.change("untagged valve removed", self.at(0, k), [], kind=k[0], line=self.line(0, k), between=_between(k))
        shut = lambda net, ids: sum(net.n[i]["closed"] for i in ids)
        drawn = lambda net, ids: collections.Counter(_position(net.n[i]) for i in ids)
        for k, n in collections.Counter(self.valves_came).items():
            more = shut(b, new[k]) - shut(a, kept.get(k, ()))
            for m in range(n):
                self.change("untagged valve added", [], self.at(1, k), kind=k[0], line=self.line(1, k), between=_between(k), **({"drawn": "closed"} if m < more else {}))
        for k, ids in kept.items():
            now = new.get(k, ())
            was, is_now = drawn(a, ids), drawn(b, now)
            if was - is_now and is_now - was:                       # more than the valves that came or went can explain
                old_new = [" / ".join(sorted(m)) for m in (was - is_now, is_now - was)]
                self.change("untagged valve position", list(ids), list(now), kind=k[0], line=sorted(set().union(*map(b.lines, now))), between=_between(k),
                            old=old_new[0], new=old_new[1])

    def same(self):
        """[(old ids, new ids)]: items recognised in both drawings, one by one by tag, untagged valves by their description."""
        return [([self.a.tag[x]], [self.b.tag[y]]) for x, y in self.pairs] + [(ids, self.valves[1][k]) for k, ids in self.valves[0].items() if self.valves[1].get(k)]

    def facing(self, side, i, ends):
        """Which of the two `ends` the drawn flow comes from: 1, -1, or 0 when the drawing does not tell."""
        net = (self.a, self.b)[side]
        if any(x[1] is None for x in net.adj[i]): return 0
        name = (lambda t: t) if side else (lambda t: self.renamed.get(t, t))
        into, out = ({name(t) for t in net.links(i, [x for x in net.adj[i] if x[1] is way])} for way in (False, True))
        fit = lambda p, q: len(p & into) + len(q & out) - len(p & out) - len(q & into)
        d = fit(*map(set, ends))
        return (d > 0) - (d < 0)

    def directions(self):
        """A check valve or relief device that now points the other way. Not seen when both its sides lead to the same places."""
        for ids, now in self.same():
            roles = {self.a.n[i]["role"] for i in ids} | {self.b.n[j]["role"] for j in now}
            ends = self.b.ends(now[0])
            if len(roles) > 1 or not roles <= {"check", "relief"} or len(ends) != 2: continue
            was, is_now = ([self.facing(s, i, ends) for i in xs] for s, xs in ((0, ids), (1, now)))
            if any(was.count(d) > is_now.count(d) and is_now.count(-d) > was.count(-d) for d in (1, -1)):
                n = self.b.n[now[0]]
                self.change("turned around", list(ids), list(now), **({"tag": n["tag"]} if n["tag"] else {"kind": n["kind"], "line": sorted(set().union(*map(self.b.lines, now))), "between": [", ".join(e) or "unnamed end" for e in ends]}))

    def line_numbers(self):
        """Items that kept their place while the line number beside them changed: often the only sign of a new pipe size. One row per change."""
        plain = lambda net, ids: {"".join(x.split()).upper(): x for i in ids for x in net.lines(i)}
        rows, found = [], {}
        for ids, now in self.same():
            old, new = plain(self.a, ids), plain(self.b, now)
            lost, gained = set(old) - set(new), set(new) - set(old)
            if lost and gained: rows.append((lost, gained, ids, now, old, new))
        for lost, gained, ids, now, old, new in sorted(rows, key=lambda x: (len(x[0]) + len(x[1]), sorted(x[0]), sorted(x[1]))):     # the plain ones first: they explain the others
            known = [k for k in found if set(k[0]) <= lost and set(k[1]) <= gained]
            rest = [m - {x for k in known for x in k[side]} for side, m in enumerate((lost, gained))]
            if all(rest): known.append(tuple(tuple(sorted(m)) for m in rest))
            for k in known:
                row = found.setdefault(k, {"old": [old[x] for x in k[0] if x in old], "new": [new[x] for x in k[1] if x in new], "ids": ([], [])})
                row["ids"][0].extend(ids)
                row["ids"][1].extend(now)
        for k, row in sorted(found.items()):
            at = [label(self.b, j) for j in row["ids"][1]]
            relief = [label(self.b, j) for j in row["ids"][1] if self.b.n[j]["role"] == "relief"]
            self.change("line number", *map(_unique, row["ids"]), old=row["old"], new=row["new"], at=_unique(at), **({"relief_device": _unique(relief)} if relief else {}))

    def line(self, side, k):
        """Line numbers where a valve with this description sits. Several can share one: name the line that differs, if one does."""
        mine, other = ({x for i in self.valves[s].get(k, ()) for x in (self.a, self.b)[s].lines(i)} for s in (side, 1 - side))
        return sorted(mine - other or mine)

    def at(self, side, k):
        """Node ids behind a valve description, narrowed by line number when one is known."""
        net = (self.a, self.b)[side]
        if k[0] == "tag": return [i for i in (net.tag.get(k[1]),) if i is not None]
        ids, on = self.valves[side].get(k, []), set(self.line(side, k))
        return [i for i in ids if net.lines(i) & on] or list(ids)

    # what the change does

    def device_key(self, side, i):
        """How an item is recognised in the new drawing."""
        if side: return self.b.key(i)
        if i not in self._keys: self._keys[i] = self._device_key(i)
        return self._keys[i]

    def _device_key(self, i):
        k = self.a.key(i)
        if k[0] == "tag": return "tag", self.renamed.get(k[1], k[1])
        k = self.new_name(k)
        return self.moved.get(k, k)

    def side_pairs(self, i, j, sa, sb):
        """Match the pressure sides of an item. A side that was renamed, split or merged is compared with those that lead to the same places;
        one that is gone is compared with nothing."""
        both, lost, extra = sorted(set(sa) & set(sb)), sorted(set(sa) - set(sb)), sorted(set(sb) - set(sa))
        pairs = [(s, s) for s in both]
        for s in lost:
            to = {self.renamed.get(x, x) for x in self.a.links(i, sa[s])}
            pairs += [(s, t) for t in extra if len(lost) == len(extra) == 1 or to & self.b.links(j, sb[t])] or [(s, None)]
        return pairs

    def items(self):
        a, b = self.a, self.b
        for x, y in self.pairs:
            i, j = a.tag[x], b.tag[y]
            if a.n[i]["role"] != "equipment" or b.n[j]["role"] != "equipment": continue
            sa, sb = a.sides(i), b.sides(j)
            if not sa and a.n[i]["kind"] in VESSEL: sa = {"": []}
            why = a.unclear_sides(i) or b.unclear_sides(j)
            if why: self.out["not_checked"].append({"tag": y, "why": why})
            for s, t in self.side_pairs(i, j, sa, sb): self.relief(y, i, j, s, t, sa[s], None if t is None else sb[t])
            self.isolation(y, i, j)
        for y in self.came:
            j = b.tag[y]
            if b.n[j]["role"] != "equipment": continue
            for s, conns in sorted((b.sides(j) or {"": []}).items()):
                q = b.relief(j, conns)
                if b.n[j]["kind"] in MACHINE and s == "suction": continue
                doubt = self.doubt(y, "unconfirmed_path", None, q, None, lambda: b.relief(j, conns, True))
                if doubt or q["state"] != "open":
                    self.out["new_items"].append({"tag": y, "kind": b.n[j]["kind"], "side": s, "new": q["state"], "valves": [label(b, v) for v in q["valves"]], "new_device": label(b, q["device"]),
                                                  "if_unconfirmed_is_wrong": doubt, "sure": b.n[j]["ok"] and q["ok"], "marks": {"old": [], "new": _marks(j, q)}})
        self.out["relief"].sort(key=lambda r: (r["far"], not r["worse"], -RANK[r["new"]], r["tag"], r["side"]))
        self.out["isolation"].sort(key=lambda r: (not r["worse"], r["tag"]))

    def relief(self, tag, i, j, s, t, old, new):
        a, b = self.a, self.b
        p, q = a.relief(i, old), b.relief(j, new) if new else dict(NO_PATH)
        d = RANK[q["state"]] - RANK[p["state"]]
        size = lambda w: (w["shut"], len(w["valves"]))
        more = (size(q) > size(p)) - (size(q) < size(p))
        # every device this item reaches directly, not only the best one: losing a spare is a finding too
        others, near = [], [collections.defaultdict(list), collections.defaultdict(list)]
        for side, net, start, conns in ((0, a, i, old), (1, b, j, new or [])):
            for dev, way in net.near(start, conns).items(): near[side][self.device_key(side, dev)].append(way)
        certain = a.n[i]["ok"] and b.n[j]["ok"] and p["ok"] and q["ok"]
        for k, ways in near[0].items():
            rank = lambda w: (RANK[w["state"]], w["shut"])
            for w, v in itertools.zip_longest(sorted(ways, key=rank), sorted(near[1].get(k, ()), key=rank)[:len(ways)], fillvalue=NO_PATH):
                if rank(v) > rank(w) and not (d > 0 and w["device"] == p["device"]):
                    certain = certain and w["ok"] and v["ok"]
                    others.append({"device": label(a, w["device"]), "old": w["state"], "new": v["state"], "valves": [label(b, x) for x in v["valves"]],
                                   "marks": ([w["device"]], v["valves"] + [x for x in [v["device"]] if x])})
        # A spare can also be reached through a vessel or a named exchanger side.
        if self.multiple_devices and p["device"] is not None:
            before = a.near(i, old, direct=False)
            if len(before) > 1 and len(before) > sum(map(len, near[0].values())):
                remaining = collections.Counter(b.key(dev) for dev in b.near(j, new or [], direct=False))
                for dev, way in before.items():
                    key = self.device_key(0, dev)
                    remaining[key] -= 1
                    if remaining[key] >= 0 or key in near[0] or (d > 0 and dev == p["device"]): continue
                    certain = certain and way["ok"]
                    others.append({"device": label(a, dev), "old": way["state"], "new": "none", "valves": [],
                                   "indirect": True, "marks": ([dev], [])})
        # a way that holds only if an unconfirmed reading is right must not hide a confirmed valve: first the best way, then the other devices
        doubt = self.doubt(tag, "unconfirmed_path", p, q, lambda: a.relief(i, old, True), lambda: b.relief(j, new, True)) if new and (d <= 0 or q["state"] == "blockable") else None
        if new and not doubt and any(not w["ok"] for ways in near[1].values() for w in ways):
            sure = [collections.defaultdict(list), collections.defaultdict(list)]
            for side, net, start, conns in ((0, a, i, old), (1, b, j, new)):
                for dev, way in net.near(start, conns, True).items(): sure[side][self.device_key(side, dev)].append(way)
            for k in sorted(set(sure[1]) & set(near[0]), key=str):
                w, v, read = (min(ways or [NO_PATH], key=lambda w: RANK[w["state"]]) for ways in (sure[0].get(k), sure[1][k], near[1][k]))
                dev = near[0][k][0]["device"]
                if RANK[v["state"]] > max(RANK[w["state"]], RANK[read["state"]]) and label(a, dev) not in [o["device"] for o in others]:
                    others.append({"device": label(a, dev), "old": w["state"], "new": v["state"], "valves": [label(b, x) for x in v["valves"]], "confirmed_only": True,
                                   "marks": ([dev], v["valves"] + [v["device"]])})
        if not (d or more or others or doubt): return
        also = b.also_closed(j, new, q) if new else []
        far = min(len(w["valves"]) if w["device"] else 99 for w in (p, q)) > FAR and not others and not doubt and not (d > 0 and q["state"] == "closed")
        self.out["relief"].append({
            "tag": tag, "side": t or s, "worse": d > 0 or (d == 0 and more > 0) or bool(others or doubt), "old": p["state"], "new": q["state"],
            "old_device": label(a, p["device"]), "new_device": label(b, q["device"]), "same_device": None in (p["device"], q["device"]) or self.device_key(0, p["device"]) == self.device_key(1, q["device"]),
            "valves": [label(b, v) for v in q["valves"]], "also_closed": [label(b, v) for v in also], "others": [{k: v for k, v in o.items() if k != "marks"} for o in others], "if_unconfirmed_is_wrong": doubt,
            "side_gone": new is None, "far": far, "sure": certain,
            "marks": {"old": _unique(_marks(i, p) + [x for o in others for x in o["marks"][0]]), "new": _unique(_marks(j, q) + also + [x for o in others for x in o["marks"][1]])}})

    def doubt(self, tag, why, p, q, old, new):
        """The way in the new drawing (q) counts on an unconfirmed reading. State of the best confirmed way if that got worse, else None.
        p is None for an item that is new: it should have an open way."""
        if q["ok"]: return None
        was, now = "open" if p is None else p["state"] if p["ok"] else old()["state"], new()["state"]
        if RANK[now] <= max(RANK[was], RANK[q["state"]]): return None
        if now != "none": return now
        x = {"tag": tag, "why": why}
        if x not in self.out["not_checked"] and (p is not None or q["state"] == "open"): self.out["not_checked"].append(x)

    def isolation(self, tag, i, j):
        a, b = self.a, self.b
        (va, ga, oa), (vb, gb, ob) = a.isolation(i), b.isolation(j)
        ka, kb = [self.device_key(0, v) for v in va], [b.key(v) for v in vb]
        drop, add, _ = _match(ka, kb)
        old, new = collections.Counter(self.renamed.get(a.name(v), a.name(v)) for v in ga), collections.Counter(map(b.name, gb))
        opened, closed = sorted((new - old).elements()), sorted((old - new).elements())
        # the valve that came or went looks the same as a first valve here: which one is first now?
        again = not (drop or add) and (any(k in ka for k in self.valves_gone) or any(k in kb for k in self.valves_came))
        blinds = lambda net, ids, keys: {k: v for v, k in zip(ids, keys) if net.n[v]["kind"] in BLIND}
        was, now = blinds(a, va, ka), blinds(b, vb, kb)
        swapped = [k for k in was if k[0] == "tag" and k[1] in b.tag
                   and b.n[b.tag[k[1]]]["role"] in CLOSABLE and b.n[b.tag[k[1]]]["kind"] not in BLIND]
        # A powered replacement is never in the list of first manual valves.
        replacements = [b.tag[k[1]] for k in swapped]
        lost_places = {k[1] for k in drop if k in was and k[0] != "tag"}
        if lost_places:
            replacements.extend(v for k in self.valves_came if k[1] in lost_places
                                for v in self.at(1, k) if b.n[v]["role"] == "powered")
        weaker = bool(replacements) or bool(drop and add) and len(now) < len(was)
        if not (drop or add or opened or closed or again or weaker): return
        self.out["isolation"].append({
            "tag": tag, "drop": [text(k, self.line(0, k)) for k in drop], "add": [text(k, self.line(1, k)) for k in add], "open_new": opened, "open_gone": closed,
            "recheck": bool(again) and not opened and not closed, "blind_lost": weaker, "worse": bool(opened) or weaker, "sure": oa and ob and a.n[i]["ok"] and b.n[j]["ok"],
            "marks": {"old": _unique([i] + [v for k in drop + swapped for v in self.at(0, k) if v in va] + [v for v in ga if self.renamed.get(a.name(v), a.name(v)) in closed]),
                      "new": _unique([j] + [v for k in add for v in self.at(1, k) if v in vb] + replacements + [v for v in gb if b.name(v) in opened])}})

    def devices(self):
        a, b = self.a, self.b
        old, new = collections.defaultdict(list), collections.defaultdict(list)
        for side, net, m in ((0, a, old), (1, b, new)):
            for i, n in net.n.items():
                if n["role"] == "relief": m[self.device_key(side, i)].append((i, net.discharge(i)))
        rank = lambda w: (RANK[w[1]["state"]], w[1]["shut"], len(w[1]["valves"]))
        for k in sorted(new, key=str):
            was, now = sorted(old.get(k, ()), key=rank), sorted(new[k], key=rank)
            for (i, p), (j, q) in zip(was, now):
                if q.get("stops") and not p.get("stops"): q = {**NO_PATH, "ok": q["ok"]}        # the way on from the header or drum is gone
                if p.get("stops") and not q.get("stops"): p = {**NO_PATH, "ok": p["ok"]}
                doubt = self.doubt(text(k, sorted(b.lines(j))), "unconfirmed_out", p, q, lambda: a.discharge(i, True), lambda: b.discharge(j, True))
                if doubt or rank((i, p)) != rank((j, q)): self.out["discharge"].append(self.way_out(k, p, q, i, j, doubt))
            for j, q in now[len(was):]:
                doubt = self.doubt(text(k, sorted(b.lines(j))), "unconfirmed_out", None, q, None, lambda: b.discharge(j, True))
                if doubt or q["state"] in ("blockable", "closed"): self.out["discharge"].append(self.way_out(k, None, q, None, j, doubt))
        self.out["discharge"].sort(key=lambda r: (not r["worse"], r["tag"]))

    def trapped(self):
        """Piping that can be shut in now and could not before."""
        b, order = self.b, {i: k for k, i in enumerate(self.b.n)}
        said = {(x["tag"], x.get("side") or "") for k in ("relief", "new_items") for x in self.out[k] if x.get("worse", True) and not x.get("far")}
        outlets = {x["marks"]["new"][0] for x in self.out["discharge"] if x["worse"]}
        found, seen = self._newly_shut_in(False), set()
        rows = []
        for g in found:                                                                     # around one control valve there are several: say them together
            if any(b.n[i]["kind"] not in MACHINE and (b.n[i]["tag"], e["service"] or "") in said for i in g["inside"] for e in g["edges"] if i in (e["a"], e["b"])): continue     # its relief finding says so already
            if g["outlets"] & outlets: continue                                             # so does the finding on the way out of the relief device
            valves = {i for i, _ in g["walls"]}
            row = {"valves": valves, "inside": set(g["inside"]), "edges": list(g["edges"]), "ok": g["ok"], "far": set(g["far"])}
            for r in [r for r in rows if r["valves"] & valves]:
                rows.remove(r)
                row = {"valves": row["valves"] | r["valves"], "inside": row["inside"] | r["inside"], "edges": r["edges"] + row["edges"], "ok": row["ok"] and r["ok"], "far": row["far"] | r["far"]}
            rows.append(row)
        for r in rows:
            valves, inside = sorted(r["valves"] | r["far"], key=order.get), sorted(r["inside"], key=order.get)
            keys = {b.key(i) for i in valves}
            self.out["trapped"].append({"valves": [label(b, i) for i in valves], "one_way": [label(b, i) for i in valves if b.n[i]["role"] == "check"], "around": [b.name(i) for i in inside],
                                        "lines": sorted({e["line"] for e in r["edges"] if e.get("line")}), "sure": r["ok"],
                                        "marks": {"old": _unique(i for i, n in self.a.n.items() if n["role"] in CLOSABLE | {"check"} and self.device_key(0, i) in keys), "new": valves + inside}})
        for g in found: seen |= {id(e) for e in g["edges"]}
        for g in self._newly_shut_in(True):                                                 # only an unconfirmed relief device or line keeps these off the list
            if not seen & {id(e) for e in g["edges"]}: self.out["not_checked"].append({"tag": " + ".join(label(b, i) for i in sorted({i for i, _ in g["walls"]}, key=order.get)), "why": "trapped_unsure"})

    def _newly_shut_in(self, confirmed):
        """Known from the old drawing: valve by valve, on the same side of the valve."""
        a, b = self.a, self.b
        old, new = a.shut_in(confirmed), b.shut_in(confirmed)
        side = lambda net, w, name=lambda t: t: frozenset(name(t) for t in net._named(net._beside(*w)))
        was, times, places = collections.Counter(), collections.Counter(), collections.defaultdict(list)
        shut = {w for g in old for part in g["beside"] for w in part}
        for g in old:
            was[frozenset(collections.Counter(self.device_key(0, i) for i, _ in g["walls"]).items())] += 1
            times.update(self.device_key(0, i) for part in g["beside"] for i, _ in part)
        for i, n in a.n.items():
            if n["role"] not in CLOSABLE | {"check"} and n["kind"] not in MACHINE: continue
            for x in a.adj[i]: places[self.device_key(0, i)].append((side(a, (i, x[0]), lambda t: self.renamed.get(t, t)), (i, x[0])))
        held = lambda net, g, key: {(key(i), None if net.n[i]["kind"] in MACHINE else e["service"]) for i in g["inside"] for e in g["edges"] if i in (e["a"], e["b"])}
        inside = {x for g in old for x in held(a, g, lambda i: self.device_key(0, i))}
        inside |= {(self.device_key(0, i), "outlet") for g in old for i in g["outlets"]}
        there = {(self.device_key(0, i), None if n["kind"] in MACHINE else x[2]["service"]) for i, n in a.n.items() if n["role"] == "equipment" for x in a.adj[i]}
        now = collections.Counter(b.key(i) for g in new for part in g["beside"] for i, _ in part)

        def known(w):
            """None: the valve or machine is new. True: this side of it could be shut in before."""
            k, s = b.key(w[0]), side(b, w)
            if k not in places: return None
            fit = lambda p: len(p[0] & s) / len(p[0] | s) if p[0] | s else 1
            best = max(map(fit, places[k]))
            before = {p[1] in shut for p in places[k] if fit(p) == best}
            return before.pop() if len(before) == 1 else times[k] >= now[k]                 # both sides lead to the same places: count

        found = []
        for g in sorted(new, key=lambda g: sorted(str(b.key(i)) for i, _ in g["walls"])):
            same = frozenset(collections.Counter(b.key(i) for i, _ in g["walls"]).items())
            before = [[k for k in map(known, part) if k is not None] for part in g["beside"]]
            if (held(b, g, b.key) & there) - inside:                                        # an exchanger or a machine that was not shut in before
                was[same] -= bool(was[same])
                found.append(g)
                continue
            if was[same]:
                was[same] -= 1
                if not any(part and not any(part) for part in before): continue      # the same valves, but on a side that was open before
            if all((part or through) and all(part) and all((b.key(i), s) in inside for i, s in through) for part, through in zip(before, g["through"])): continue     # a part of what could be shut in before
            if len({i for i, _ in g["walls"]}) < 2 and not any(b.n[i]["kind"] in MACHINE for i in g["inside"]): continue     # a loop on one valve
            found.append(g)
        return found

    def way_out(self, k, p, q, i, j, doubt=None):
        rank = lambda w: (RANK[w["state"]], w["shut"], len(w["valves"]))
        serves = sorted({self.b.name(e) for e, n in self.b.n.items() if n["role"] == "equipment" and j in self.b.near(e, self.b.adj[e])})
        return {"tag": text(k, sorted(self.b.lines(j))), "serves": serves, "worse": bool(doubt) and (p is not None or doubt == "closed") or q["state"] == "closed" and (p is None or p["state"] == "none") or p is not None and rank(q) > rank(p),
                "old": p and p["state"], "new": q["state"], "if_unconfirmed_is_wrong": doubt, "valves": [label(self.b, v) for v in q["valves"]],
                "sure": self.b.n[j]["ok"] and q["ok"] and (p is None or self.a.n[i]["ok"] and p["ok"]), "marks": {"old": [i, *p["valves"]] if p else [], "new": [j, *q["valves"]]}}


def _unique(xs): return list(dict.fromkeys(xs))


def _marks(i, way): return [i, *way["valves"], *([way["device"]] if way["device"] else [])]


def _position(n):
    if n["role"] not in CLOSABLE: return "open"         # a relief valve drawn normally closed is as it should be
    return ("locked " if n.get("locked") else "") + ("closed" if n["closed"] else "open")


def compare(old, new): return _Comparison(old, new).out


def text(k, lines=()):
    if k[0] == "tag": return k[1]
    return "untagged %s%s [%s]" % (k[0].replace("_", " "), " on line " + " / ".join(lines) if lines else "", " | ".join(_between(k)))


def label(net, i): return None if i is None else text(net.key(i), sorted(net.lines(i)))
