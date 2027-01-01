"""Island overview and product history for the dashboard's current capture."""
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from coi import metrics
from diagnostics import Processes, diagnostics
from maintenance import game_dates, show


def findings(data):
    try:
        rows = sorted(metrics(data), key=lambda r: r["name"].casefold())
        if not rows:
            return ["No product statistics in this capture."]
        results = diagnostics(rows, Processes(data), full=True, findings_only=True)
    except (KeyError, TypeError, IndexError, ValueError, AttributeError, ArithmeticError):
        return ["Ranked checks unavailable. This capture has incomplete or invalid product data."]
    messages = results or ["No priority exceptions detected by the available checks."]
    if any("dumped" not in row["history"] for row in rows):
        messages = ["Limited history. Disposal checks may be incomplete.", *messages]
    return messages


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


def table(columns):
    widget = QTableWidget(0, len(columns))
    widget.setHorizontalHeaderLabels(columns)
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
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setToolTip(self.text())

    def __lt__(self, other):
        if self.quantity is None or other.quantity is None:
            descending = self.tableWidget().horizontalHeader().sortIndicatorOrder() == Qt.DescendingOrder
            return (self.quantity is None and other.quantity is not None if descending
                    else self.quantity is not None and other.quantity is None)
        return self.quantity < other.quantity


class Island(QWidget):
    def __init__(self):
        super().__init__()
        self.setStyleSheet("""
            QTableWidget, QTextEdit {background:#192127; alternate-background-color:#1e282f;
                border:1px solid #344049; border-radius:6px; selection-background-color:#28534f;
                selection-color:white; padding:5px;}
            QHeaderView::section {background:#253039; color:#c5d4dc; padding:7px; border:none;}
            QTableWidget::item {padding:4px;}
            QTableWidget::item:selected {background:#22584f; color:#ffffff;}
        """)
        self.monthly = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(10)
        meta = QHBoxLayout()
        self.source = heading("", "live")
        self.source.setWordWrap(True)
        self.age = heading("", "muted")
        meta.addWidget(self.source, 1)
        meta.addWidget(self.age)
        layout.addLayout(meta)
        layout.addWidget(heading("INSPECTION PRIORITIES"))
        self.alerts = QTextEdit()
        self.alerts.setReadOnly(True)
        self.alerts.setAcceptDrops(False)
        self.alerts.setAccessibleName("Inspection priorities")
        self.alerts.setMinimumHeight(88)
        layout.addWidget(self.alerts, 1)
        toolbar = QHBoxLayout()
        self.count = heading("")
        toolbar.addWidget(self.count)
        toolbar.addStretch()
        self.search = QLineEdit()
        self.search.setAcceptDrops(False)
        self.search.setPlaceholderText("Find by name or ID")
        self.search.setAccessibleName("Find a resource")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        toolbar.addWidget(self.search)
        layout.addLayout(toolbar)
        body = QHBoxLayout()
        layout.addLayout(body, 3)
        self.products = table(["Resource", "Stored", "Total", "Made", "Used"])
        self.products.setAccessibleName("Resources")
        self.products.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.products.setColumnWidth(0, 185)
        self.products.setSortingEnabled(True)
        self.products.sortItems(0)
        body.addWidget(self.products, 3)
        detail = QVBoxLayout()
        body.addLayout(detail, 2)
        self.title = heading("", "brand")
        self.title.setWordWrap(True)
        detail.addWidget(self.title)
        self.history = table(["Month", "Made", "Used", "Dumped"])
        self.history.setAccessibleName("Completed month history")
        self.history.setSelectionMode(QAbstractItemView.NoSelection)
        detail.addWidget(self.history)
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
        bars = [view.verticalScrollBar() for view in (self.alerts, self.products, self.history)]
        positions = [bar.value() if refreshing else 0 for bar in bars]
        # Validate and prepare the complete replacement before mutating visible widgets.
        messages = findings(data)
        stats = data["stats"]["products"]
        catalog = data.get("products")
        entries = catalog.get("products") if isinstance(catalog, dict) else None
        if not isinstance(entries, (list, type(None))):
            raise ValueError("Invalid product catalog")
        names = {p["id"]: p.get("name") or p["id"] for p in entries or []
                 if isinstance(p, dict) and isinstance(p.get("id"), str)}
        monthly = data["history_monthly"]["products"]
        _, months = game_dates(data["game"]["date"], count=6)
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
        self.source.setText(source)
        self.source.setStyleSheet("color:#62cbbb" if source.startswith("LIVE") else "color:#ffbb54")
        self.alerts.setPlainText("\n".join(messages))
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
        for view, bar, position in zip((self.alerts, self.products, self.history), bars, positions):
            if view is not self.alerts:
                view.doItemsLayout()
            bar.setValue(position)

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
            return
        self.title.setText(self.products.item(self.products.selectionModel().selectedRows()[0].row(), 0).text())
        history = self.monthly.get(key)
        if not isinstance(history, dict):
            history = {}
        self.history.setRowCount(len(self.months))
        for row, month in enumerate(self.months):
            self.history.setItem(row, 0, QTableWidgetItem(month))
            for col, field in enumerate(("produced", "consumed", "dumped"), 1):
                self.history.setItem(row, col, Quantity(closed(history.get(field), len(self.months) - row)))
