"""COI material accounting and evidence-based inspection suggestions."""
from collections import defaultdict
from dataclasses import dataclass
from statistics import mean
from typing import Optional

FLOWS = (
    "produced producedByBuildings producedByMining producedByRecycling "
    "producedByResearch producedBySettlements producedByImport producedByDeconstruction "
    "consumed consumedByConstruction consumedByMaintenance consumedBySettlements "
    "consumedByResearch consumedByFarms consumedByExport consumedAsFuel dumped"
).split()


@dataclass(frozen=True)
class ServiceUse:
    recent: tuple[Optional[float], ...]
    idle_months: int
    active_months: int
    known_months: int
    window_months: int
    intermittent: bool

    @property
    def classification(self):
        if self.idle_months < 3:
            return None
        if self.active_months >= 6:
            return "Established interruption"
        if self.active_months >= 3:
            return "Possible interruption"
        if self.intermittent and self.known_months == 12:
            return "Intermittent demand"
        return "Limited history"

    def describe(self, service, name):
        detail = (f"{self.active_months} of {self.known_months} known prior months showed use"
                  if self.known_months else "no prior usage data available")
        missing = self.window_months - self.known_months
        if missing:
            detail += f" ({missing} missing)"
        return (f"{self.classification} | {service} use of {name} absent for at least "
                f"{self.idle_months} completed months. {detail.capitalize()}.")


def recent_completed(series, count=3):
    """Right-align completed months and exclude the unfinished final sample."""
    return ((None,) * count + tuple((series or [])[-count - 1:-1]))[-count:]


def service_use(series):
    """Count observed inactivity before taking a separate pre-gap baseline."""
    closed = (series or [])[:-1]
    recent = recent_completed(series)
    start = len(closed)
    while start and closed[start - 1] == 0:
        start -= 1
    baseline = closed[max(0, start - 12):start]
    known = [n for n in baseline if n is not None]
    active = sum(n > 0 for n in known)
    # Require observed use, an idle spell, then renewed use without missing samples.
    intermittent = False
    seen_use = seen_idle = False
    for n in baseline:
        if n is None:
            seen_use = seen_idle = False
        elif n > 0:
            intermittent |= seen_idle
            seen_use = True
        elif seen_use:
            seen_idle = True
    return ServiceUse(recent, len(closed) - start, active, len(known), len(baseline), intermittent)


def day_number(date):
    year, month, day = map(int, date.split("-"))
    return (year * 12 + month - 1) * 30 + day - 1


def balances(d, product):
    """Completed months only. Monthly levels are peaks, never closing balances."""
    daily = d["history_daily"]
    monthly = d["history_monthly"]
    h = monthly["products"][product]
    if "dumped" not in h or not daily.get("start") or not monthly.get("start"):
        return []
    q = daily["products"][product]["quantity"][:-1]
    start = day_number(monthly["start"]) - day_number(daily["start"])
    result = []
    for i, (made, used, dumped) in enumerate(zip(
            h["produced"][:-1], h["consumed"][:-1], h["dumped"][:-1])):
        before = start + i * 30 - 1
        end = before + 30
        if 0 <= before and end < len(q):
            actual = q[end] - q[before]
            result.append((actual, made - used - dumped, actual - made + used + dumped))
    return result


class Processes:
    """Observed links by recipe/machine or entity type, never by building instance."""
    def __init__(self, d):
        self.links = defaultdict(lambda: {"produced": set(), "consumed": set()})
        self.by_product = defaultdict(set)
        self.activity = defaultdict(int)
        self.names = {}
        for period in ("sources_lifetime", "sources_year", "sources", "sources_current"):
            source = d.get(period, {})
            self.names.update(source.get("names", {}))
            for product, sides in source.get("products", {}).items():
                for side, group in sides.items():
                    for row in group["rows"]:
                        key = (row.get("recipe"), row.get("machine"), row.get("entity"))
                        if not any(key) or row["quantity"] <= 0:
                            continue
                        self.by_product[product].add(key)
                        self.links[key][side].add(product)
                        self.activity[period, key, side, product] += row["quantity"]

    def label(self, key):
        return " / ".join(self.names.get(x, x) for x in key if x)

    def producing(self, product):
        return sorted((k for k in self.by_product[product]
                       if product in self.links[k]["produced"]), key=str)

    def describe(self, product, names):
        for key in self.producing(product):
            if not key[0]:
                yield f"{self.label(key)} | attributed output {names.get(product, product)}"
                continue
            sides = self.links[key]
            def labels(side):
                return ", ".join(sorted(names.get(i, i) for i in sides[side])) or "?"
            yield f"{self.label(key)} | {labels('consumed')} -> {labels('produced')}"


