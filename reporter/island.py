"""Island overview and product history for the dashboard's current capture."""
from dataclasses import dataclass
from html import escape

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QGridLayout, QStyledItemDelegate, QStyle, QTabBar, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from coi import attribution, dumped_for_period, metrics
from diagnostics import Processes, diagnostics
from maintenance import game_dates, show


@dataclass
class Inspections:
    messages: dict
    services: set
    source_periods: set


def findings(data):
    try:
        rows = sorted(metrics(data), key=lambda r: r["name"].casefold())
        if not rows:
            return ["No product statistics in this capture."], None
        processes = Processes(data)
        results = dict(diagnostics(rows, processes, findings_only=True, keyed=True))
        services = {(row["id"], field) for row in rows
                    for field in ("consumedByMaintenance", "consumedBySettlements", "consumedAsFuel")
                    if any(value is not None for value in (row["history"].get(field) or [])[:-1])}
        # An unfinished month or year can legitimately have no activity until its first event.
        partial = {"sources_current", "sources_year"}
        periods = {period for period, *_ in processes.activity if period not in partial}
        periods.update(period for period in partial if isinstance(data.get(period, {}).get("products"), dict))
    except (KeyError, TypeError, IndexError, ValueError, AttributeError, ArithmeticError):
        return ["Ranked checks unavailable. This capture has incomplete or invalid product data."], None
    messages = list(results.values()) or ["No priority exceptions detected by the available checks."]
    if any("dumped" not in row["history"] for row in rows):
        messages = ["Limited history. Disposal checks may be incomplete.", *messages]
        return messages, None
    return messages, Inspections(results, services, periods)


def closed(series, offset):
    # The final sample is the unfinished game month.
    if isinstance(series, list) and len(series) > offset:
        return number(series[-offset - 1])


def number(value):
    if isinstance(value, (float, int)):
        return value


def heading(text, role="amber"):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(role)
    return widget


class Priorities(QTextEdit):
    """Keep the clipboard version plain and escape any names from the game."""
    def set_findings(self, messages):
        self.messages = messages
        rows = []
        for message in messages:
            kind, sep, text = message.partition(" | ")
            if not sep:
                kind, text = "Info", message
            color = {"Observed": "#79d7c6", "Calculated": "#a6ccff"}.get(kind, "#ffc771")
            rows.append(f'<tr><td style="color:{color}; padding-right:16px"><b>{escape(kind)}</b></td>'
                        f'<td>{escape(text)}</td></tr>')
        self.setHtml('<table cellspacing="0" cellpadding="3">' + "".join(rows) + "</table>")

    def paintEvent(self, event):
        super().paintEvent(event)
        bar = self.verticalScrollBar()
        if bar.value() < bar.maximum():
            viewport = self.viewport()
            bottom = viewport.height()
            fade = QLinearGradient(0, bottom - 24, 0, bottom)
            fade.setColorAt(0, QColor(25, 33, 39, 0))
            fade.setColorAt(1, QColor("#192127"))
            painter = QPainter(viewport)
            painter.fillRect(0, bottom - 24, viewport.width(), 24, fade)
            painter.end()


class TableHeader(QHeaderView):
    end_padding = 0

    def paintSection(self, painter, rect, column):
        painter.save()
        painter.fillRect(rect, QColor("#253039"))
        painter.setPen(QColor("#c5d4dc"))
        title = self.model().headerData(column, Qt.Horizontal)
        if self.isSortIndicatorShown() and self.sortIndicatorSection() == column:
            arrow = "▴" if self.sortIndicatorOrder() == Qt.AscendingOrder else "▾"
            title = f"{arrow}  {title}" if column else f"{title}  {arrow}"
        alignment = Qt.AlignVCenter | (Qt.AlignRight if column else Qt.AlignLeft)
        inset = self.end_padding if column == self.count() - 1 else 0
        painter.drawText(rect.adjusted(7, 0, -7 - inset, 0), alignment, title)
        painter.restore()


class RowFocus(QStyledItemDelegate):
    def paint(self, painter, option, index):
        # Keyboard focus is marked by the table border and the selected row.
        option.state &= ~QStyle.State_HasFocus
        header = self.parent().horizontalHeader()
        if index.column() == header.count() - 1:
            option.rect.adjust(0, 0, -header.end_padding, 0)
        super().paint(painter, option, index)


