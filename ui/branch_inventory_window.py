import time
import math
from datetime import date, datetime, timedelta

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.branch_inventory_service import (
    get_active_branches,
    get_branch_inventory,
    get_branch_inventory_summary,
)


class BranchInventoryWindow(QWidget):
    """Display branch inventory with MongoDB pagination."""

    PAGE_SIZE = 10

    def __init__(
        self,
        current_branch_id: int | None = None,
    ) -> None:
        super().__init__()

        self.current_branch_id = current_branch_id
        self.inventory_records: list[dict] = []
        self.current_page = 1
        self.total_records = 0
        self.total_pages = 1
        self.focus_medicine_id: int | None = None
        self.focus_batch_number: str = ""

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(self.reset_and_load_inventory)

        self.setup_ui()
        self.load_branches()
        self.load_inventory()

    # =====================================================
    # UI
    # =====================================================

    def setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(22, 18, 22, 18)
        root_layout.setSpacing(12)

        title = QLabel("Branch Inventory")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "View medicine batches and available quantities "
            "at each pharmacy branch."
        )
        subtitle.setObjectName("pageSubtitle")

        root_layout.addWidget(title)
        root_layout.addWidget(subtitle)

        summary_layout = QHBoxLayout()
        summary_layout.setSpacing(15)

        self.medicine_value = QLabel("0")
        self.batch_value = QLabel("0")
        self.quantity_value = QLabel("0")
        self.low_stock_value = QLabel("0")
        self.expired_value = QLabel("0")

        summary_layout.addWidget(
            self.create_summary_card("Total Medicines", self.medicine_value)
        )
        summary_layout.addWidget(
            self.create_summary_card("Total Batches", self.batch_value)
        )
        summary_layout.addWidget(
            self.create_summary_card("Total Quantity", self.quantity_value)
        )
        summary_layout.addWidget(
            self.create_summary_card("Low Stock", self.low_stock_value)
        )
        summary_layout.addWidget(
            self.create_summary_card("Expired", self.expired_value)
        )

        root_layout.addLayout(summary_layout)
        root_layout.addWidget(self.create_inventory_card(), 1)

        self.apply_styles()

    def create_summary_card(
        self,
        title_text: str,
        value_label: QLabel,
    ) -> QFrame:
        card = QFrame()
        card.setObjectName("summaryCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(5)

        title = QLabel(title_text)
        title.setObjectName("summaryTitle")
        value_label.setObjectName("summaryValue")

        layout.addWidget(title)
        layout.addWidget(value_label)

        return card

    def create_inventory_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 18)
        layout.setSpacing(15)

        top_layout = QHBoxLayout()

        section_title = QLabel("Branch Stock List")
        section_title.setObjectName("sectionTitle")

        self.result_count_label = QLabel("0 matching batches")
        self.result_count_label.setObjectName("mutedLabel")

        top_layout.addWidget(section_title)
        top_layout.addStretch()
        top_layout.addWidget(self.result_count_label)

        layout.addLayout(top_layout)

        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(12)

        self.branch_combo = QComboBox()
        self.branch_combo.setMinimumWidth(230)
        self.branch_combo.currentIndexChanged.connect(
            self.reset_and_load_inventory
        )

        self.stock_status_combo = QComboBox()
        self.stock_status_combo.setMinimumWidth(155)
        self.stock_status_combo.addItem("All Stock Status", "All")
        self.stock_status_combo.addItem("Available", "Available")
        self.stock_status_combo.addItem("Low Stock", "Low Stock")
        self.stock_status_combo.addItem("Out of Stock", "Out of Stock")
        self.stock_status_combo.currentIndexChanged.connect(
            self.reset_and_load_inventory
        )

        self.expiry_status_combo = QComboBox()
        self.expiry_status_combo.setMinimumWidth(155)
        self.expiry_status_combo.addItem("All Expiry Status", "All")
        self.expiry_status_combo.addItem("Valid", "Valid")
        self.expiry_status_combo.addItem("Near Expiry", "Near Expiry")
        self.expiry_status_combo.addItem("Expired", "Expired")
        self.expiry_status_combo.currentIndexChanged.connect(
            self.reset_and_load_inventory
        )

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search medicine, code, batch, generic name, or branch..."
        )
        self.search_input.textChanged.connect(self.schedule_search)

        clear_button = QPushButton("Clear Filters")
        clear_button.setObjectName("secondaryButton")
        clear_button.clicked.connect(self.clear_filters)

        refresh_button = QPushButton("↻ Refresh")
        refresh_button.setObjectName("primaryButton")
        refresh_button.clicked.connect(self.refresh_inventory)

        filter_layout.addWidget(self.branch_combo)
        filter_layout.addWidget(self.stock_status_combo)
        filter_layout.addWidget(self.expiry_status_combo)
        filter_layout.addWidget(self.search_input, 1)
        filter_layout.addWidget(clear_button)
        filter_layout.addWidget(refresh_button)

        layout.addLayout(filter_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(13)
        self.table.setHorizontalHeaderLabels(
            [
                "Branch",
                "Code",
                "Medicine",
                "Generic",
                "Unit",
                "Batch",
                "Expiry",
                "Quantity",
                "Minimum Stock",
                "Purchase Price",
                "Selling Price",
                "Status",
                "Updated",
            ]
        )

        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.table.setCursor(Qt.CursorShape.PointingHandCursor)
        self.table.cellDoubleClicked.connect(self.show_batch_details)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        layout.addWidget(self.table, 1)

        pagination = QFrame()
        pagination.setObjectName("paginationBar")
        pagination_layout = QHBoxLayout(pagination)
        pagination_layout.setContentsMargins(0, 4, 0, 0)
        pagination_layout.setSpacing(10)

        self.previous_button = QPushButton("◀ Previous")
        self.previous_button.setObjectName("paginationButton")
        self.previous_button.clicked.connect(self.go_to_previous_page)

        self.showing_label = QLabel("Showing 0–0 of 0")
        self.showing_label.setObjectName("mutedLabel")

        self.page_label = QLabel("Page 1 of 1")
        self.page_label.setObjectName("pageLabel")

        self.next_button = QPushButton("Next ▶")
        self.next_button.setObjectName("paginationButton")
        self.next_button.clicked.connect(self.go_to_next_page)

        pagination_layout.addWidget(self.previous_button)
        pagination_layout.addWidget(self.showing_label)
        pagination_layout.addStretch()
        pagination_layout.addWidget(self.page_label)
        pagination_layout.addStretch()
        pagination_layout.addWidget(self.next_button)

        layout.addWidget(pagination)

        return card

    # =====================================================
    # Data loading
    # =====================================================

    def load_branches(self) -> None:
        selected_branch_id = self.branch_combo.currentData()

        self.branch_combo.blockSignals(True)
        self.branch_combo.clear()

        if self.current_branch_id is None:
            self.branch_combo.addItem("All Branches", None)

        branches = get_active_branches()
        selected_index = 0

        for branch in branches:
            display_text = (
                f"{branch['branch_code']} - {branch['branch_name']}"
            )
            branch_id = branch["branch_id"]
            self.branch_combo.addItem(display_text, branch_id)

            if (
                self.current_branch_id is not None
                and branch_id == self.current_branch_id
            ):
                selected_index = self.branch_combo.count() - 1
            elif (
                self.current_branch_id is None
                and selected_branch_id is not None
                and branch_id == selected_branch_id
            ):
                selected_index = self.branch_combo.count() - 1

        self.branch_combo.setCurrentIndex(selected_index)

        if self.current_branch_id is not None:
            self.branch_combo.setEnabled(False)

        self.branch_combo.blockSignals(False)

    def schedule_search(self) -> None:
        self.search_timer.start()

    def reset_and_load_inventory(self) -> None:
        self.current_page = 1
        self.load_inventory()

    def load_inventory(self) -> None:
        total_start = time.perf_counter()

        branch_id = self.branch_combo.currentData()
        stock_status = self.stock_status_combo.currentData()
        expiry_status = self.expiry_status_combo.currentData()
        search_text = self.search_input.text().strip()

        query_start = time.perf_counter()

        records, total_records = get_branch_inventory(
            branch_id=branch_id,
            search_text=search_text,
            stock_status=stock_status,
            expiry_status=expiry_status,
            page=self.current_page,
            page_size=self.PAGE_SIZE,
        )

        print(
            "Inventory query:",
            round(time.perf_counter() - query_start, 3),
            "seconds",
        )

        self.inventory_records = records
        self.total_records = total_records
        self.total_pages = max(
            1,
            math.ceil(self.total_records / self.PAGE_SIZE),
        )

        display_start = time.perf_counter()
        self.display_inventory(self.inventory_records)
        self.update_pagination_controls()

        print(
            "Table display:",
            round(time.perf_counter() - display_start, 3),
            "seconds",
        )

        QTimer.singleShot(
            100,
            lambda branch_id=branch_id: self.load_summary(branch_id),
        )

        print(
            "Total initial load:",
            round(time.perf_counter() - total_start, 3),
            "seconds",
        )

    def display_inventory(self, inventory: list[dict]) -> None:
        self.table.setRowCount(len(inventory))

        today = date.today()
        near_expiry_date = today + timedelta(days=90)

        for row_index, stock in enumerate(inventory):
            expiry_date = self.normalize_date(stock.get("expiry_date"))
            quantity = int(stock.get("quantity_available", 0))

            if expiry_date is not None and expiry_date < today:
                status = "Expired"
            elif quantity <= 0:
                status = "Out of Stock"
            elif (
                expiry_date is not None
                and expiry_date <= near_expiry_date
            ):
                status = "Near Expiry"
            elif quantity <= 10:
                status = "Low Stock"
            else:
                status = "Available"

            purchase_price = float(stock.get("purchase_price", 0))
            selling_price = float(stock.get("selling_price", 0))
            minimum_stock = stock.get("minimum_stock")
            minimum_text = (
                "Not Set"
                if minimum_stock is None
                else f"{int(minimum_stock):,}"
            )

            expiry_text = self.format_date(stock.get("expiry_date"))
            updated_text = self.format_date(
                stock.get("updated_at"),
                empty_value="-",
            )

            values = [
                stock.get("branch_name", ""),
                stock.get("medicine_code", ""),
                stock.get("medicine_name", ""),
                stock.get("generic_name", ""),
                stock.get("unit", ""),
                stock.get("batch_number", ""),
                expiry_text,
                f"{quantity:,}",
                minimum_text,
                f"{purchase_price:,.2f}",
                f"{selling_price:,.2f}",
                status,
                updated_text,
            ]

            for column_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter
                    | Qt.AlignmentFlag.AlignLeft
                )

                if column_index in {7, 8, 9, 10, 11, 12}:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                # Apply the status colour only to the Status column.
                if column_index == 11:
                    self.apply_status_background(item, status)

                self.table.setItem(row_index, column_index, item)

        self.result_count_label.setText(
            "1 matching batch"
            if self.total_records == 1
            else f"{self.total_records:,} matching batches"
        )

    def update_pagination_controls(self) -> None:
        if self.total_records == 0:
            start_record = 0
            end_record = 0
        else:
            start_record = (
                (self.current_page - 1) * self.PAGE_SIZE + 1
            )
            end_record = min(
                self.current_page * self.PAGE_SIZE,
                self.total_records,
            )

        self.showing_label.setText(
            f"Showing {start_record:,}–{end_record:,} "
            f"of {self.total_records:,}"
        )
        self.page_label.setText(
            f"Page {self.current_page} of {self.total_pages}"
        )

        self.previous_button.setEnabled(self.current_page > 1)
        self.next_button.setEnabled(
            self.current_page < self.total_pages
        )

    def go_to_previous_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self.load_inventory()

    def go_to_next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.load_inventory()

    def load_summary(self, branch_id: int | None) -> None:
        summary = get_branch_inventory_summary(branch_id)

        self.medicine_value.setText(
            f"{summary.get('medicine_count', 0):,}"
        )
        self.batch_value.setText(
            f"{summary.get('batch_count', 0):,}"
        )
        self.quantity_value.setText(
            f"{summary.get('total_quantity', 0):,}"
        )
        self.low_stock_value.setText(
            f"{summary.get('low_stock_count', 0):,}"
        )
        self.expired_value.setText(
            f"{summary.get('expired_count', 0):,}"
        )

    def refresh_inventory(self) -> None:
        self.search_timer.stop()
        self.load_branches()
        self.current_page = 1
        self.load_inventory()

    def focus_medicine(
        self,
        medicine_id: int | None = None,
        medicine_name: str = "",
        batch_number: str = "",
    ) -> None:
        """Filter and select a medicine batch opened from a transfer notification."""
        self.focus_medicine_id = medicine_id
        self.focus_batch_number = str(batch_number or "").strip()
        self.search_timer.stop()
        self.current_page = 1
        self.search_input.blockSignals(True)
        self.search_input.setText(str(medicine_name or "").strip())
        self.search_input.blockSignals(False)
        self.load_inventory()
        QTimer.singleShot(350, self._select_focused_medicine)

    def _select_focused_medicine(self) -> None:
        if self.focus_medicine_id is None:
            return

        for row_index, stock in enumerate(self.inventory_records):
            try:
                if int(stock.get("medicine_id", 0)) != int(self.focus_medicine_id):
                    continue
            except (TypeError, ValueError):
                continue

            if (
                self.focus_batch_number
                and str(stock.get("batch_number", ""))
                != self.focus_batch_number
            ):
                continue

            self.table.selectRow(row_index)
            self.table.scrollToItem(
                self.table.item(row_index, 0),
                QTableWidget.ScrollHint.PositionAtCenter,
            )
            return

    def clear_focus_medicine(self) -> None:
        self.focus_medicine_id = None
        self.focus_batch_number = ""

    def clear_filters(self) -> None:
        """Reset all branch inventory filters and return to the first page."""
        self.search_timer.stop()
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)

        self.stock_status_combo.blockSignals(True)
        self.stock_status_combo.setCurrentIndex(0)
        self.stock_status_combo.blockSignals(False)

        self.expiry_status_combo.blockSignals(True)
        self.expiry_status_combo.setCurrentIndex(0)
        self.expiry_status_combo.blockSignals(False)

        if self.current_branch_id is None:
            self.branch_combo.blockSignals(True)
            self.branch_combo.setCurrentIndex(0)
            self.branch_combo.blockSignals(False)

        self.current_page = 1
        self.load_inventory()

    def show_batch_details(self, row: int, column: int = 0) -> None:
        """Show the selected branch batch in a compact manager-friendly dialog."""
        if row < 0 or row >= len(self.inventory_records):
            return

        stock = self.inventory_records[row]
        expiry = self.format_date(stock.get("expiry_date"), "-")
        updated = self.format_date(stock.get("updated_at"), "-")

        quantity = int(stock.get("quantity_available", 0) or 0)
        minimum_stock = stock.get("minimum_stock")
        minimum_text = "Not Set" if minimum_stock is None else f"{int(minimum_stock):,}"

        purchase_price = float(stock.get("purchase_price", 0) or 0)
        selling_price = float(stock.get("selling_price", 0) or 0)

        today = date.today()
        expiry_date = self.normalize_date(stock.get("expiry_date"))
        if expiry_date is not None:
            days_left = (expiry_date - today).days
            if days_left < 0:
                expiry_info = f"Expired ({abs(days_left)} days ago)"
            else:
                expiry_info = f"{days_left} days remaining"
        else:
            expiry_info = "Unknown"

        status = "Expired" if expiry_date and expiry_date < today else (
            "Out of Stock" if quantity <= 0 else
            "Low Stock" if quantity <= 10 else "Available"
        )

        dialog = QDialog(self)
        dialog.setWindowTitle("Branch Inventory — Batch Details")
        dialog.setMinimumWidth(520)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(10)

        title = QLabel(str(stock.get("medicine_name", "Medicine")))
        title.setObjectName("detailTitle")
        layout.addWidget(title)

        subtitle = QLabel(
            f"{stock.get('medicine_code', '-')}  •  "
            f"Batch {stock.get('batch_number', '-')}"
        )
        subtitle.setObjectName("detailSubtitle")
        layout.addWidget(subtitle)

        details = [
            ("Branch", stock.get("branch_name", "-")),
            ("Generic", stock.get("generic_name", "-")),
            ("Unit", stock.get("unit", "-")),
            ("Quantity", f"{quantity:,}"),
            ("Minimum Stock", minimum_text),
            ("Expiry Date", f"{expiry}  ({expiry_info})"),
            ("Purchase Price", f"MMK {purchase_price:,.2f}"),
            ("Selling Price", f"MMK {selling_price:,.2f}"),
            ("Status", status),
            ("Last Updated", updated),
        ]

        for label_text, value_text in details:
            row_layout = QHBoxLayout()
            label = QLabel(label_text)
            label.setObjectName("detailLabel")
            value = QLabel(str(value_text))
            value.setObjectName("detailValue")
            value.setWordWrap(True)
            row_layout.addWidget(label, 0)
            row_layout.addWidget(value, 1)
            layout.addLayout(row_layout)

        note = QLabel(
            "Tip: Use Inventory Decision Support for expiry alerts, "
            "restock recommendations, and management actions."
        )
        note.setObjectName("detailNote")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)

        dialog.exec()

    # =====================================================
    # Helpers
    # =====================================================

    @staticmethod
    def normalize_date(value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value).date()
            except ValueError:
                return None
        return None

    @staticmethod
    def format_date(value, empty_value: str = "") -> str:
        """Return only YYYY-MM-DD for MongoDB/Python date values."""
        if isinstance(value, (datetime, date)):
            return value.strftime("%Y-%m-%d")
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(
                    value.replace("Z", "+00:00")
                ).strftime("%Y-%m-%d")
            except ValueError:
                return value.split("T")[0].split(" ")[0]
        return empty_value if value is None else str(value).split("T")[0].split(" ")[0]

    @staticmethod
    def apply_status_background(
        item: QTableWidgetItem,
        status: str,
    ) -> None:
        """Style the Status column like the Warehouse Inventory screen.

        The status remains text-based, with a clear colour for quick scanning:
        green = in stock, orange = low stock/near expiry,
        red = out of stock/expired.
        """
        colors = {
            "Available": "#168A45",
            "Low Stock": "#F57C00",
            "Near Expiry": "#C77700",
            "Out of Stock": "#C62828",
            "Expired": "#D32F2F",
        }

        color = colors.get(status)
        if color:
            item.setForeground(QColor(color))

        if status in colors:
            font = item.font()
            font.setBold(True)
            item.setFont(font)

    # =====================================================
    # Styles
    # =====================================================

    def apply_styles(self) -> None:
        self.setStyleSheet("""
            QLabel#pageTitle {
                color: #17324D;
                font-size: 26px;
                font-weight: bold;
            }

            QLabel#pageSubtitle {
                color: #64748B;
                font-size: 14px;
            }

            QLabel#sectionTitle {
                color: #17324D;
                font-size: 18px;
                font-weight: bold;
            }

            QLabel#mutedLabel {
                color: #64748B;
                font-size: 12px;
            }

            QLabel#pageLabel {
                color: #17324D;
                font-size: 12px;
                font-weight: bold;
            }

            QFrame#card {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }

            QFrame#summaryCard {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }

            QFrame#paginationBar {
                background: transparent;
                border: none;
            }

            QLabel#summaryTitle {
                color: #64748B;
                font-size: 12px;
                font-weight: 600;
            }

            QLabel#summaryValue {
                color: #17324D;
                font-size: 23px;
                font-weight: bold;
            }

            QLabel#detailTitle {
                color: #17324D;
                font-size: 21px;
                font-weight: bold;
            }

            QLabel#detailSubtitle {
                color: #64748B;
                font-size: 13px;
            }

            QLabel#detailLabel {
                color: #64748B;
                font-size: 12px;
                font-weight: 600;
                min-width: 115px;
            }

            QLabel#detailValue {
                color: #17324D;
                font-size: 13px;
            }

            QLabel#detailNote {
                color: #64748B;
                background: #F1F5F9;
                border-radius: 7px;
                padding: 9px;
                margin-top: 6px;
            }

            QLineEdit,
            QComboBox {
                min-height: 36px;
                padding-left: 8px;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                background-color: white;
            }

            QLineEdit:focus,
            QComboBox:focus {
                border: 2px solid #168C8C;
            }

            QPushButton#secondaryButton,
            QPushButton#paginationButton {
                min-height: 38px;
                padding-left: 18px;
                padding-right: 18px;
                background-color: #D9EEF0;
                color: #17324D;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#secondaryButton:hover,
            QPushButton#paginationButton:hover {
                background-color: #CBE6EA;
            }

            QPushButton#paginationButton:disabled {
                color: #94A3B8;
                background-color: #EEF3F7;
                border-color: #E2E8F0;
            }

            QPushButton#primaryButton {
                min-height: 38px;
                padding-left: 18px;
                padding-right: 18px;
                background-color: #16324F;
                color: white;
                border: 1px solid #16324F;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#primaryButton:hover {
                background-color: #244B70;
            }

            QTableWidget {
                background-color: white;
                border: 1px solid #E2E8F0;
                gridline-color: transparent;
                alternate-background-color: #F8FAFC;
            }

            QTableWidget::item {
                color: #17324D;
                padding: 7px;
                border-bottom: 1px solid #EEF3F7;
            }

            QTableWidget::item:hover {
                background-color: #F1F5F9;
            }

            QTableWidget::item:selected {
                background-color: #168C8C;
                color: white;
            }

            QHeaderView::section {
                background-color: #16324F;
                color: white;
                padding: 8px;
                border: none;
                font-weight: bold;
            }
        """)


if __name__ == "__main__":
    import sys
    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    window = BranchInventoryWindow()
    window.resize(1400, 800)
    window.show()
    sys.exit(app.exec())