def net_flows(produced, consumed, dumped):
    return [made - used - loss for made, used, loss in zip(produced, consumed, dumped)]


def recent_rate(completed):
    window = completed[-3:]
    return mean(window) if window and None not in window else None


def coverage_months(quantity, draw):
    if quantity is not None and draw is not None and draw > 0:
        return quantity / draw


def enrich(d, product, q, p, c):
    h = d["history_monthly"]["products"][product]
    dumped = h.get("dumped", [])[:-1]
    net = net_flows(p, c, dumped)
    events = [i for i, n in enumerate(p) if n]
    gaps = [b - a for a, b in zip(events, events[1:])]
    intermittent = len(events) >= 2 and len(events) <= len(p) / 2 and max(gaps) > 1
    return dict(
        gross=coverage_months(q, recent_rate(c)),
        dump=dumped, net=net, balance=balances(d, product),
        events=events, gaps=gaps, intermittent=intermittent,
        history=h, stored_days=d["history_daily"]["products"][product].get("stored", [])[:-1][-30:]
    )


def at_capacity(r):
    s = r["s"]
    return s["storageCapacity"] > 0 and s["stored"] >= s["storageCapacity"]


def pressure(r):
    """Require accumulation or loss of disposal in addition to a shared link."""
    if r["s"]["stored"] > r["q"]:
        return False
    growing = r["change"] is not None and r["change"] > 0
    stopped = bool(r["dump"]) and r["dump"][-1] == 0 and any(r["dump"][:-1])
    return growing and (at_capacity(r) or stopped)


