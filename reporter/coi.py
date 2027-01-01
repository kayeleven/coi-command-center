"""COI v2.2 | Windows desktop and command-line reports, Python 3.9+."""

from diagnostics import FLOWS, Processes, diagnostics, enrich

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from pathlib import Path
from statistics import mean
from typing import Optional
from urllib.request import urlopen

HOME = Path(os.getenv("LOCALAPPDATA", Path.home())) / "COI-Reports"
DB = HOME / "history.sqlite3"
BASE = "http://127.0.0.1:3073/"
ROUTES = dict(
    game="game-info",
    products="products?includeLocked=true",
    stats="products/stats?series=quantity,stored,storageCapacity," + ",".join(FLOWS),
    history_daily="products/history?resolution=day&count=120",
    history_monthly="products/history?resolution=month&count=24&series=" + ",".join(FLOWS),
    sources="products/sources?period=lastMonth",
    sources_current="products/sources?period=thisMonth",
)
OPTIONAL = dict(
    sources_year="products/sources?period=thisYear",
    sources_lifetime="products/sources?period=lifetime",
)
MODES = ("summary", "full", "alerts", "diff", "product", "export", "screenshot")


def fetch(path):
    with urlopen(BASE + path, timeout=6) as response:
        return response.read()


def capture(path=None):
    if path:
        try:
            with zipfile.ZipFile(path) as z:
                d = {k: json.loads(z.read(k + ".json")) for k in ROUTES}
                for k in OPTIONAL:
                    if k + ".json" in z.namelist():
                        d[k] = json.loads(z.read(k + ".json"))
        except zlib.error as exc:
            raise zipfile.BadZipFile("Damaged compressed data in snapshot ZIP") from exc
        if any(x["date"] != d["game"]["date"] for x in d.values()):
            raise ValueError(
                "Snapshot spans a date change. Capture again while paused."
            )
        return d
    for _ in range(2):
        d = {k: json.loads(fetch("api/v1/" + v)) for k, v in (ROUTES | OPTIONAL).items()}
        end = json.loads(fetch("api/v1/game-info"))
        if end["sessionId"] == d["game"]["sessionId"] and all(
            x["date"] == end["date"] for x in d.values()
        ):
            return d
    raise ValueError("Date or session changed during collection. Pause and retry.")


def archive(d, path):
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        for k in d:
            z.writestr(k + ".json", json.dumps(d[k], ensure_ascii=False).encode())