def table(columns):
    widget = QTableWidget(0, len(columns))
    widget.setHorizontalHeader(TableHeader(Qt.Horizontal, widget))
    widget.setHorizontalHeaderLabels(columns)
    widget.setItemDelegate(RowFocus(widget))
    widget.setEditTriggers(QAbstractItemView.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectRows)
    widget.setSelectionMode(QAbstractItemView.SingleSelection)
    widget.verticalHeader().hide()
    widget.verticalHeader().setDefaultSectionSize(35)
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    widget.setShowGrid(False)
    widget.setAlternatingRowColors(True)
    return widget


class Quantity(QTableWidgetItem):
    def __init__(self, value):
        super().__init__(show(value))
        self.quantity = value
        if value == 0:
            self.setForeground(QColor("#98acb8"))
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setToolTip(self.text())

    def __lt__(self, other):
        if self.quantity is None or other.quantity is None:
            descending = self.tableWidget().horizontalHeader().sortIndicatorOrder() == Qt.DescendingOrder
            return (self.quantity is None and other.quantity is not None if descending
                    else self.quantity is not None and other.quantity is None)
        return self.quantity < other.quantity


def contributor_html(entry, names, label, side, selected):
    """Compact only explicit recipe equations that contain the selected product."""
    if not isinstance(entry, dict) or not isinstance(entry.get("recipe"), str) or not entry["recipe"]:
        return escape(label)

    def lookup(field):
        key = entry.get(field)
        if isinstance(key, str) and key:
            return str(names.get(key) or key)
        return ""

    recipe = lookup("recipe")
    machine = lookup("machine")
    text = escape(recipe)
    if recipe.count("→") == 1:
        inputs, outputs = ([part.strip() for part in half.split(" + ")] for half in recipe.split("→"))
        relevant = inputs if side == "consumed" else outputs
        if all(inputs + outputs) and selected.casefold() in {name.casefold() for name in relevant}:
            if side == "consumed":
                text = f"→ <b>{escape(outputs[0])}</b>"
                if len(outputs) > 1:
                    text += f' <span style="color:#aebdc8">({escape(", ".join(outputs[1:]))})</span>'
            else:
                text = escape(" + ".join(inputs)) + " →"
    if machine:
        text += f'<br><span style="font-size:13px;color:#aebdc8">{escape(machine)}</span>'
    return f'<span title="{escape(recipe)}">{text}</span>'


def source_section(source, key, side, period, selected, dumped):
    products = source.get("products") if isinstance(source, dict) else None
    product = products.get(key) if isinstance(products, dict) else None
    group = product.get(side) if isinstance(product, dict) else None
    names = source.get("names") if isinstance(source, dict) else None
    names = names if isinstance(names, dict) else {}
    result = attribution(group, names, dumped)
    html = [f'<p style="color:#ffbb54"><b>{escape(period)}</b> &nbsp; • &nbsp; Total {show(result.total)}</p>']
    if result.rows:
        html.append('<table width="100%" cellspacing="0" cellpadding="4">'
                    '<tr style="color:#aebdc8"><td>Contributor</td>'
                    '<td align="right">Amount</td><td align="right">Share</td></tr>')
        for entry, (label, quantity, share) in zip(group["rows"], result.rows):
            contributor = contributor_html(entry, names, label, side, selected)
            html.append(f'<tr><td>{contributor}</td><td align="right">{show(quantity)}</td>'
                        f'<td align="right" style="color:#79d7c6">{share}</td></tr>')
        html.append('</table>')
    if result.warning:
        html.append(f'<p style="color:#aebdc8">{escape(result.warning)}</p>')
    return "".join(html)