def diagnostics(rows, graph, full=False, *, findings_only=False, keyed=False):
    index = {r["id"]: r for r in rows}
    issues = []
    systems = defaultdict(list)
    seen = set()

    quantity, duration, flows = (("total", "months", "made/used") if findings_only
                                 else ("qty", "mo", "made/use"))

    def add(rule, priority, message):
        if keyed:
            message = ((i, rule), message)
        issues.append((priority, message))

    for r in rows:
        i, name, s = r["id"], r["name"], r["s"]
        q, p, c = r["q"], r["p"], r["c"]
        h = r["history"]
        last = p[-1] if p else 0
        use = c[-1] if c else 0
        falling = r["change"] is not None and r["change"] < 0
        if s["stored"] > q:
            add("stored", 2, f"Observed | {name} stored {s['stored']} exceeds {quantity} {q}. Check storage accounting.")
        elif at_capacity(r) and falling:
            add("capacity", 4, f"Observed | {name} at reported capacity while {quantity} fell {abs(r['change'])}.")
        if r["dump"] and (r["dump"][-1] or (r["residue"] and last and not i.startswith("Product_Virtual_"))):
            systems["Disposal made/dumped"].append(f"{name} {last}/{r['dump'][-1]}")
            if last > use + r["dump"][-1] and r["change"] and r["change"] > 0:
                add("disposal", 2, f"Calculated | {name} accumulating. Made {last}, dumped {r['dump'][-1]}. Check removal.")
        if r["residue"]:
            continue

        critical = False
        for field, label in (("consumedByMaintenance", "Maintenance"),
                             ("consumedBySettlements", "Settlement"),
                             ("consumedAsFuel", "Fuel")):
            if field in s and any(s[field]):
                critical = True
                systems[label + " qty/use"].append(f"{name} {q}/{s[field][1]}")
            usage = service_use(h.get(field))
            if usage.classification and (usage.active_months or any(s.get(field) or [])):
                priority = 2 if usage.active_months >= 6 else 3 if usage.active_months >= 3 else 4
                add(field, priority, usage.describe(label, name) + " Check demand and delivery.")
        if i == "Product_Water" and "consumedByFarms" in s:
            farm = sum(n for (period, key, side, item), n in graph.activity.items()
                       if period == "sources" and side == "produced" and item == i
                       and (key[2] or "").startswith("Farm"))
            systems["Water"].append(f"qty {q}, farm-attributed made/use {farm}/{s['consumedByFarms'][1]}")
            critical = True
        farm_crop = any((key[2] or "").startswith("Farm") for key in graph.producing(i))
        if farm_crop and i != "Product_Water" and q and any(p[-12:]) and not any(c[-12:]):
            add("crop", 3, f"Observed | {name} {quantity} {q}, no use in {min(12,len(c))} months. Check crop destination.")
        demand = any(c[-3:]) or s["consumed"][0] or (critical and any(c[-12:]))
        low_reserve = r["gross"] is not None and r["gross"] <= 3 and (falling or use > last)
        if not q and demand:
            add("zero", 0, f"Observed | {name} at zero with recent use. Check supply.")
        elif low_reserve:
            add("reserve", 1 if critical else 2, f"Calculated | {name} {quantity} {q}, {r['gross']:.1f} {duration} without supply.")
        if "hit zero, recovered" in r["flags"]:
            add("recovered", 2, f"Observed | {name} recovered after reaching zero.")
        elif (q and r["cover"] is not None and r["cover"] < 12 and not r["intermittent"]
              and not low_reserve):
            add("draw", 3, f"Calculated | {name} {r['cover']:.1f} {duration} at recent net draw.")
        if r["intermittent"] and demand and sum(p[-12:]) < sum(c[-12:]):
            add("intermittent", 1 if critical else 3, f"Calculated | {name} intermittent, {min(12,len(p))} {duration} {flows} "
                f"{sum(p[-12:])}/{sum(c[-12:])}. Check next replenishment.")
        if (len(p) >= 3 and not r["intermittent"] and use > last and falling
                and use > max(p) and any(p)):
            add("peak", 2, f"Calculated | {name} use {use} above observed peak {max(p)}. Check sustained demand.")
        if not demand or len(p) < 3 or r["intermittent"] or last >= mean(p[-3:-1]) or use <= last:
            continue
        candidates = graph.producing(i)
        def constrained(key):
            return any(j in index and pressure(index[j]) for j in graph.links[key]["produced"] - {i})
        for key in sorted(candidates, key=constrained, reverse=True):
            if not key[0]:
                continue
            sides = graph.links[key]
            blocked = sorted(index[j]["name"] for j in sides["produced"] - {i}
                             if j in index and pressure(index[j]))
            inputs = [index[j] for j in sorted(sides["consumed"]) if j in index]
            if blocked:
                if key not in seen:
                    add(("blocked", key), 1, f"Possible | {name} output down. Check {graph.label(key)} for backpressure "
                        f"from accumulating {', '.join(blocked)}.")
                    seen.add(key)
                break
            elif inputs and (graph.activity.get(("sources", key, "produced", i))
                             or (not last and len(candidates) == 1)):
                empty = [a["name"] for a in inputs if not a["q"]]
                check = "check depleted inputs " + ", ".join(empty) if empty else (
                    "observed inputs in stock. Check delivery, pauses and output clearance")
                add(("inputs", key), 2 if empty else 3, f"Possible | {name} made {last}, used {use}, peak {max(p)}. "
                    f"{key[1] or key[0]} - {check}.")
                break
    issues.sort(key=lambda item: item[0])
    if findings_only:
        return [message for _, message in issues]
    limit = len(issues) if full else 8
    lines = [msg for _, msg in issues[:limit]] or ["No priority exceptions detected."]
    if len(issues) > limit:
        lines.append(f"{len(issues)-limit} more in Full.")
    lines.extend(f"{label} | " + ", ".join(items) for label, items in sorted(systems.items()))
    checks = [r for r in rows if r["balance"] and not r["id"].startswith("Product_Virtual_")]
    if checks:
        gaps = [f"{r['name']} {r['balance'][-1][2]:+g}" for r in checks if r["balance"][-1][2]]
        lines.append(f"Calculated | Last month reconciled {len(checks)-len(gaps)}/{len(checks)} physical"
                     + (" | residual " + ", ".join(gaps) if gaps else ""))
    else:
        lines.append("Reconciliation unavailable. Need daily boundaries and dumping history.")
    return lines
