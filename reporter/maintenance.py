"""Investigate a saved island without connecting to the game."""
import argparse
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

    reading = "unknown" if reserve is None else f"{reserve:g}% (player observation)"
    lines = [
        f"Maintenance | game date {game['date']} | tick {game['tick']}",
        f"Reserve at capture: {reading}",
        "Inventory at capture (stats) | Maintenance use last complete month (monthly history)",
    ]
    stock = []
    usage = []
    for product, label in (("Product_Electronics", "Electronics"),
                           ("Product_MechanicalParts", "Mechanical parts")):
        stock.append(stats.get(product, {}).get("quantity"))
        usage.append(previous(product, "consumedByMaintenance"))
        lines.append(f"{label}: {show(stock[-1])} on hand | {show(usage[-1])} used")
    copper = previous("Product_Copper", "produced")
    lines.append(f"Copper produced last complete month (monthly history): {show(copper)}")
    if reserve == 0:
        lines.append("Reserve depleted. Check maintenance building status and input buffers first.")
    elif reserve is None:
        lines.append("Check the maintenance reserve in game. Inventory alone cannot establish service health.")
    if all(q is not None and q > 0 for q in stock) and usage == [0, 0]:
        lines.append("Both inputs are available now, but neither was used for maintenance last month. "
                     "Check demand and deliveries. Current stock may have arrived later.")
    if copper == 0:
        lines.append("Check copper supply for electronics replenishment. Zero production does not imply zero stock.")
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
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