def record(d, db=DB):
    db.parent.mkdir(parents=True, exist_ok=True)
    g = d["game"]
    with sqlite3.connect(db) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS history(
          game TEXT, session TEXT, tick INTEGER, saved TEXT, data BLOB,
          PRIMARY KEY(game,session,tick))""")
        conn.execute("BEGIN IMMEDIATE")
        # A load starts a new timeline. Do not compare with a discarded future.
        key = (str(g["gameId"]), str(g["sessionId"]), g["tick"])
        row = conn.execute(
            """SELECT data FROM history WHERE game=? AND session=?
            AND tick<? ORDER BY tick DESC LIMIT 1""",
            key,
        ).fetchone()
        conn.execute(
            "INSERT OR IGNORE INTO history VALUES (?,?,?,?,?)",
            (*key, datetime.now().isoformat(), zlib.compress(json.dumps(d).encode())),
        )
    conn.close()
    return json.loads(zlib.decompress(row[0])) if row else None


# Keep these flows visible without treating their disappearance as a shortage.
RESIDUES = {
    "Product_" + key
    for key in (
        "Virtual_PollutedAir",
        "Virtual_PollutedWater",
        "Waste",
        "WastePressed",
        "WasteWater",
        "Exhaust",
        "Slag",
        "Sludge",
        "Brine",
        "RetiredWaste",
    )
}


def production_age(s, p):
    if s["produced"][0] > 0:
        return "now"
    for n, value in enumerate(reversed(p), 1):
        if value > 0:
            return str(n)
    if s["produced"][4] == 0:
        return "never"
    return f">{len(p)}" if p else "-"


def metrics(d):
    names = {x["id"]: x["name"] for x in d["products"]["products"]}
    for i, s in d["stats"]["products"].items():
        h = d["history_monthly"]["products"][i]
        p, c = h["produced"][:-1], h["consumed"][:-1]
        # The last API sample belongs to the unfinished day. 31 closes span 30 days.
        closes = d["history_daily"]["products"][i]["quantity"][:-1][-31:]
        daily = closes[-30:]
        intervals = max(0, len(closes) - 1)
        change = closes[-1] - closes[0] if intervals else None
        residue = i in RESIDUES
        q = s["quantity"]
        extra = enrich(d, i, q, p, c)
        nets = extra["net"] or [a - b for a, b in zip(p, c)]
        made = mean(p[-3:]) if p else None
        used = mean(c[-3:]) if c else None
        net = mean(nets[-3:]) if nets else None
        cover = q / -net if net is not None and net < 0 else None
        flags = []
        if daily and ((0 in daily and max(daily) > 0) or (q == 0 and daily[-1] > 0)):
            flags.append(
                "hit zero, recovered"
                if q and any(a > 0 and b == 0 for a, b in zip(daily, daily[1:]))
                else ("at zero" if not q else "zero in daily history")
            )
        if residue:
            extra["gross"] = None
            flags = []
            cover = None
        active = any(
            [
                q,
                s["stored"],
                *p[-3:],
                *c[-3:],
                s["produced"][0],
                s["consumed"][0],
                *closes,
            ]
        )
        yield dict(
            **extra,
            id=i,
            name=names.get(i, i),
            s=s,
            q=q,
            p=p,
            c=c,
            days=daily,
            flags=flags,
            active=active,
            residue=residue,
            change=change,
            intervals=intervals,
            today=q - daily[-1] if daily else None,
            age=production_age(s, p),
            cover=cover,
            values=(
                made,
                used,
                net,
                mean(nets[-12:]) if nets else None,
                max(p) if p else None,
            ),
        )


def fmt(x):
    return "-" if x is None else f"{x:.1f}".removesuffix(".0")


def signed(n):
    return "-" if n is None else f"{n:+g}"


def table(rows, full=False):
    if not rows:
        return ["No inventory or recent activity."]
    spans = {r["intervals"] for r in rows}
    period = f"{next(iter(spans))}d" if len(spans) == 1 and 0 not in spans else "days"
    lines = [
        f"Product | Qty | Stored/Cap | Low/High | Chg{period} | Today | Last M/U | Made3 | Used3 | Net3 | Net12 | Peak | Age mo | Gross mo | Draw mo"
    ]
    for r in rows:
        s = r["s"]
        days = r["days"]
        span = f"{min(days)}/{max(days)}" if days else "-"
        last = f"{r['p'][-1]}/{r['c'][-1]}" if r["p"] else "-"
        shift = signed(r["change"])
        if len(spans) > 1 and r["intervals"]:
            shift += f"/{r['intervals']}d"
        lines.append(
            " | ".join(
                [
                    r["name"],
                    str(r["q"]),
                    f"{s['stored']}/{s['storageCapacity']}",
                    span,
                    shift,
                    signed(r["today"]),
                    last,
                    *map(fmt, r["values"]),
                    r["age"],
                    fmt(r["gross"]),
                    fmt(r["cover"]),
                ]
            )
        )
    if full:
        lines += [
            "",
            "Monthly flows, oldest first | made / used | partial month separate",
        ]
        for r in rows:
            s = r["s"]
            breakdown = [f"{k}={s[k][1]}" for k in FLOWS if k not in ("produced", "consumed") and k in s and s[k][1]]
            lines.append(
                f"{r['name']} | {r['p']} / {r['c']} | partial {s['produced'][0]}/{s['consumed'][0]}"
                + (" | last " + ", ".join(breakdown) if breakdown else "")
            )
    return lines


@dataclass
class Attribution:
    total: Optional[float]
    rows: list
    warning: str


def dumped_for_period(history, period, side):
    if side != "consumed" or not isinstance(history, dict):
        return None
    series = history.get("dumped")
    offset = 2 if period == "sources" else 1
    if isinstance(series, list) and len(series) >= offset:
        value = series[-offset]
        if type(value) in (int, float) and value > 0:
            return value


def attribution(group, names, dumped=None):
    """Only assign shares when all contributors reconcile to the reported source total."""
    def amount(value):
        if (type(value) is int or (type(value) is float and isfinite(value))) and value >= 0:
            return value

    if not isinstance(group, dict):
        return Attribution(None, [], "No attribution data for this period.")
    total = amount(group.get("total"))
    names = names if isinstance(names, dict) else {}
    entries = group.get("rows")
    if not isinstance(entries, list):
        return Attribution(total, [], "Contributor rows unavailable. Shares omitted.")
    contributors = []
    for row in entries:
        row = row if isinstance(row, dict) else {}
        ids = (row.get(field) for field in ("recipe", "machine", "entity"))
        labels = [str(names.get(key) or key) for key in ids if isinstance(key, str) and key]
        label = " / ".join(labels) or str(row.get("type") or "Unknown contributor")
        contributors.append((label, amount(row.get("quantity"))))
    warning = ""
    if total is None or any(n is None for _, n in contributors):
        warning = "Incomplete quantities. Shares omitted."
    else:
        attributed = sum(n for _, n in contributors)
        if attributed != total:
            warning = f"Rows sum to {attributed}, reported {total}. "
            if dumped is not None and attributed - total == dumped:
                warning += f"The difference matches {dumped} dumped this period. Shares omitted."
            else:
                warning += "Shares omitted. Check disposal or rounding."
    rows = [(label, n, f"{n / total:.1%}" if total and not warning else "-")
            for label, n in contributors]
    return Attribution(total, rows, warning)


def detail(d, r, graph):
    lines = ["", *table([r], True)]
    if int(d["game"]["date"].split("-")[0]) > 1:
        s = r["s"]
        lines.append(
            f"Prior calendar year monthly avg | made {s['produced'][3] / 12:.1f} | used {s['consumed'][3] / 12:.1f}"
        )
    if r["days"]:
        lines.append("Daily qty, oldest first | " + str(r["days"]))
    if r["s"]["stored"] > r["q"]:
        lines.append("Observed | Stored exceeds quantity. Storage accounting is ambiguous.")
    elif r["s"]["storageCapacity"] and r["s"]["stored"] >= r["s"]["storageCapacity"]:
        lines.append("Observed | At reported capacity. Local free space unknown.")
    if r["stored_days"]:
        lines.append("Daily stored, oldest first | " + str(r["stored_days"]))
    if r["days"] and 0 in r["days"]:
        lines.append(f"Observed | Zero stock at {r['days'].count(0)}/{len(r['days'])} daily closes.")
    if r["balance"]:
        actual, expected, gap = r["balance"][-1]
        lines.append(f"Calculated | Last month qty change {actual:+}, expected {expected:+}, residual {gap:+}")
    else:
        lines.append("Reconciliation unavailable. Need daily boundaries and dumping history.")
    if r["intermittent"]:
        lines.append(f"Calculated | Intermittent | {len(r['events'])}/{len(r['p'])} active months | gaps {r['gaps']} mo")
    names = {x["id"]: x["name"] for x in d["products"]["products"]}
    for link in graph.describe(r["id"], names):
        lines.append("Observed process | " + link)
    for k in ("sources", "sources_current"):
        src = d[k]
        for side, group in src["products"].get(r["id"], {}).items():
            dumped = dumped_for_period(r["history"], k, side)
            result = attribution(group, src.get("names"), dumped)
            lines.append(f"{src['period']} {side} = {result.total if result.total is not None else 'unknown'}")
            if result.warning:
                lines.append("  " + result.warning)
            for label, quantity, share in result.rows:
                lines.append(f"  {quantity if quantity is not None else 'unknown'} ({share}) " + label)
    return lines


def difference(prev, rows):
    if not prev:
        return [
            "Baseline recorded. Compare again after time advances in this session.",
            "Loading a save starts a separate comparison timeline.",
        ]
    old = {r["id"]: r for r in metrics(prev)}
    lines = [
        f"Since {prev['game']['date']} (tick {prev['game']['tick']})",
        "Product | Qty before > now (change) | stored/cap changes | lifetime deltas made/used/dumped",
    ]
    for r in rows:
        a = old.get(r["id"])
        if not a:
            lines.append(r["name"] + " | newly tracked")
            continue
        old_s, new_s = a["s"], r["s"]
        delta = r["q"] - a["q"]
        parts = []
        for key, label in (("stored", "stored"), ("storageCapacity", "cap")):
            if old_s[key] != new_s[key]:
                parts.append(f"{label} {old_s[key]} > {new_s[key]}")
        counters = ("produced", "consumed", "dumped")
        flows = [new_s[k][4] - old_s[k][4] if k in old_s and k in new_s else None
                 for k in counters]
        if a["q"] and not r["q"]:
            parts.append("reached zero")
        elif not a["q"] and r["q"]:
            parts.append("recovered from zero")
        for field, label in (("consumedByMaintenance", "maintenance"),
                             ("consumedBySettlements", "settlement"), ("consumedAsFuel", "fuel")):
            if field in new_s and field in old_s:
                n = new_s[field][4] - old_s[field][4]
                if n > 0:
                    parts.append(f"{label} use {n}")
        if delta or any(flows) or parts:
            if any(v is not None and v < 0 for v in flows):
                parts.append("counter decreased, comparison unavailable")
            else:
                parts.append("M/U/D " + "/".join(fmt(v) for v in flows))
                if None not in flows:
                    parts.append(f"residual {delta-flows[0]+flows[1]+flows[2]:+g}")
            lines.append(f"{r['name']} | {a['q']} > {r['q']} ({delta:+}) | " + " | ".join(parts))
    return lines if len(lines) > 2 else lines + ["No inventory, capacity or flow changes."]


def render(d, mode="summary", queries=(), prev=None):
    g = d["game"]
    rows = sorted(metrics(d), key=lambda r: r["name"].casefold())
    lines = [f"COI v2.2 | {g['date']} | tick {g['tick']} | {len(rows)} tracked"]
    if g.get("isPaused"):
        lines[0] += " | simulation paused"
    ticks = [v["tick"] for v in d.values() if "tick" in v]
    if min(ticks) != max(ticks):
        lines.append(f"Capture spans ticks {min(ticks)}-{max(ticks)}. Live counters may differ.")
    if mode == "diff":
        if prev and (any(prev["game"][k] != g[k] for k in ("gameId", "sessionId"))
                     or prev["game"]["tick"] >= g["tick"]):
            prev = None
        return "\n".join(lines + difference(prev, rows))
    graph = Processes(d)
    if rows and mode != "alerts":
        m = len(rows[0]["p"])
        loss = " minus dumped" if "dumped" in rows[0]["history"] else " (dumping unavailable)"
        lines.append(
            f"Avg windows {min(m, 3)}/{min(m,12)} completed months | Peak = max made over {m} mo | Net = made minus used{loss}"
        )
        lines.extend([
            f"Low/High = last {len(rows[0]['days'])} completed daily samples | Chg = inventory change between closes | Today = Qty minus last close",
            "Last M/U = last full month made/used | Age mo = last production (now = current, 1 = last month) | Gross mo = Qty / Used3, Draw mo = Qty / negative Net3 magnitude",
        ])
    if mode == "product":
        if not queries:
            raise ValueError("Enter one or more products, separated by commas.")
        chosen = {}
        for query in queries:
            q = query.strip().casefold()
            found = [r for r in rows if q in (r["name"].casefold(), r["id"].casefold())]
            found = found or [r for r in rows if q and q in r["name"].casefold()]
            if not found:
                raise ValueError("No matching unlocked product: " + query)
            chosen.update((r["id"], r) for r in found)
        for r in chosen.values():
            lines += detail(d, r, graph)
    else:
        lines += ["", "Diagnostics | qty now, use and disposal last completed month"]
        if rows and "dumped" not in rows[0]["history"]:
            lines.append("Legacy data | Category and disposal checks limited. Net excludes dumping.")
        lines += diagnostics(rows, graph, mode == "full")
        if mode != "alerts":
            visible = [r for r in rows if mode == "full" or r["active"]]
            lines += [""] + table(
                [r for r in visible if not r["residue"]], mode == "full"
            )
            waste = [r for r in visible if r["residue"]]
            if waste:
                lines += [
                    "",
                    "Waste, byproducts & pollution | virtual levels can change independently",
                ] + table(waste, mode == "full")
    return "\n".join(lines)


def run(mode, queries=(), path=None, db=DB):
    if mode == "screenshot":
        if path:
            raise ValueError("Screenshots require Live mode.")
        raw = fetch("screenshot")
        if not raw.startswith(b"\xff\xd8"):
            raise ValueError("Expected a JPEG from the game.")
    else:
        d = capture(path)
        if mode != "export":
            if mode == "product":
                result = render(d, mode, queries)
            prev = record(d, db) if not path else None
            if mode == "diff" and path:
                raise ValueError(
                    "Compare uses live snapshots. ZIP previews never modify history."
                )
            return result if mode == "product" else render(d, mode, queries, prev)
    HOME.mkdir(parents=True, exist_ok=True)
    out = HOME / (
        "COI-"
        + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        + (".zip" if mode == "export" else ".jpg")
    )
    if mode == "export":
        archive(d, out)
    else:
        out.write_bytes(raw)
    return str(out)


def desktop():
    import tkinter as tk
    from concurrent.futures import ThreadPoolExecutor
    from tkinter import filedialog, ttk

    root = tk.Tk()
    root.title("Captain of Industry  /  Reports  2.2")
    root.geometry("1120x705")
    root.minsize(840, 500)
    bg = "#eef2f5"
    root.configure(bg=bg)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(3, weight=1)
    pool = ThreadPoolExecutor(max_workers=1)
    source = tk.StringVar(value="")
    status = tk.StringVar(
        value="Start web_api_start in the game console, then choose a report."
    )
    auto = tk.BooleanVar(value=True)
    header = tk.Frame(root, bg="#15334a", padx=18, pady=14)
    header.grid(row=0, column=0, sticky="ew")
    tk.Label(
        header,
        text="Island reports",
        fg="white",
        bg="#15334a",
        font=("Segoe UI", 17, "bold"),
    ).pack(side="left")
    badge = tk.Label(
        header,
        text="LIVE   /   127.0.0.1:3073",
        bg="#15334a",
        fg="#87e4d3",
        font=("Segoe UI", 10, "bold"),
    )
    badge.pack(side="right")

    def bar(n):
        frame = tk.Frame(root, bg=bg)
        frame.grid(row=n, column=0, sticky="ew", padx=16, pady=(10, 0))
        return frame

    top = bar(1)
    tools = bar(2)
    pane = tk.Frame(root)
    pane.grid(row=3, column=0, sticky="nsew", padx=16, pady=12)
    pane.rowconfigure(0, weight=1)
    pane.columnconfigure(0, weight=1)
    view = tk.Text(
        pane,
        wrap="none",
        font=("Consolas", 10),
        padx=12,
        pady=10,
        bg="white",
        fg="#183247",
        borderwidth=0,
        spacing3=3,
    )
    view.grid(row=0, column=0, sticky="nsew")
    for axis in ("x", "y"):
        scroll = ttk.Scrollbar(
            pane,
            orient="horizontal" if axis == "x" else "vertical",
            command=getattr(view, axis + "view"),
        )
        scroll.grid(
            row=int(axis == "x"),
            column=int(axis == "y"),
            sticky="ew" if axis == "x" else "ns",
        )
        view.configure(**{axis + "scrollcommand": scroll.set})

    def show(text):
        view.configure(state="normal")
        view.delete("1.0", "end")
        view.insert("1.0", text)
        view.configure(state="disabled")

    show(
        "Select Summary for a live snapshot or Open ZIP to inspect a saved export.\n\n"
        "Product detail accepts a comma-separated list, e.g. Iron, Iron ore, Coal, Slag.\n"
        "Changes compares with the previous live report in the same game session.\n"
        "Each successful live text report records a snapshot. ZIP previews are read-only."
    )

    def copy():
        root.clipboard_clear()
        root.clipboard_append(view.get("1.0", "end-1c"))
        status.set("Copied to clipboard.")

    buttons = []

    def button(parent, title, fn):
        b = ttk.Button(parent, text=title, command=fn)
        b.pack(side="left", padx=(0, 5))
        buttons.append(b)

    def launch(mode):
        if buttons[0].instate(["disabled"]):
            return
        queries = [s.strip() for s in entry.get().split(",") if s.strip()]
        future = pool.submit(run, mode, queries, source.get() or None)
        status.set("Reading " + mode + " …")
        for b in buttons:
            b.state(["disabled"])

        def finish():
            if not future.done():
                root.after(65, finish)
                return
            for b in buttons:
                b.state(["!disabled"])
            try:
                data = future.result()
                if mode in ("export", "screenshot"):
                    status.set("Saved " + data)
                else:
                    show(data)
                    if auto.get():
                        copy()
                    status.set(
                        mode.title()
                        + " ready"
                        + ("  /  Copied" if auto.get() else "")
                        + "  /  "
                        + ("ZIP preview" if source.get() else "Live snapshot saved")
                    )
            except Exception as e:
                show(
                    f"Unable to load {mode}.\n\n{e}\n\nFor live reports, load a save and run web_api_start on port 3073."
                )
                status.set("Request failed. Clipboard unchanged.")

        finish()

    for title, mode in [
        ("Summary", "summary"),
        ("Full", "full"),
        ("Alerts", "alerts"),
        ("Changes", "diff"),
    ]:
        button(top, title, lambda m=mode: launch(m))
    button(top, "Copy", copy)
    ttk.Checkbutton(top, text="Auto-copy reports", variable=auto).pack(side="right")
    entry = ttk.Entry(tools, width=30)
    entry.pack(side="left", padx=(0, 5), expand=True, fill="x")
    entry.bind("<Return>", lambda event: launch("product"))

    def switch(path):
        if path is None:
            path = filedialog.askopenfilename(filetypes=[("Snapshot ZIP", "*.zip")])
            if not path:
                return
        source.set(path)
        badge.configure(
            text="ZIP   /   " + Path(path).name[:48]
            if path
            else "LIVE   /   127.0.0.1:3073"
        )
        launch("summary")

    button(tools, "Product detail", lambda: launch("product"))
    button(tools, "Open ZIP", lambda: switch(None))
    button(tools, "Live", lambda: switch(""))
    button(tools, "Save ZIP", lambda: launch("export"))
    button(tools, "Screenshot", lambda: launch("screenshot"))
    if os.name == "nt":

        def folder():
            HOME.mkdir(parents=True, exist_ok=True)
            os.startfile(str(HOME))

        button(tools, "Folder", folder)
    tk.Label(root, textvariable=status, anchor="w", bg=bg, fg="#164f59", padx=16).grid(
        row=4, column=0, sticky="ew", pady=(0, 10)
    )
    root.mainloop()
    pool.shutdown(wait=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "args",
        nargs="*",
        help="summary, full, alerts, diff, product NAME ..., export, screenshot",
    )
    parser.add_argument("--gui", action="store_true")
    parser.add_argument(
        "--zip", type=Path, help="Preview saved snapshot without recording"
    )
    parser.add_argument("--no-copy", action="store_true")
    args = parser.parse_args()
    if args.gui:
        return desktop()
    words = args.args or ["summary"]
    mode = words.pop(0) if words[0] in MODES else "product"
    result = run(mode, words, args.zip)
    print(result)
    if os.name == "nt" and not args.no_copy and mode not in ("export", "screenshot"):
        subprocess.run(["clip.exe"], input=result.encode("utf-16le"), check=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(
            f"COI Reports: {error}. For live use run web_api_start in the game console."
        )
