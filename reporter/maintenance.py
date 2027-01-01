"""Investigate a saved island without connecting to the game."""
import argparse
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from coi import capture
from diagnostics import ServiceUse, service_use


MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def game_dates(raw, count=3):
    # COI uses 30-day months, including February.
    year, month, day = map(int, raw.split("-"))
    if not 1 <= month <= 12 or not 1 <= day <= 30 or year < 1:
        raise ValueError("Invalid game date")
    current = 12 * year + month - 1
    months = tuple(f"{MONTHS[index % 12]} Y{index // 12}" if index >= 12 else "—"
                   for index in range(current - count, current))
    return f"{MONTHS[month - 1]} {day}, Year {year}", months


@dataclass(frozen=True)
class Material:
    name: str
    total: Optional[float]
    stored: Optional[float]
    produced: Optional[float]
    consumed: Optional[float]
    usage: ServiceUse

    @property
    def maintenance(self):
        return self.usage.recent[-1]


@dataclass(frozen=True)
class Report:
    date: str
    tick: int
    months: tuple[str, ...]
    reserve: Optional[float]
    inputs: tuple[Material, ...]
    copper: Material
    guidance: tuple[str, ...]

    def history_values(self, item):
        return tuple(show(value) if month != "—" else "—"
                     for month, value in zip(self.months, item.usage.recent))

    @property
    def period(self):
        return self.months[-1]


def show(value):
    return "unknown" if value is None else f"{value:,}"


def analyze(data, reserve=None):
    if reserve is not None and not 0 <= reserve <= 100:
        raise ValueError("Reserve must be between 0 and 100 percent")
    game = data["game"]
    stats = data["stats"]["products"]
    monthly = data["history_monthly"]["products"]

    def material(product, name):
        inventory = stats.get(product, {})

        def previous(field):
            series = monthly.get(product, {}).get(field) or []
            return series[-2] if len(series) >= 2 else None

        return Material(name, inventory.get("quantity"), inventory.get("stored"),
                        previous("produced"), previous("consumed"),
                        service_use(monthly.get(product, {}).get("consumedByMaintenance")))

    date, months = game_dates(game["date"])
    period = months[-1]
    inputs = (material("Product_Electronics", "Electronics"),
              material("Product_MechanicalParts", "Mechanical parts"))
    copper = material("Product_Copper", "Copper")
    empty = [item.name for item in inputs if item.total == 0]
    gaps = [item for item in inputs if item.usage.classification]
    unused = [item.name for item in inputs if item.maintenance == 0 and not item.usage.classification]
    stock, made, consumed = copper.total, copper.produced, copper.consumed
    lines = []
    for label in empty:
        lines.append(f"{label}: out of stock at capture. Check production and incoming supply.")
    if reserve == 0:
        lines.append("Reserve depleted. Check maintenance building status and input buffers.")
    elif reserve is None:
        lines.append("Check the maintenance reserve in game. Inventory alone cannot establish service health.")
    for item in gaps:
        lines.append(item.usage.describe("Maintenance", item.name))
    if unused:
        lines.append(f"No maintenance use in {period}: {', '.join(unused)}.")
        if any(item.usage.intermittent for item in inputs if item.name in unused):
            lines.append("Earlier use resumed after an idle period, consistent with intermittent demand.")
    if gaps or unused:
        if reserve == 0:
            lines.append("Check demand and deliveries. Current stock may have arrived later.")
        elif reserve == 100:
            lines.append("A full reserve is consistent with low demand.")
        elif gaps:
            lines.append("Check maintenance demand and deliveries before assuming a supply failure.")

    if made == 0:
        if stock == 0:
            lines.append("Copper is out of stock. Check copper supply for electronics production.")
        elif stock is None or consumed is None:
            lines.append("Check copper supply. Incomplete inventory or usage data limits the assessment.")
        elif consumed > 0:
            lines.append("Copper was consumed without production. Stock remains. Check replenishment if use continues.")
        else:
            lines.append("Copper remains in stock with no recorded use last month.")
    return Report(date, game["tick"], months, reserve, inputs, copper, tuple(lines))


ACCESS = "Depot access and delivery to maintenance buildings are unknown."
LIMIT = "This evidence cannot identify a failed building or route."


def render(report, *, live=False):
    reading = "unknown" if report.reserve is None else f"{report.reserve:g}% (player observation)"
    lines = [
        f"Maintenance | game date {report.date}" + (" | live capture" if live else f" | tick {report.tick}"),
        f"Reserve at capture: {reading}",
        f"Inventory at capture (stats) | Last complete month: {report.period} (monthly history)",
    ]
    for item in report.inputs:
        lines.append(f"{item.name}: {show(item.total)} island total, {show(item.stored)} stored"
                     f" | {show(item.maintenance)} used for maintenance")
    copper = report.copper
    lines.append(f"Copper: {show(copper.total)} island total | {show(copper.produced)} produced, "
                 f"{show(copper.consumed)} consumed")
    lines.append("Maintenance use by completed month | " + " | ".join(report.months))
    for item in report.inputs:
        lines.append(item.name + " | " + " | ".join(report.history_values(item)))
    lines.extend((ACCESS, *report.guidance, LIMIT))
    return "\n".join(lines)


def investigate(data, reserve=None):
    return render(analyze(data, reserve))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--reserve", type=float, help="Player reading at the capture date (0–100 percent)")
    args = parser.parse_args()
    try:
        print(args.archive.name)
        print(investigate(capture(args.archive), args.reserve))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        parser.error(str(error))
