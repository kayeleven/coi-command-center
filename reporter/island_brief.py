"""Bounded, immutable chat evidence derived from the dashboard's displayed results."""
from dataclasses import dataclass
from typing import Optional

from coi import RESIDUES
from diagnostics import coverage_months, net_flows, recent_completed, recent_rate
from maintenance import game_dates, show


def short(value, limit=240):
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def sample(items, count):
    lines = [short(item) for item in items[:count]]
    if len(items) > count:
        lines.append(f"{len(items) - count} more omitted.")
    return lines


def comparison(before, rows, delta):
    date = game_dates(before.date)[0]
    lines = [f"Changes since LIVE {date}, capture started at tick {before.tick:,} (same timeline)."]
    if delta.unavailable:
        lines.append(delta.unavailable)
    else:
        lines.append(f"{len(delta.new)} new, {len(delta.removed)} no longer listed, "
                     f"{len(delta.continuing)} continuing. Selected examples follow."
                     if delta.new or delta.removed or delta.continuing
                     else "No inspection findings in either capture.")
        groups = (("New", delta.new), ("No longer listed", delta.removed),
                  ("Continuing", delta.continuing))
        examples = [f"{label} | {items[i]}" for i in range(3)
                    for label, items in groups if i < len(items)]
        lines.extend(short(item) for item in examples[:3])
        if delta.removed:
            lines.append("A finding leaving the list does not prove recovery.")
    known = [row for row in rows if row[3] is not None and row[3] != 0]
    largest = sorted(known, key=lambda row: -abs(row[3]))[:5]
    if largest:
        lines.append("Largest measured total inventory changes, not production rates:")
        for name, old, new, change, *_ in largest:
            lines.append(f"{short(name, 60)}: {show(old)} to {show(new)} ({change:+,})")
    else:
        lines.append("No measured total changes." if rows else "No changes in total or stored inventory.")
    if any(row[3] is None or row[6] is None for row in rows):
        lines.append("Some inventory comparisons are unknown.")
    return tuple(lines)


@dataclass(frozen=True)
class Summary:
    source: str
    body: str
    reserve: Optional[float]
    products: tuple = ()


@dataclass(frozen=True)
class Brief:
    number: int
    summary: Summary

    @property
    def label(self):
        return f"B{self.number} • {self.summary.source}"

    @property
    def text(self):
        value = self.summary.reserve
        reserve = "unknown" if value is None else f"{value:g}%"
        return (f"{self.label}\nMaintenance reserve at capture (player observation): {reserve}\n"
                f"{self.summary.body}")


def measured_history(series, count):
    samples = recent_completed(series if isinstance(series, list) else [], count)
    return [value if type(value) in (int, float) else None for value in samples]


def coverage_line(name, total, draw, basis, no_draw):
    months = coverage_months(total, draw)
    if months is not None:
        return f"Calculated | {name} {months:,.1f} months {basis}."
    reason = no_draw if draw is not None and draw <= 0 else "unknown"
    return f"{name} coverage {basis}: {reason}."


def product_evidence(inventory, monthly, months):
    for key, (name, total, stored) in inventory.items():
        name = short(name, 80)
        lines = [f"{name} total: {show(total)} at capture. Stored: {show(stored)}."]
        history = monthly.get(key)
        flows = {}
        if months:
            lines.append("Completed months: " + " / ".join(months))
            for field in ("produced", "consumed", "dumped"):
                series = history.get(field) if isinstance(history, dict) else None
                values = measured_history(series, len(months))
                flows[field] = values
                lines.append(field + ": " + " / ".join(show(n) for n in values))
        else:
            lines.append("No completed month. Flows unknown.")
        if key in RESIDUES:
            lines.append("Stock coverage does not apply to disposal products.")
        else:
            use = recent_rate(flows.get("consumed", []))
            # Never fill missing disposal with zero or shift mismatched months.
            draw = None
            if flows and all(None not in values for values in flows.values()):
                draw = -recent_rate(net_flows(**flows))
            lines.append(coverage_line(name, total, use, "without supply", "no recent consumption"))
            lines.append(coverage_line(name, total, draw, "at recent net draw", "no recent net draw"))
        yield name, "\n".join(lines)


def summarize(report, live, paused, inventory, monthly, findings, changes):
    mode = "Archive"
    if live:
        mode = "Live"
        if isinstance(paused, bool):
            mode += " (paused)" if paused else " (running)"
    tick_label = "capture started at tick" if live else "tick"
    source = f"{mode} • {report.date} • {tick_label} {show(report.tick)}"
    lines = ["Ranked Island checks (inspection priorities, not confirmed causes)"]
    lines.extend(sample(findings, 6))
    materials = (*report.inputs, report.copper)
    lines.extend(["", "Measured island totals at capture (quantity)"])
    lines.extend(f"{item.name} total: {show(item.total)}" for item in materials)
    lines.append("Stored quantities only (not the island totals)")
    lines.extend(f"{item.name} stored: {show(item.stored)}" for item in materials)
    months = [month for month in report.months if month != "—"]
    if months:
        lines.append("Island-wide flows by completed month: " + " / ".join(months))
        lines.append("Current partial month excluded. Missing readings are unknown.")
        keys = ("Product_Electronics", "Product_MechanicalParts", "Product_Copper")
        for item, key in zip(materials, keys):
            history = monthly.get(key, {})
            for field, label in (("produced", "made"), ("consumed", "all uses"), ("dumped", "dumped")):
                values = measured_history(history.get(field), len(months))
                lines.append(f"{item.name} {label}: " + " / ".join(show(v) for v in values))
        lines.append("Maintenance use by completed month: " + " / ".join(months))
        for item in report.inputs:
            values = report.history_values(item)[-len(months):]
            lines.append(f"{item.name}: " + " / ".join(values))
    else:
        lines.append("No completed month. Flows unknown.")

    lines.extend(["", "Research inputs (research consumption is a subset of all uses)"])
    research = []
    if months:
        for key, history in monthly.items():
            if not isinstance(history, dict):
                continue
            series = history.get("consumedByResearch")
            if not isinstance(series, list):
                continue
            recent = measured_history(series, len(months))
            if not any(n is not None and n > 0 for n in recent):
                continue
            name, total, _ = inventory.get(key, (key, None, None))
            values = [show(n) for n in recent]
            research.append(f"{short(name, 60)} total: {show(total)} at capture; research use only "
                            + " / ".join(values))
    if research:
        lines.append("Recent positive use, completed months: " + " / ".join(months))
        lines.extend(sample(sorted(research), 4))
    else:
        lines.append("No positive research use identified in available completed months. Demand unknown.")
    lines.extend(["", *changes, "", "Coverage is selective. Unlisted products and services are unassessed.",
                  "Totals cannot establish delivery, local buffers, facility counts or operation."])
    return Summary(source, "\n".join(lines), report.reserve,
                   tuple(product_evidence(inventory, monthly, months)))