class Island(QWidget):
    def __init__(self):
        super().__init__()
        self.setStyleSheet("""
            QTabBar::tab {padding:6px 9px;}
            QTableWidget, QTextEdit {background:#192127; alternate-background-color:#1e282f;
                border:1px solid #344049; border-radius:6px; selection-background-color:#28534f;
                selection-color:white; padding:5px;}
            QHeaderView::section {background:#253039; color:#c5d4dc; padding:7px; border:none;}
            QTableWidget:focus {border-color:#819ca8;}
            QScrollBar:vertical { background:#11191e; width:10px; border-radius:5px; }
            QScrollBar::handle:vertical { background:#566874; min-height:26px; border-radius:5px; }
            QScrollBar::handle:vertical:hover { background:#8096a3; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
            QTableWidget::item {padding:4px;}
            QTableWidget::item:selected {background:#22584f; color:#ffffff;}
        """)
        self.pending_positions = None
        self.monthly = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(10)
        meta = QHBoxLayout()
        self.mode = heading("", "live")
        meta.addWidget(self.mode)
        self.source = heading("", "muted")
        self.source.setWordWrap(True)
        self.age = heading("", "muted")
        meta.addWidget(self.source, 1)
        meta.addWidget(self.age)
        layout.addLayout(meta)
        layout.addWidget(heading("INSPECTION PRIORITIES"))
        self.alerts = Priorities()
        self.alerts.setReadOnly(True)
        self.alerts.setAcceptDrops(False)
        self.alerts.setAccessibleName("Inspection priorities")
        self.alerts.setMinimumHeight(116)
        layout.addWidget(self.alerts, 2)
        toolbar = QHBoxLayout()
        self.count = heading("")
        toolbar.setSpacing(14)
        self.search = QLineEdit()
        self.search.setAcceptDrops(False)
        self.search.setPlaceholderText("Find by name or ID")
        self.search.setAccessibleName("Find a resource")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        toolbar.addWidget(self.count)
        toolbar.addWidget(self.search, 1)
        body = QGridLayout()
        body.setColumnStretch(0, 3)
        body.setColumnStretch(1, 2)
        body.setHorizontalSpacing(16)
        body.addLayout(toolbar, 0, 0)
        layout.addLayout(body, 5)
        self.products = table(["Resource", "Stored", "Total", "Made", "Used"])
        self.products.setAccessibleName("Resources")
        self.products.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.products.setColumnWidth(0, 185)
        self.products.horizontalHeader().setSectionsClickable(True)
        self.products.setSortingEnabled(True)
        self.products.sortItems(0)
        body.addWidget(self.products, 1, 0)
        self.title = heading("", "brand")
        self.title.setWordWrap(True)
        body.addWidget(self.title, 0, 1)
        self.history = table(["Month", "Made", "Used", "Dumped"])
        self.history.setAccessibleName("Completed month history")
        self.history.setSelectionMode(QAbstractItemView.NoSelection)
        self.views = QTabBar()
        self.views.setAccessibleName("Resource details")
        for name in ("History", "Production", "Consumption"):
            self.views.addTab(name)
        self.breakdown = QTextEdit()
        self.breakdown.setReadOnly(True)
        self.breakdown.setAcceptDrops(False)
        self.breakdown.setAccessibleName("Resource contributors")
        self.breakdown.hide()
        details = QVBoxLayout()
        details.addWidget(self.views)
        details.addWidget(self.history)
        details.addWidget(self.breakdown)
        body.addLayout(details, 1, 1)
        self.views.currentChanged.connect(self.show_details)
        self.period = heading("", "muted")
        self.period.setWordWrap(True)
        layout.addWidget(self.period)
        self.search.textChanged.connect(self.filter_products)
        self.products.itemSelectionChanged.connect(self.select_product)
        self.products.horizontalHeader().sortIndicatorChanged.connect(self.reapply_filter)

    def reapply_filter(self):
        if self.search.text():
            self.filter_products()

    def selected_id(self):
        selection = self.products.selectionModel().selectedRows()
        if selection:
            return self.products.item(selection[0].row(), 0).data(Qt.UserRole)

    def populate(self, data, source, refreshing):
        selected = self.selected_id() if refreshing else None
        positions = (0, 0, 0, 0)
        if refreshing:
            positions = self.pending_positions or tuple(
                view.verticalScrollBar().value() for view in (self.alerts, self.products, self.history, self.breakdown)
            )
        # Validate and prepare the complete replacement before mutating visible widgets.
        messages, checks = findings(data)
        stats = data["stats"]["products"]
        catalog = data.get("products")
        entries = catalog.get("products") if isinstance(catalog, dict) else None
        if not isinstance(entries, (list, type(None))):
            raise ValueError("Invalid product catalog")
        names = {p["id"]: p.get("name") or p["id"] for p in entries or []
                 if isinstance(p, dict) and isinstance(p.get("id"), str)}
        monthly = data["history_monthly"]["products"]
        current_date, months = game_dates(data["game"]["date"], count=6)
        months = [month for month in months if month != "—"]
        rows = []
        for key, values in stats.items():
            name = str(names.get(key, key.removeprefix("Product_")))
            history = monthly.get(key)
            if not months or not isinstance(history, dict):
                history = {}
            if not isinstance(values, dict):
                values = {}
            rows.append((key, name, [number(values.get("stored")), number(values.get("quantity")),
                                     closed(history.get("produced"), 1), closed(history.get("consumed"), 1)]))

        self.months, self.monthly = months, monthly
        self.last_sources = data.get("sources")
        self.current_sources = data.get("sources_current")
        self.current_date = current_date
        self.capture_label = source
        mode, _, details = source.partition("    •    ")
        self.mode.setText(mode)
        self.mode.setStyleSheet("color:#62cbbb" if mode == "LIVE" else "color:#ffbb54")
        self.source.setText("•    " + details)
        self.alerts.set_findings(messages)
        period = self.months[-1] if self.months else "no completed month"
        self.period.setText(f"Stored and total at capture   •   Made and used: {period}   •   "
                            "Island inventory cannot confirm local delivery.")
        if not refreshing:
            with QSignalBlocker(self.search):
                self.search.clear()
        with QSignalBlocker(self.products):
            self.products.setSortingEnabled(False)
            self.products.setRowCount(0)
            self.products.setRowCount(len(stats))
            for row, (key, name, numbers) in enumerate(rows):
                item = QTableWidgetItem(name)
                item.setData(Qt.UserRole, key)
                item.setToolTip(f"{name} ({key})")
                self.products.setItem(row, 0, item)
                for col, value in enumerate(numbers, 1):
                    self.products.setItem(row, col, Quantity(value))
            self.products.setSortingEnabled(True)
        self.filter_products(preferred=selected)
        # Hidden tables can reset their scroll range when Qt lays them out on show.
        self.pending_positions = positions if refreshing and not self.isVisible() else None
        self.restore_positions(positions)
        return {key: (name, values[1], values[0]) for key, name, values in rows}, checks

    def showEvent(self, event):
        super().showEvent(event)
        if self.pending_positions is not None:
            self.restore_positions(self.pending_positions)
            self.pending_positions = None

    def restore_positions(self, positions):
        for view, position in zip((self.alerts, self.products, self.history, self.breakdown), positions):
            if isinstance(view, QTableWidget):
                view.doItemsLayout()
            view.verticalScrollBar().setValue(position)

    def filter_products(self, text=None, preferred=None):
        query = self.search.text().casefold().strip()
        selected = preferred or self.selected_id()
        first = match = None
        count = 0
        with QSignalBlocker(self.products):
            for row in range(self.products.rowCount()):
                item = self.products.item(row, 0)
                key = item.data(Qt.UserRole).casefold()
                visible = (query in item.text().casefold() or query == key
                           or query in key.removeprefix("product_"))
                self.products.setRowHidden(row, not visible)
                if visible:
                    count += 1
                    if first is None:
                        first = row
                    if selected == item.data(Qt.UserRole):
                        match = row
            self.products.clearSelection()
            if first is not None:
                self.products.selectRow(first if match is None else match)
        self.count.setText(f"RESOURCES    {count} / {self.products.rowCount()}")
        self.select_product()

    def select_product(self):
        key = self.selected_id()
        self.history.setRowCount(0)
        if key is None:
            self.title.setText("No matching resources")
            self.breakdown.clear()
            return
        self.title.setText(self.products.item(self.products.selectionModel().selectedRows()[0].row(), 0).text())
        self.show_details()
        history = self.monthly.get(key)
        if not isinstance(history, dict):
            history = {}
        self.history.setRowCount(len(self.months))
        for row, month in enumerate(self.months):
            self.history.setItem(row, 0, QTableWidgetItem(month))
            for col, field in enumerate(("produced", "consumed", "dumped"), 1):
                self.history.setItem(row, col, Quantity(closed(history.get(field), len(self.months) - row)))

    def show_details(self):
        index = self.views.currentIndex()
        if index == 0:
            self.breakdown.hide()
            self.history.show()
        else:
            self.history.hide()
            self.breakdown.show()
        self.breakdown.clear()
        key = self.selected_id()
        if not index or key is None:
            return
        side = "produced" if index == 1 else "consumed"
        history = self.monthly.get(key)
        last = (source_section(self.last_sources, key, side, self.months[-1] + " · Complete",
                               self.title.text(), dumped_for_period(history, "sources", side))
                if self.months else "<p>No completed month yet.</p>")
        current = source_section(self.current_sources, key, side, "Partial through " + self.current_date,
                                 self.title.text(), dumped_for_period(history, "sources_current", side))
        self.breakdown.setHtml(last + current)
