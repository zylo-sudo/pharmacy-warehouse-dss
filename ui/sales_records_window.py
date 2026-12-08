from __future__ import annotations

import math
from datetime import date, datetime

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.sales_records_service import (
    get_active_branches,
    get_sales_records,
    get_sales_summary,
)


class _WorkerSignals(QObject):
    result = pyqtSignal(object)
    error = pyqtSignal(object)


class _QueryWorker(QRunnable):
    """Run a MongoDB query without freezing the PyQt event loop."""

    def __init__(self, function) -> None:
        super().__init__()
        self.function = function
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            self.signals.result.emit(self.function())
        except Exception as error:
            self.signals.error.emit(error)


class SalesRecordsWindow(QWidget):
    """Display completed sales records with server-side pagination."""

    PAGE_SIZE = 10

    def __init__(
        self,
        username: str = "",
        role: str = "Cashier",
        branch_id: int | None = None,
    ) -> None:
        super().__init__()

        self.username = username
        self.role = role.strip().lower()
        self.branch_id = branch_id

        self.sales_records: list[dict] = []
        self.current_page = 1
        self.total_records = 0
        self.total_pages = 1
        self.load_token = 0
        self.thread_pool = QThreadPool.globalInstance()
        self._active_workers: set[_QueryWorker] = set()

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(
            self.reset_page_and_load
        )

        self.setup_ui()
        self.load_branch_filter()
        self.set_default_filters()
        self.connect_filter_signals()
        self.load_sales_records()

    # =====================================================
    # UI setup
    # =====================================================

    def setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(22,18, 22,18)
        root_layout.setSpacing(12)

        title = QLabel("Sales Records")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "View completed invoices, search sales, and filter "
            "records by branch and date."
        )
        subtitle.setObjectName("pageSubtitle")

        root_layout.addWidget(title)
        root_layout.addWidget(subtitle)
        root_layout.addWidget(self.create_summary_section())
        root_layout.addWidget(self.create_filter_card())
        root_layout.addWidget(self.create_table_card(), 1)

        self.apply_styles()

    def create_summary_section(self) -> QWidget:
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.invoice_count_value = self.create_summary_card(
            layout,
            "Total Invoices",
        )
        self.item_count_value = self.create_summary_card(
            layout,
            "Items Sold",
        )
        self.quantity_value = self.create_summary_card(
            layout,
            "Units Sold",
        )
        self.total_sales_value = self.create_summary_card(
            layout,
            "Total Sales",
        )

        return container

    def create_summary_card(
        self,
        parent_layout: QHBoxLayout,
        title_text: str,
    ) -> QLabel:
        card = QFrame()
        card.setObjectName("summaryCard")

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 14, 18, 14)
        card_layout.setSpacing(5)

        title = QLabel(title_text)
        title.setObjectName("summaryTitle")

        value = QLabel("0")
        value.setObjectName("summaryValue")

        card_layout.addWidget(title)
        card_layout.addWidget(value)
        parent_layout.addWidget(card, 1)

        return value

    def create_filter_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QHBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        search_group = QVBoxLayout()
        search_group.setSpacing(5)

        search_label = QLabel("Search")
        search_label.setObjectName("fieldLabel")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search invoice, cashier, branch, or medicine..."
        )
        self.search_input.setClearButtonEnabled(True)

        search_group.addWidget(search_label)
        search_group.addWidget(self.search_input)

        branch_group = QVBoxLayout()
        branch_group.setSpacing(5)

        branch_label = QLabel("Branch")
        branch_label.setObjectName("fieldLabel")

        self.branch_combo = QComboBox()
        self.branch_combo.setMinimumWidth(220)

        branch_group.addWidget(branch_label)
        branch_group.addWidget(self.branch_combo)

        all_dates_group = QVBoxLayout()
        all_dates_group.setSpacing(5)

        all_dates_label = QLabel("Date Range")
        all_dates_label.setObjectName("fieldLabel")

        self.all_dates_checkbox = QCheckBox("All Dates")
        self.all_dates_checkbox.setToolTip(
            "Show completed sales from every available date."
        )

        all_dates_group.addWidget(all_dates_label)
        all_dates_group.addWidget(self.all_dates_checkbox)

        start_group = QVBoxLayout()
        start_group.setSpacing(5)

        start_label = QLabel("From Date")
        start_label.setObjectName("fieldLabel")

        self.start_date_input = QDateEdit()
        self.start_date_input.setCalendarPopup(True)
        self.start_date_input.setDisplayFormat("yyyy-MM-dd")

        start_group.addWidget(start_label)
        start_group.addWidget(self.start_date_input)

        end_group = QVBoxLayout()
        end_group.setSpacing(5)

        end_label = QLabel("To Date")
        end_label.setObjectName("fieldLabel")

        self.end_date_input = QDateEdit()
        self.end_date_input.setCalendarPopup(True)
        self.end_date_input.setDisplayFormat("yyyy-MM-dd")

        end_group.addWidget(end_label)
        end_group.addWidget(self.end_date_input)

        search_button = QPushButton("Search")
        search_button.setObjectName("primaryButton")
        search_button.clicked.connect(
            self.reset_page_and_load
        )

        reset_button = QPushButton("Reset")
        reset_button.setObjectName("secondaryButton")
        reset_button.clicked.connect(self.reset_filters)

        refresh_button = QPushButton("Refresh")
        refresh_button.setObjectName("secondaryButton")
        refresh_button.clicked.connect(self.refresh_sales)

        button_group = QVBoxLayout()
        button_group.setSpacing(5)

        button_label = QLabel("Actions")
        button_label.setObjectName("fieldLabel")

        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        button_row.addWidget(search_button)
        button_row.addWidget(reset_button)
        button_row.addWidget(refresh_button)

        button_group.addWidget(button_label)
        button_group.addLayout(button_row)

        layout.addLayout(search_group, 2)
        layout.addLayout(branch_group)
        layout.addLayout(all_dates_group)
        layout.addLayout(start_group)
        layout.addLayout(end_group)
        layout.addLayout(button_group)

        return card

    def create_table_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(14)

        title_row = QHBoxLayout()

        title = QLabel("Completed Sales")
        title.setObjectName("sectionTitle")

        self.result_count_label = QLabel("0 records")
        self.result_count_label.setObjectName("pageSubtitle")

        title_row.addWidget(title)
        title_row.addStretch()
        title_row.addWidget(self.result_count_label)

        self.sales_table = QTableWidget()
        self.sales_table.setColumnCount(7)
        self.sales_table.setHorizontalHeaderLabels(
            [
                "Invoice",
                "Branch",
                "Cashier",
                "Medicine",
                "Quantity",
                "Amount",
                "Date",
            ]
        )
        self.sales_table.setAlternatingRowColors(True)
        self.sales_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.sales_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.sales_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.sales_table.verticalHeader().setVisible(False)
        self.sales_table.verticalHeader().setDefaultSectionSize(42)
        self.sales_table.setSortingEnabled(False)

        header = self.sales_table.horizontalHeader()
        header.setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.Stretch,
        )

        pagination_bar = QFrame()
        pagination_bar.setObjectName("paginationBar")
        pagination_layout = QHBoxLayout(pagination_bar)
        pagination_layout.setContentsMargins(0, 4, 0, 0)
        pagination_layout.setSpacing(10)

        self.previous_button = QPushButton("◀ Previous")
        self.previous_button.setObjectName("paginationButton")
        self.previous_button.clicked.connect(
            self.go_to_previous_page
        )

        self.showing_label = QLabel("Showing 0–0 of 0")
        self.showing_label.setObjectName("pageSubtitle")

        self.page_label = QLabel("Page 1 of 1")
        self.page_label.setObjectName("pageLabel")

        self.next_button = QPushButton("Next ▶")
        self.next_button.setObjectName("paginationButton")
        self.next_button.clicked.connect(
            self.go_to_next_page
        )

        pagination_layout.addWidget(self.previous_button)
        pagination_layout.addWidget(self.showing_label)
        pagination_layout.addStretch()
        pagination_layout.addWidget(self.page_label)
        pagination_layout.addStretch()
        pagination_layout.addWidget(self.next_button)

        layout.addLayout(title_row)
        layout.addWidget(self.sales_table, 1)
        layout.addWidget(pagination_bar)

        return card

    # =====================================================
    # Signal connections
    # =====================================================

    def connect_filter_signals(self) -> None:
        self.search_input.textChanged.connect(
            self.schedule_search
        )
        self.search_input.returnPressed.connect(
            self.reset_page_and_load
        )
        self.branch_combo.currentIndexChanged.connect(
            self.reset_page_and_load
        )
        self.all_dates_checkbox.toggled.connect(
            self.on_all_dates_toggled
        )
        self.start_date_input.dateChanged.connect(
            self.reset_page_and_load
        )
        self.end_date_input.dateChanged.connect(
            self.reset_page_and_load
        )

    # =====================================================
    # Branch/date filter helpers
    # =====================================================

    def load_branch_filter(self) -> None:
        selected_branch_id = (
            self.branch_combo.currentData()
            if hasattr(self, "branch_combo")
            else None
        )

        self.branch_combo.blockSignals(True)
        self.branch_combo.clear()

        branches = get_active_branches()

        if self.role == "manager":
            self.branch_combo.addItem("All Branches", None)

            selected_index = 0

            for branch in branches:
                branch_id = branch.get("branch_id")
                branch_code = branch.get("branch_code", "")
                branch_name = branch.get("branch_name", "")

                self.branch_combo.addItem(
                    f"{branch_code} - {branch_name}",
                    branch_id,
                )

                if (
                    selected_branch_id is not None
                    and branch_id == selected_branch_id
                ):
                    selected_index = (
                        self.branch_combo.count() - 1
                    )

            self.branch_combo.setCurrentIndex(selected_index)
            self.branch_combo.setEnabled(True)

        else:
            assigned_branch = next(
                (
                    branch
                    for branch in branches
                    if branch.get("branch_id") == self.branch_id
                ),
                None,
            )

            if assigned_branch:
                branch_text = (
                    f"{assigned_branch.get('branch_code', '')} - "
                    f"{assigned_branch.get('branch_name', '')}"
                )
            else:
                branch_text = "Assigned Branch"

            self.branch_combo.addItem(
                branch_text,
                self.branch_id,
            )
            self.branch_combo.setEnabled(False)

        self.branch_combo.blockSignals(False)

    def set_default_filters(self) -> None:
        today = date.today()

        self.all_dates_checkbox.blockSignals(True)
        self.start_date_input.blockSignals(True)
        self.end_date_input.blockSignals(True)

        self.all_dates_checkbox.setChecked(False)
        self.start_date_input.setDate(
            today.replace(month=1, day=1)
        )
        self.end_date_input.setDate(today)
        self.start_date_input.setEnabled(True)
        self.end_date_input.setEnabled(True)

        self.all_dates_checkbox.blockSignals(False)
        self.start_date_input.blockSignals(False)
        self.end_date_input.blockSignals(False)

    def on_all_dates_toggled(self, checked: bool) -> None:
        self.start_date_input.setEnabled(not checked)
        self.end_date_input.setEnabled(not checked)
        self.reset_page_and_load()

    def get_selected_branch_id(self) -> int | None:
        if self.role != "manager":
            return self.branch_id

        branch_id = self.branch_combo.currentData()

        if branch_id is None:
            return None

        try:
            return int(branch_id)
        except (TypeError, ValueError):
            return None

    def get_selected_start_date(self) -> date | None:
        if self.all_dates_checkbox.isChecked():
            return None

        selected = self.start_date_input.date()

        return date(
            selected.year(),
            selected.month(),
            selected.day(),
        )

    def get_selected_end_date(self) -> date | None:
        if self.all_dates_checkbox.isChecked():
            return None

        selected = self.end_date_input.date()

        return date(
            selected.year(),
            selected.month(),
            selected.day(),
        )

    # =====================================================
    # Loading and pagination
    # =====================================================

    def schedule_search(self) -> None:
        self.search_timer.start()

    def reset_page_and_load(self) -> None:
        self.search_timer.stop()
        self.current_page = 1
        self.load_sales_records()

    def load_sales_records(self) -> None:
        start_date = self.get_selected_start_date()
        end_date = self.get_selected_end_date()

        if (
            start_date is not None
            and end_date is not None
            and start_date > end_date
        ):
            QMessageBox.warning(
                self,
                "Invalid Date Range",
                "The From Date cannot be later than the To Date.",
            )
            return

        search_text = self.search_input.text().strip()
        selected_branch_id = self.get_selected_branch_id()

        self.load_token += 1
        token = self.load_token
        requested_page = self.current_page

        self.result_count_label.setText("Loading records…")
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)

        worker = _QueryWorker(
            lambda: (
                token,
                *get_sales_records(
                    search_text=search_text,
                    branch_id=selected_branch_id,
                    start_date=start_date,
                    end_date=end_date,
                    page=requested_page,
                    page_size=self.PAGE_SIZE,
                ),
            )
        )
        self._active_workers.add(worker)
        worker.signals.result.connect(
            lambda result, current_worker=worker: self._on_records_loaded(
                result, current_worker
            )
        )
        worker.signals.error.connect(
            lambda error, current_worker=worker: self._on_query_error(
                error, current_worker
            )
        )
        self.thread_pool.start(worker)

    def _on_records_loaded(
        self,
        result: tuple[int, list[dict], int],
        worker: _QueryWorker,
    ) -> None:
        self._active_workers.discard(worker)
        token, records, total_records = result

        if token != self.load_token:
            return

        self.sales_records = records
        self.total_records = total_records
        self.total_pages = max(
            1,
            math.ceil(self.total_records / self.PAGE_SIZE),
        )

        if self.current_page > self.total_pages:
            self.current_page = self.total_pages
            self.load_sales_records()
            return

        self.populate_sales_table()
        self.update_pagination_controls()
        self.load_summary(token)

    def _on_query_error(
        self,
        error: Exception,
        worker: _QueryWorker,
    ) -> None:
        self._active_workers.discard(worker)
        self.result_count_label.setText("Could not load records")
        QMessageBox.warning(
            self,
            "Sales Records",
            f"Could not load sales records.\n\n{error}",
        )

    def load_summary(self, token: int | None = None) -> None:
        if token is None:
            token = self.load_token

        search_text = self.search_input.text().strip()
        selected_branch_id = self.get_selected_branch_id()
        start_date = self.get_selected_start_date()
        end_date = self.get_selected_end_date()

        worker = _QueryWorker(
            lambda: (
                token,
                get_sales_summary(
                    search_text=search_text,
                    branch_id=selected_branch_id,
                    start_date=start_date,
                    end_date=end_date,
                ),
            )
        )
        self._active_workers.add(worker)
        worker.signals.result.connect(
            lambda result, current_worker=worker: self._on_summary_loaded(
                result, current_worker
            )
        )
        worker.signals.error.connect(
            lambda _error, current_worker=worker: self._active_workers.discard(
                current_worker
            )
        )
        self.thread_pool.start(worker)

    def _on_summary_loaded(
        self,
        result: tuple[int, dict],
        worker: _QueryWorker,
    ) -> None:
        self._active_workers.discard(worker)
        token, summary = result

        if token != self.load_token:
            return

        self.invoice_count_value.setText(
            f"{summary['total_invoices']:,}"
        )
        self.item_count_value.setText(
            f"{summary['total_records']:,}"
        )
        self.quantity_value.setText(
            f"{summary['total_quantity']:,}"
        )
        self.total_sales_value.setText(
            f"MMK {summary['total_sales']:,.2f}"
        )

    def populate_sales_table(self) -> None:
        self.sales_table.setRowCount(
            len(self.sales_records)
        )

        for row_index, sale in enumerate(self.sales_records):
            sale_date = sale.get("sale_date")

            if isinstance(sale_date, datetime):
                date_text = sale_date.strftime("%Y-%m-%d")
            elif sale_date:
                date_text = str(sale_date)[:10]
            else:
                date_text = "-"

            branch_code = sale.get("branch_code", "")
            branch_name = sale.get("branch_name", "")

            branch_text = " - ".join(
                value
                for value in [branch_code, branch_name]
                if value
            )

            values = [
                sale.get("invoice_number", ""),
                branch_text,
                sale.get("cashier_name", ""),
                sale.get("medicine_name", ""),
                sale.get("quantity", 0),
                f"MMK {sale.get('amount', 0):,.2f}",
                date_text,
            ]

            for column_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter
                    | Qt.AlignmentFlag.AlignLeft
                )

                if column_index in (4, 5, 6):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignCenter
                    )

                self.sales_table.setItem(
                    row_index,
                    column_index,
                    item,
                )

        self.result_count_label.setText(
            "1 matching record"
            if self.total_records == 1
            else f"{self.total_records:,} matching records"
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

        self.previous_button.setEnabled(
            self.current_page > 1
        )
        self.next_button.setEnabled(
            self.current_page < self.total_pages
        )

    def go_to_previous_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self.load_sales_records()

    def go_to_next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.load_sales_records()

    def reset_filters(self) -> None:
        self.search_timer.stop()

        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)

        if self.role == "manager":
            self.branch_combo.blockSignals(True)
            self.branch_combo.setCurrentIndex(0)
            self.branch_combo.blockSignals(False)

        self.set_default_filters()
        self.current_page = 1
        self.load_sales_records()

    def refresh_sales(self) -> None:
        self.search_timer.stop()
        self.load_branch_filter()
        self.current_page = 1
        self.load_sales_records()

    # =====================================================
    # Styles
    # =====================================================

    def apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QLabel#pageTitle {
                color: #17324D;
                font-size: 26px;
                font-weight: bold;
            }

            QLabel#pageSubtitle {
                color: #64748B;
                font-size: 13px;
            }

            QLabel#pageLabel {
                color: #17324D;
                font-size: 12px;
                font-weight: bold;
            }

            QLabel#sectionTitle {
                color: #17324D;
                font-size: 18px;
                font-weight: bold;
            }

            QLabel#summaryTitle {
                color: #64748B;
                font-size: 12px;
            }

            QLabel#summaryValue {
                color: #17324D;
                font-size: 22px;
                font-weight: bold;
            }

            QLabel#fieldLabel {
                color: #16324F;
                font-size: 13px;
                font-weight: bold;
            }

            QFrame#card,
            QFrame#summaryCard {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }

            QFrame#paginationBar {
                background: transparent;
                border: none;
            }

            QLineEdit,
            QComboBox,
            QDateEdit {
                min-height: 38px;
                padding-left: 10px;
                padding-right: 10px;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                background-color: white;
                color: #17324D;
            }

            QCheckBox {
                min-height: 38px;
                spacing: 8px;
                color: #17324D;
                font-weight: bold;
            }

            QDateEdit:disabled {
                color: #94A3B8;
                background-color: #EEF3F7;
                border-color: #E2E8F0;
            }

            QLineEdit:focus,
            QComboBox:focus,
            QDateEdit:focus {
                border: 2px solid #168C8C;
            }

            QPushButton#primaryButton {
                min-height: 40px;
                padding-left: 18px;
                padding-right: 18px;
                background-color: #16324F;
                color: white;
                border: none;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#primaryButton:hover {
                background-color: #1F6F8B;
            }

            QPushButton#secondaryButton,
            QPushButton#paginationButton {
                min-height: 38px;
                padding-left: 16px;
                padding-right: 16px;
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

            QTableWidget {
                background-color: white;
                border: 1px solid #E2E8F0;
                gridline-color: #EEF3F7;
                alternate-background-color: #F8FAFC;
                selection-background-color: #CBE6EA;
                selection-color: #17324D;
            }

            QTableWidget::item {
                padding: 6px;
                border-bottom: 1px solid #EEF3F7;
            }

            QHeaderView::section {
                background-color: #16324F;
                color: white;
                padding: 9px;
                border: none;
                font-weight: bold;
            }
            """
        )


if __name__ == "__main__":
    import sys

    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv)

    window = SalesRecordsWindow(
        username="cashier1",
        role="Cashier",
        branch_id=1,
    )
    window.resize(1400, 850)
    window.show()

    sys.exit(app.exec())
