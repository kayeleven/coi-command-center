"""Investigate a saved island without connecting to the game."""
import argparse
import zipfile
from pathlib import Path

from coi import capture


def investigate(data, reserve=None):
    if reserve is not None and not 0 <= reserve <= 100:
        raise ValueError("Reserve must be between 0 and 100 percent")
    game = data["game"]
    stats = data["stats"]["products"]
    monthly = data["history_monthly"]["products"]

    def previous(product, field):
        series = monthly.get(product, {}).get(field) or []
        return series[-2] if len(series) >= 2 else None

    def show(value):
        return "unknown" if value is None else f"{value:,}"

    year, month, _ = map(int, game["date"].split("-"))
    period = f"{year - 1}-12" if month == 1 else f"{year}-{month - 1:02d}"
    reading = "unknown" if reserve is None else f"{reserve:g}% (player observation)"
    lines = [
        f"Maintenance | game date {game['date']} | tick {game['tick']}",
        f"Reserve at capture: {reading}",
        f"Inventory at capture (stats) | Last complete month: {period} (monthly history)",
    ]
    empty = []
    unused = []
    for product, label in (("Product_Electronics", "Electronics"),
                           ("Product_MechanicalParts", "Mechanical parts")):
        inventory = stats.get(product, {})
        total = inventory.get("quantity")
        used = previous(product, "consumedByMaintenance")
        lines.append(f"{label}: {show(total)} island total, {show(inventory.get('stored'))} stored"
                     f" | {show(used)} used for maintenance")
        if total == 0:
            empty.append(label)
        if used == 0:
            unused.append(label)

    stock = stats.get("Product_Copper", {}).get("quantity")
    made = previous("Product_Copper", "produced")
    consumed = previous("Product_Copper", "consumed")
    lines.append(f"Copper: {show(stock)} island total | {show(made)} produced, {show(consumed)} consumed")
    lines.append("Depot access and delivery to maintenance buildings are unknown.")
    for label in empty:
        lines.append(f"{label}: out of stock at capture. Check production and incoming supply.")
    if reserve == 0:
        lines.append("Reserve depleted. Check maintenance building status and input buffers.")
    elif reserve is None:
        lines.append("Check the maintenance reserve in game. Inventory alone cannot establish service health.")
    if unused:
        lines.append(f"No maintenance use in {period}: {', '.join(unused)}. "
                     "One idle month can reflect intermittent demand.")
        if reserve == 0:
            lines.append("Check demand and deliveries. Current stock may have arrived later.")
        elif reserve == 100:
            lines.append("A full reserve is consistent with low demand.")

    if made == 0:
        if stock == 0:
            lines.append("Copper is out of stock. Check copper supply for electronics production.")
        elif stock is None or consumed is None:
            lines.append("Check copper supply. Incomplete inventory or usage data limits the assessment.")
        elif consumed > 0:
            lines.append("Copper was consumed without production. Stock remains. Check replenishment if use continues.")
        else:
            lines.append("Copper remains in stock with no recorded use last month.")
    lines.append("This evidence cannot identify a failed building or route.")
    return "\n".join(lines)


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
