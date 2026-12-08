from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QObject, QThread, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from modules.inventory_decision_service import (
    get_active_branches,
    get_inventory_decisions,
    take_expiry_action,
)
from modules.warehouse_service import (
    create_restock_request,
    get_active_suppliers,
    get_restock_plan,
)


class DecisionLoader(QObject):
    """Run the potentially expensive MongoDB analysis outside the UI thread."""

    finished = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, branch_id, search_text: str) -> None:
        super().__init__()
        self.branch_id = branch_id
        self.search_text = search_text

    @pyqtSlot()
    def run(self) -> None:
        try:
            result = get_inventory_decisions(
                branch_id=self.branch_id,
                search_text=self.search_text,
            )
            if result.get("error"):
                raise RuntimeError(result["error"])
            self.finished.emit(result)
        except Exception as error:
            self.failed.emit(str(error))


class InventoryDecisionWindow(QWidget):
    """Read-only inventory recommendations for managers."""

    stock_transfer_requested = pyqtSignal(object)

    def __init__(
        self,
        parent: QWidget | None = None,
        manager_name: str = "Manager",
    ) -> None:
        super().__init__(parent)
        self.manager_name = manager_name
        self.summary_labels: dict[str, QLabel] = {}
        self.page_size = 50
        self.pages = {
            "expiry": 1,
            "restock": 1,
        }
        self.result: dict | None = None
        self.loader_thread: QThread | None = None
        self.loader: DecisionLoader | None = None
        self.setup_ui()
        self.load_branches()
        QTimer.singleShot(0, self.refresh_decisions)

    def setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("🧠 Inventory Decision Support")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Clear expiry alerts and stock-based restock recommendations."
        )
        subtitle.setObjectName("pageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        for key, icon, label in (
            ("low_stock", "⚠️", "Low Stock"),
            ("out_of_stock", "⛔", "Out of Stock"),
            ("near_expiry", "⏳", "Near Expiry"),
            ("expired", "❌", "Expired"),
            ("restock_needed", "🛒", "Restock Needed"),
        ):
            cards.addWidget(self._summary_card(key, icon, label))
        root.addLayout(cards)

        filter_bar = QFrame()
        filter_bar.setObjectName("filterBar")
        filters = QHBoxLayout(filter_bar)
        filters.setContentsMargins(14, 10, 14, 10)
        filters.setSpacing(10)

        self.branch_combo = QComboBox()
        self.branch_combo.setMinimumWidth(210)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "🔍 Search medicine, code, or branch..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.returnPressed.connect(self.refresh_decisions)
        refresh_button = QPushButton("🔄  Refresh")
        refresh_button.setObjectName("primaryButton")
        refresh_button.clicked.connect(self.refresh_decisions)

        filters.addWidget(QLabel("Branch:"))
        filters.addWidget(self.branch_combo)
        filters.addWidget(self.search_input, 1)
        filters.addWidget(refresh_button)
        root.addWidget(filter_bar)

        self.tabs = QTabWidget()
        self.expiry_table = self._table(
            [
                "Status", "Location", "Code", "Medicine", "Unit",
                "Batch", "Expiry Date", "Affected Qty", "Recommended Action",
                "Action",
            ]
        )
        expiry_header = self.expiry_table.horizontalHeader()
        expiry_header.setStretchLastSection(False)
        expiry_header.setSectionResizeMode(8, QHeaderView.ResizeMode.Stretch)
        expiry_header.setSectionResizeMode(9, QHeaderView.ResizeMode.Fixed)
        self.expiry_table.setColumnWidth(9, 112)
        self.restock_table = self._table(
            [
                "Status", "Branch", "Code", "Medicine", "Unit",
                "Current Qty", "Minimum", "Recommended Qty",
                "Take Action", "Recommended Action",
            ]
        )
        restock_header = self.restock_table.horizontalHeader()
        restock_header.setStretchLastSection(False)
        restock_header.setSectionResizeMode(8, QHeaderView.ResizeMode.Fixed)
        self.restock_table.setColumnWidth(8, 118)
        restock_header.setSectionResizeMode(9, QHeaderView.ResizeMode.Stretch)
        self.tabs.addTab(self.expiry_table, "⏳  Expiry Alerts")
        self.tabs.addTab(self.restock_table, "🛒  Restock Recommendations")
        self.tabs.currentChanged.connect(self._tab_changed)

        self.pagination_hint = QLabel("Displaying a maximum of 50 records per page")
        self.pagination_hint.setObjectName("paginationHint")
        root.addWidget(self.pagination_hint)
        root.addWidget(self.tabs, 1)

        page_bar = QHBoxLayout()
        page_bar.addStretch()
        self.previous_button = QPushButton("◀  Previous")
        self.previous_button.setObjectName("pageButton")
        self.previous_button.clicked.connect(self.previous_page)
        self.page_label = QLabel("Page 1 of 1 • 0 records")
        self.page_label.setObjectName("pageLabel")
        self.next_button = QPushButton("Next  ▶")
        self.next_button.setObjectName("pageButton")
        self.next_button.clicked.connect(self.next_page)
        page_bar.addWidget(self.previous_button)
        page_bar.addWidget(self.page_label)
        page_bar.addWidget(self.next_button)
        page_bar.addStretch()
        root.addLayout(page_bar)

        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("statusLabel")
        root.addWidget(self.status_label)

        self.setStyleSheet(
            """
            QWidget { background-color: #F4F7FA; color: #17324D; }
            QLabel#pageTitle { font-size: 25px; font-weight: 700; color: #17324D; }
            QLabel#pageSubtitle { color: #64748B; font-size: 12px; }
            QFrame#summaryCard, QFrame#filterBar {
                background: white; border: 1px solid #E2E8F0; border-radius: 9px;
            }
            QFrame#summaryCard[cardType="low_stock"] {
                background: #fff4df; border: 1px solid #f0bf69;
            }
            QFrame#summaryCard[cardType="out_of_stock"] {
                background: #fde8e7; border: 1px solid #e28b86;
            }
            QFrame#summaryCard[cardType="near_expiry"] {
                background: #fff9d9; border: 1px solid #e5ce66;
            }
            QFrame#summaryCard[cardType="expired"] {
                background: #f8dddd; border: 1px solid #c76b6b;
            }
            QFrame#summaryCard[cardType="restock_needed"] {
                background: #e8f1fb; border: 1px solid #7ba9d6;
            }
            QLabel#cardIcon { font-size: 19px; }
            QLabel#cardTitle { color: #64748B; font-size: 11px; }
            QLabel#cardValue { color: #16324F; font-size: 23px; font-weight: 700; }
            QLineEdit, QComboBox {
                background: white; border: 1px solid #CBD5E1; border-radius: 6px;
                padding: 7px 9px; min-height: 20px;
            }
            QPushButton#primaryButton {
                background: #168C8C; color: white; border: none;
                border-radius: 6px; padding: 8px 16px; font-weight: 600;
            }
            QPushButton#primaryButton:hover { background: #1F6F8B; }
            QPushButton#primaryButton:pressed { background: #107070; }
            QPushButton#actionButton, QPushButton#dangerActionButton {
                color: white; border: none; border-radius: 5px;
                padding: 5px 10px; font-weight: 600;
            }
            QPushButton#actionButton { background: #168C8C; }
            QPushButton#actionButton:hover { background: #107070; }
            QPushButton#dangerActionButton { background: #C73B3B; }
            QPushButton#dangerActionButton:hover { background: #A92F2F; }
            QPushButton#pageButton {
                background: white; color: #16324F; border: 1px solid #CBD5E1;
                border-radius: 5px; padding: 5px 12px;
            }
            QPushButton#pageButton:hover { background: #EEF3F7; }
            QPushButton#pageButton:pressed { background: #CBE6EA; }
            QPushButton#pageButton:disabled { color: #94A3B8; }
            QLabel#pageLabel { color: #64748B; min-width: 170px; qproperty-alignment: AlignCenter; }
            QLabel#paginationHint {
                color: #168C8C; font-size: 11px; font-weight: 600;
            }
            QTabWidget::pane {
                background: white; border: 1px solid #CBD5E1; border-radius: 6px;
            }
            QTabBar::tab {
                background: #EEF3F7; color: #16324F; padding: 9px 16px;
                margin-right: 2px; border-top-left-radius: 6px;
                border-top-right-radius: 6px;
            }
            QTabBar::tab:selected { background: #168C8C; color: white; }
            QTabBar::tab:hover:!selected { background: #CBE6EA; }
            QTableWidget {
                background: white; alternate-background-color: #F8FAFC;
                border: none; gridline-color: #D9EEF0; selection-background-color: #CBE6EA;
            }
            QHeaderView::section {
                background: #168C8C; color: white; border: none;
                border-right: 1px solid #1F6F8B; padding: 8px; font-weight: 600;
            }
            QLabel#statusLabel { color: #64748B; font-size: 11px; }
            """
        )

    def _summary_card(self, key: str, icon: str, title: str) -> QFrame:
        card = QFrame()
        card.setObjectName("summaryCard")
        card.setProperty("cardType", key)
        card.setMinimumHeight(82)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(13, 10, 13, 10)
        icon_label = QLabel(icon)
        icon_label.setObjectName("cardIcon")
        text_layout = QVBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        value_label = QLabel("0")
        value_label.setObjectName("cardValue")
        self.summary_labels[key] = value_label
        text_layout.addWidget(title_label)
        text_layout.addWidget(value_label)
        layout.addWidget(icon_label)
        layout.addLayout(text_layout)
        layout.addStretch()
        return card

    def _table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setSortingEnabled(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(34)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def load_branches(self) -> None:
        selected = self.branch_combo.currentData()
        self.branch_combo.blockSignals(True)
        self.branch_combo.clear()
        self.branch_combo.addItem("All Branches", None)
        for branch in get_active_branches():
            label = (
                f"{branch.get('branch_code', '')} - "
                f"{branch.get('branch_name', '')}"
            ).strip(" -")
            self.branch_combo.addItem(label, branch.get("branch_id"))
        index = self.branch_combo.findData(selected)
        self.branch_combo.setCurrentIndex(max(index, 0))
        self.branch_combo.blockSignals(False)

    @staticmethod
    def _text(value) -> str:
        if value is None:
            return "—"
        if isinstance(value, float):
            return f"{value:,.2f}"
        if isinstance(value, datetime):
            return value.astimezone().strftime("%Y-%m-%d")
        return str(value)

    def _fill(self, table: QTableWidget, rows: list[dict], keys: list[str]) -> None:
        table.setUpdatesEnabled(False)
        table.setSortingEnabled(False)
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            background, foreground = self._row_colors(row)
            for column, key in enumerate(keys):
                if key == "__action__":
                    button = QPushButton("Take Action")
                    button.setObjectName(
                        "dangerActionButton"
                        if row.get("status") == "Expired"
                        else "actionButton"
                    )
                    button.setToolTip(
                        "Handle this expired batch"
                        if row.get("status") == "Expired"
                        else "View the recommended near-expiry action"
                    )
                    button.clicked.connect(
                        lambda _checked=False, selected=dict(row):
                        self._take_expiry_action(selected)
                    )
                    table.setCellWidget(row_index, column, button)
                    continue
                if key == "__transfer_action__":
                    needs_stock = int(
                        row.get("recommended_quantity") or 0
                    ) > 0
                    button = QPushButton("Take Action" if needs_stock else "Monitor")
                    button.setObjectName("actionButton")
                    button.setToolTip(
                        "Open Stock Transfer with this medicine and branch prepared"
                        if needs_stock
                        else "No transfer is required yet; continue monitoring stock"
                    )
                    button.clicked.connect(
                        lambda _checked=False, selected=dict(row):
                        self._take_restock_action(selected)
                    )
                    table.setCellWidget(row_index, column, button)
                    continue
                value = row.get(key)
                if key == "days_remaining":
                    value = "No recent sales" if value is None else f"{value:.1f}"
                item = QTableWidgetItem(self._text(value))
                item.setToolTip(item.text())
                if background is not None:
                    item.setBackground(QBrush(background))
                if foreground is not None:
                    item.setForeground(QBrush(foreground))
                if isinstance(value, (int, float)):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                table.setItem(row_index, column, item)
        table.setSortingEnabled(True)
        table.setUpdatesEnabled(True)

    @staticmethod
    def _row_colors(row: dict) -> tuple[QColor | None, QColor | None]:
        """Return soft, readable colors for each decision status."""

        status = str(
            row.get("status")
            or row.get("decision")
            or row.get("reason")
            or ""
        ).lower()
        colors = {
            "out of stock": ("#fde8e7", "#9f2923"),
            "expired": ("#f8dddd", "#8f1f1f"),
            "low stock": ("#fff1d6", "#9a5b00"),
            "near expiry": ("#fff8cf", "#776000"),
            "fast moving": ("#e6f1fb", "#245f91"),
            "slow moving": ("#e7f5e9", "#2f6f3d"),
            "no sales": ("#EEF3F7", "#64748B"),
            "normal": ("#eef7ef", "#356943"),
            "near minimum": ("#fff8cf", "#776000"),
        }
        selected = colors.get(status)
        if selected is None:
            if "out of stock" in status:
                selected = colors["out of stock"]
            elif "below minimum" in status:
                selected = colors["low stock"]
            elif "demand-based" in status:
                selected = ("#e8f1fb", "#245f91")
        if selected is None:
            return None, None
        return QColor(selected[0]), QColor(selected[1])

    def _current_section(self) -> str:
        return ("expiry", "restock")[self.tabs.currentIndex()]

    def _current_table_and_keys(self):
        section = self._current_section()
        definitions = {
            "expiry": (
                self.expiry_table,
                [
                    "status", "location", "medicine_code", "medicine_name",
                    "unit", "batch_number", "expiry_date",
                    "affected_quantity", "recommended_action",
                    "__action__",
                ],
            ),
            "restock": (
                self.restock_table,
                [
                    "status", "branch", "medicine_code",
                    "medicine_name", "unit",
                    "current_quantity", "minimum_stock",
                    "recommended_quantity", "__transfer_action__",
                    "recommended_action",
                ],
            ),
        }
        return section, definitions[section]

    def _take_expiry_action(self, row: dict) -> None:
        if row.get("status") != "Expired":
            if row.get("source") == "warehouse":
                self._request_stock_transfer(row)
                return
            QMessageBox.information(
                self,
                "Near-Expiry Action",
                "This batch is still usable. The Sales module already issues it "
                "first through FEFO.\n\nTo move it to a busier branch, use Stock "
                "Transfer. This alert remains until the batch is sold, transferred, "
                "or reaches zero stock.",
            )
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Take Action on Expired Batch")
        dialog.setMinimumWidth(480)
        layout = QVBoxLayout(dialog)

        heading = QLabel(
            f"{row.get('medicine_name', '')}  •  Batch {row.get('batch_number', '')}"
        )
        heading.setStyleSheet("font-size: 16px; font-weight: 700; color: #17324D;")
        details = QLabel(
            f"Location: {row.get('location', '')}\n"
            f"Expired: {self._text(row.get('expiry_date'))}\n"
            f"Available affected quantity: {row.get('affected_quantity', 0)}"
        )
        details.setStyleSheet("color: #64748B;")
        layout.addWidget(heading)
        layout.addWidget(details)

        form = QFormLayout()
        action_combo = QComboBox()
        action_combo.addItems(["Quarantine", "Dispose", "Return to Supplier"])
        quantity_input = QSpinBox()
        maximum = max(int(row.get("affected_quantity") or 0), 1)
        quantity_input.setRange(1, maximum)
        quantity_input.setValue(maximum)
        reason_input = QTextEdit()
        reason_input.setPlaceholderText(
            "Required: e.g. Expired stock removed from dispensing shelf"
        )
        reason_input.setMaximumHeight(90)
        form.addRow("Action:", action_combo)
        form.addRow("Quantity:", quantity_input)
        form.addRow("Reason:", reason_input)
        layout.addLayout(form)

        note = QLabel(
            "The quantity will become unavailable for sale or transfer. "
            "The batch and action history will not be deleted."
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            "background: #FFF1F1; color: #8F1F1F; border: 1px solid #E8B4B4; "
            "border-radius: 5px; padding: 8px;"
        )
        layout.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        reason = reason_input.toPlainText().strip()
        if not reason:
            QMessageBox.warning(self, "Reason Required", "Please enter a reason.")
            return

        action = action_combo.currentText()
        quantity = quantity_input.value()
        confirmation = QMessageBox.question(
            self,
            "Confirm Expiry Action",
            f"Mark {quantity} unit(s) of batch {row.get('batch_number', '')} "
            f"as {action.lower()}?\n\nThis stock will no longer be available.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return

        success, message = take_expiry_action(
            row,
            action,
            quantity,
            reason,
            self.manager_name,
        )
        if success:
            QMessageBox.information(self, "Action Completed", message)
            self.refresh_decisions()
        else:
            QMessageBox.critical(self, "Action Failed", message)

    def _request_stock_transfer(self, row: dict) -> None:
        context = dict(row)
        context["status"] = (
            row.get("status")
            or row.get("alert")
            or "Stock recommendation"
        )
        self.stock_transfer_requested.emit(context)

    def _take_restock_action(self, row: dict) -> None:
        recommended = int(row.get("recommended_quantity") or 0)
        if recommended <= 0:
            QMessageBox.information(
                self,
                "Monitor Stock",
                "This medicine is near its minimum level but does not require "
                "a transfer yet. Continue monitoring sales and stock quantity.",
            )
            return

        plan = get_restock_plan(row.get("medicine_id"), recommended)
        if plan.get("error"):
            QMessageBox.critical(
                self,
                "Warehouse Check Failed",
                f"Could not check warehouse stock.\n\n{plan['error']}",
            )
            return

        available = int(plan.get("available_quantity") or 0)
        shortage = int(plan.get("shortage_quantity") or 0)
        if shortage <= 0:
            self._request_stock_transfer(row)
            return

        if available > 0:
            answer = QMessageBox.question(
                self,
                "Warehouse Stock Is Insufficient",
                f"Recommended quantity: {recommended}\n"
                f"Usable warehouse stock: {available}\n"
                f"Supplier shortage: {shortage}\n\n"
                "Create a supplier restock request for the shortage?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._request_stock_transfer(
                    {**row, "recommended_quantity": available}
                )
                return

        self._open_restock_request_dialog(row, shortage)

    def _open_restock_request_dialog(
        self,
        row: dict,
        shortage_quantity: int,
    ) -> None:
        suppliers = get_active_suppliers()
        dialog = QDialog(self)
        dialog.setWindowTitle("Create Supplier Restock Request")
        dialog.setMinimumWidth(520)
        layout = QVBoxLayout(dialog)

        heading = QLabel(
            f"{row.get('medicine_name', '')} • {row.get('branch', '')}"
        )
        heading.setStyleSheet(
            "font-size: 16px; font-weight: 700; color: #17324D;"
        )
        detail = QLabel(
            f"Current branch stock: {row.get('current_quantity', 0)}\n"
            f"Minimum stock: {row.get('minimum_stock', 0)}\n"
            f"Quantity to request from supplier: {shortage_quantity}"
        )
        detail.setStyleSheet("color: #64748B;")
        layout.addWidget(heading)
        layout.addWidget(detail)

        form = QFormLayout()
        supplier_combo = QComboBox()
        supplier_combo.addItem("Select later", None)
        for supplier in suppliers:
            supplier_combo.addItem(
                f"{supplier.get('supplier_code', '')} - "
                f"{supplier.get('supplier_name', '')}",
                supplier.get("supplier_id"),
            )
        quantity_input = QSpinBox()
        quantity_input.setRange(1, 1_000_000)
        quantity_input.setValue(max(shortage_quantity, 1))
        reason_input = QTextEdit()
        reason_input.setMaximumHeight(90)
        reason_input.setPlainText(
            str(row.get("reason") or "Warehouse stock is insufficient.")
        )
        form.addRow("Preferred Supplier:", supplier_combo)
        form.addRow("Request Quantity:", quantity_input)
        form.addRow("Reason:", reason_input)
        layout.addLayout(form)

        note = QLabel(
            "Creating this request does not increase stock. The alert remains "
            "until usable stock is transferred to the affected branch."
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            "background: #E8F1FB; color: #245F91; border: 1px solid #A9C8E5; "
            "border-radius: 5px; padding: 8px;"
        )
        layout.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        reason = reason_input.toPlainText().strip()
        if not reason:
            QMessageBox.warning(
                self,
                "Reason Required",
                "Please enter a reason for this restock request.",
            )
            return

        success, message = create_restock_request(
            {
                "medicine_id": row.get("medicine_id"),
                "branch_id": row.get("branch_id"),
                "supplier_id": supplier_combo.currentData(),
                "requested_quantity": quantity_input.value(),
                "reason": reason,
                "requested_by": self.manager_name,
            }
        )
        if success:
            QMessageBox.information(self, "Request Created", message)
            self.refresh_decisions()
        else:
            QMessageBox.critical(self, "Request Not Created", message)

    def _render_current_page(self) -> None:
        section, (table, keys) = self._current_table_and_keys()
        rows = self.result.get(section, []) if self.result else []
        total_rows = len(rows)
        total_pages = max(1, (total_rows + self.page_size - 1) // self.page_size)
        page = min(max(self.pages[section], 1), total_pages)
        self.pages[section] = page
        start = (page - 1) * self.page_size
        self._fill(table, rows[start:start + self.page_size], keys)
        self.page_label.setText(
            f"Page {page} of {total_pages} • {total_rows:,} records"
        )
        self.previous_button.setEnabled(page > 1)
        self.next_button.setEnabled(page < total_pages)

    def _tab_changed(self, _index: int) -> None:
        self._render_current_page()

    def previous_page(self) -> None:
        section = self._current_section()
        if self.pages[section] > 1:
            self.pages[section] -= 1
            self._render_current_page()

    def next_page(self) -> None:
        section = self._current_section()
        rows = self.result.get(section, []) if self.result else []
        total_pages = max(1, (len(rows) + self.page_size - 1) // self.page_size)
        if self.pages[section] < total_pages:
            self.pages[section] += 1
            self._render_current_page()

    def refresh_decisions(self) -> None:
        if self.loader_thread and self.loader_thread.isRunning():
            return

        self.status_label.setText("🔄 Analyzing inventory and 90-day sales...")
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)

        self.loader_thread = QThread(self)
        self.loader = DecisionLoader(
            self.branch_combo.currentData(),
            self.search_input.text(),
        )
        self.loader.moveToThread(self.loader_thread)
        self.loader_thread.started.connect(self.loader.run)
        self.loader.finished.connect(self._analysis_finished)
        self.loader.failed.connect(self._analysis_failed)
        self.loader.finished.connect(self.loader_thread.quit)
        self.loader.failed.connect(self.loader_thread.quit)
        self.loader_thread.finished.connect(self.loader.deleteLater)
        self.loader_thread.finished.connect(self.loader_thread.deleteLater)
        self.loader_thread.finished.connect(self._loader_stopped)
        self.loader_thread.start()

    @pyqtSlot(object)
    def _analysis_finished(self, result: dict) -> None:
        self.result = result
        self.pages = {key: 1 for key in self.pages}
        for key, label in self.summary_labels.items():
            label.setText(str(result["summary"].get(key, 0)))
        self._render_current_page()
        generated = result["generated_at"].strftime("%Y-%m-%d %H:%M")
        self.status_label.setText(
            f"✅ Updated {generated} • Showing 50 records per page • Based on "
            f"the last {result['analysis_days']} days of completed sales"
        )

    @pyqtSlot(str)
    def _analysis_failed(self, error: str) -> None:
        self.status_label.setText("Could not load inventory decisions.")
        QMessageBox.critical(
            self,
            "Inventory Decision Error",
            f"Could not analyze inventory.\n\n{error}",
        )

    def _loader_stopped(self) -> None:
        self.loader = None
        self.loader_thread = None
