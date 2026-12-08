import math
from datetime import date, datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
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

from modules.inventory_service import (
    get_inventory_categories,
    get_inventory_summary,
    get_warehouse_inventory,
)


class InventoryWindow(QWidget):
    """Modern warehouse inventory page with MongoDB pagination."""

    PAGE_SIZE = 10

    def __init__(self) -> None:
        super().__init__()

        self.inventory_records: list[dict] = []
        self.current_page = 1
        self.total_records = 0
        self.total_pages = 1

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(self.reset_and_refresh)

        self.setup_ui()
        self.load_categories()
        self.refresh_inventory()

    # =====================================================
    # UI setup
    # =====================================================

    def setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(22, 18, 22, 18)
        root_layout.setSpacing(12)

        root_layout.addLayout(self.create_header())
        root_layout.addLayout(self.create_summary_cards())
        root_layout.addWidget(self.create_filter_card())
        root_layout.addWidget(self.create_inventory_card(), 1)

        self.apply_styles()

    def create_header(self) -> QHBoxLayout:
        layout = QHBoxLayout()

        title_layout = QVBoxLayout()
        title_layout.setSpacing(4)

        title = QLabel("Warehouse Inventory")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "View all medicine batches currently available "
            "in the central warehouse."
        )
        subtitle.setObjectName("pageSubtitle")

        title_layout.addWidget(title)
        title_layout.addWidget(subtitle)

        self.last_updated_label = QLabel("Last updated: —")
        self.last_updated_label.setObjectName("lastUpdatedLabel")

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setObjectName("refreshButton")
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.clicked.connect(self.refresh_inventory)

        layout.addLayout(title_layout)
        layout.addStretch()
        layout.addWidget(self.last_updated_label)
        layout.addWidget(self.refresh_button)

        return layout

    # =====================================================
    # Summary cards
    # =====================================================

    def create_summary_cards(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(12)

        total_card, self.total_medicines_value = self.create_stat_card(
            "Total Medicines",
            "0",
            "Active medicines in warehouse",
            "greenCard",
        )
        quantity_card, self.total_quantity_value = self.create_stat_card(
            "Warehouse Quantity",
            "0",
            "Units across all batches",
            "blueCard",
        )
        low_card, self.low_stock_value = self.create_stat_card(
            "Low Stock",
            "0",
            "Medicines below minimum",
            "yellowCard",
        )
        near_card, self.near_expiry_value = self.create_stat_card(
            "Near Expiry",
            "0",
            "Batches expiring in 90 days",
            "orangeCard",
        )
        expired_card, self.expired_value = self.create_stat_card(
            "Expired",
            "0",
            "Expired warehouse batches",
            "redCard",
        )

        layout.addWidget(total_card)
        layout.addWidget(quantity_card)
        layout.addWidget(low_card)
        layout.addWidget(near_card)
        layout.addWidget(expired_card)

        return layout

    def create_stat_card(
        self,
        title: str,
        value: str,
        subtitle: str,
        object_name: str,
    ) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName(object_name)
        card.setMinimumHeight(112)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(3)

        title_label = QLabel(title)
        title_label.setObjectName("statTitle")

        value_label = QLabel(value)
        value_label.setObjectName("statValue")

        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("statSubtitle")
        subtitle_label.setWordWrap(True)

        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addStretch()
        layout.addWidget(subtitle_label)

        return card, value_label

    # =====================================================
    # Filters
    # =====================================================

    def create_filter_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("filterCard")

        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search code, medicine, generic name, batch, or category..."
        )
        self.search_input.textChanged.connect(self.schedule_search)

        self.category_combo = QComboBox()
        self.category_combo.addItem("All Categories")
        self.category_combo.currentTextChanged.connect(self.reset_and_refresh)

        self.status_combo = QComboBox()
        self.status_combo.addItems(
            ["All Stock Status", "In Stock", "Low Stock"]
        )
        self.status_combo.currentTextChanged.connect(self.reset_and_refresh)

        self.expiry_combo = QComboBox()
        self.expiry_combo.addItems(
            ["All Expiry Status", "Valid", "Near Expiry", "Expired"]
        )
        self.expiry_combo.currentTextChanged.connect(self.reset_and_refresh)

        self.clear_filters_button = QPushButton("Clear Filters")
        self.clear_filters_button.setObjectName("secondaryButton")
        self.clear_filters_button.clicked.connect(self.clear_filters)

        layout.addWidget(self.search_input, 2)
        layout.addWidget(self.category_combo)
        layout.addWidget(self.status_combo)
        layout.addWidget(self.expiry_combo)
        layout.addWidget(self.clear_filters_button)

        return card

    # =====================================================
    # Inventory table
    # =====================================================

    def create_inventory_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("inventoryCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(0)

        table_header = QFrame()
        table_header.setObjectName("tableTopBar")

        header_layout = QHBoxLayout(table_header)
        header_layout.setContentsMargins(16, 12, 16, 12)

        section_title = QLabel("Current Warehouse Stock")
        section_title.setObjectName("sectionTitle")

        self.result_count_label = QLabel("0 batches")
        self.result_count_label.setObjectName("mutedLabel")

        header_layout.addWidget(section_title)
        header_layout.addStretch()
        header_layout.addWidget(self.result_count_label)

        self.table = QTableWidget()
        self.table.setColumnCount(11)
        self.table.setHorizontalHeaderLabels(
            [
                "Code",
                "Medicine",
                "Generic",
                "Category",
                "Batch",
                "Expiry",
                "Unit",
                "Available Qty",
                "Minimum Stock",
                "Purchase Price",
                "Status",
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
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)

        header = self.table.horizontalHeader()
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        for column in range(self.table.columnCount()):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )

        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        self.footer_label = QLabel("Total warehouse quantity shown: 0")
        self.footer_label.setObjectName("footerLabel")

        pagination = QFrame()
        pagination.setObjectName("paginationBar")
        pagination_layout = QHBoxLayout(pagination)
        pagination_layout.setContentsMargins(16, 10, 16, 0)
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

        footer_container = QFrame()
        footer_layout = QVBoxLayout(footer_container)
        footer_layout.setContentsMargins(16, 8, 16, 0)
        footer_layout.setSpacing(0)
        footer_layout.addWidget(self.footer_label)
        footer_layout.addWidget(pagination)

        layout.addWidget(table_header)
        layout.addWidget(self.table, 1)
        layout.addWidget(footer_container)

        return card

    # =====================================================
    # Data loading
    # =====================================================

    def schedule_search(self) -> None:
        self.search_timer.start()

    def reset_and_refresh(self) -> None:
        self.current_page = 1
        self.refresh_inventory()

    def refresh_inventory(self) -> None:
        records, total_records = get_warehouse_inventory(
            search_text=self.search_input.text().strip(),
            category=self.category_combo.currentText(),
            stock_status=self.status_combo.currentText(),
            expiry_status=self.expiry_combo.currentText(),
            page=self.current_page,
            page_size=self.PAGE_SIZE,
        )

        self.inventory_records = records
        self.total_records = total_records
        self.total_pages = max(
            1,
            math.ceil(self.total_records / self.PAGE_SIZE),
        )

        if self.current_page > self.total_pages:
            self.current_page = self.total_pages
            records, total_records = get_warehouse_inventory(
                search_text=self.search_input.text().strip(),
                category=self.category_combo.currentText(),
                stock_status=self.status_combo.currentText(),
                expiry_status=self.expiry_combo.currentText(),
                page=self.current_page,
                page_size=self.PAGE_SIZE,
            )
            self.inventory_records = records
            self.total_records = total_records

        self.display_inventory(self.inventory_records)
        self.update_pagination_controls()
        QTimer.singleShot(100, self.load_summary)

        current_time = datetime.now().strftime("%d %b %Y, %I:%M %p")
        self.last_updated_label.setText(f"Last updated: {current_time}")

    def load_categories(self) -> None:
        categories = get_inventory_categories()

        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem("All Categories")
        self.category_combo.addItems(categories)
        self.category_combo.blockSignals(False)

    def clear_filters(self) -> None:
        self.search_timer.stop()

        self.search_input.blockSignals(True)
        self.category_combo.blockSignals(True)
        self.status_combo.blockSignals(True)
        self.expiry_combo.blockSignals(True)

        self.search_input.clear()
        self.category_combo.setCurrentIndex(0)
        self.status_combo.setCurrentIndex(0)
        self.expiry_combo.setCurrentIndex(0)

        self.search_input.blockSignals(False)
        self.category_combo.blockSignals(False)
        self.status_combo.blockSignals(False)
        self.expiry_combo.blockSignals(False)

        self.current_page = 1
        self.refresh_inventory()

    def display_inventory(self, records: list[dict]) -> None:
        self.table.setRowCount(len(records))
        total_page_quantity = 0

        for row_index, record in enumerate(records):
            quantity = int(record.get("quantity_available", 0))
            minimum_stock = int(record.get("warehouse_min_stock", 0))
            purchase_price = float(record.get("purchase_price", 0))
            total_page_quantity += quantity

            expiry_date = self.normalize_date(record.get("expiry_date"))
            days_to_expiry = (
                (expiry_date - date.today()).days
                if expiry_date is not None
                else None
            )

            if days_to_expiry is not None and days_to_expiry < 0:
                status = "Expired"
            elif days_to_expiry is not None and days_to_expiry <= 90:
                status = "Near Expiry"
            elif quantity <= minimum_stock:
                status = "Low Stock"
            else:
                status = "In Stock"

            expiry_text = (
                expiry_date.strftime("%Y-%m-%d")
                if expiry_date is not None
                else ""
            )

            values = [
                record.get("medicine_code", ""),
                record.get("medicine_name", ""),
                record.get("generic_name", ""),
                record.get("category_name", ""),
                record.get("batch_number", ""),
                expiry_text,
                record.get("unit", ""),
                f"{quantity:,}",
                f"{minimum_stock:,}",
                f"{purchase_price:,.2f}",
                status,
            ]

            for column_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))

                if column_index in {7, 8, 9, 10}:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                if column_index == 10:
                    self.apply_status_style(item, status)

                self.table.setItem(row_index, column_index, item)

        self.result_count_label.setText(
            "1 matching batch"
            if self.total_records == 1
            else f"{self.total_records:,} matching batches"
        )
        self.footer_label.setText(
            f"Total warehouse quantity on this page: {total_page_quantity:,}"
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
            self.refresh_inventory()

    def go_to_next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.refresh_inventory()

    def load_summary(self) -> None:
        summary = get_inventory_summary()

        self.total_medicines_value.setText(
            f"{summary.get('total_medicines', 0):,}"
        )
        self.total_quantity_value.setText(
            f"{summary.get('total_quantity', 0):,}"
        )
        self.low_stock_value.setText(
            f"{summary.get('low_stock', 0):,}"
        )
        self.near_expiry_value.setText(
            f"{summary.get('near_expiry', 0):,}"
        )
        self.expired_value.setText(
            f"{summary.get('expired', 0):,}"
        )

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
    def apply_status_style(
        item: QTableWidgetItem,
        status: str,
    ) -> None:
        styles = {
            "In Stock": (QColor("#E8F5E9"), QColor("#2E7D32")),
            "Low Stock": (QColor("#FFF8E1"), QColor("#F57C00")),
            "Near Expiry": (QColor("#FFF3E0"), QColor("#E65100")),
            "Expired": (QColor("#FFEBEE"), QColor("#C62828")),
        }

        background, foreground = styles.get(
            status,
            (QColor("#F5F5F5"), QColor("#424242")),
        )

        item.setBackground(background)
        item.setForeground(foreground)

        font = item.font()
        font.setBold(True)
        item.setFont(font)

    # =====================================================
    # Styles
    # =====================================================

    def apply_styles(self) -> None:
        self.setStyleSheet("""
            QWidget {
                color: #17324D;
                font-family: "Segoe UI";
                font-size: 13px;
            }

            QLabel#pageTitle {
                color: #17324D;
                font-size: 28px;
                font-weight: bold;
            }

            QLabel#pageSubtitle {
                color: #64748B;
                font-size: 13px;
            }

            QLabel#lastUpdatedLabel {
                color: #64748B;
                font-size: 12px;
                padding-right: 4px;
            }

            QPushButton#refreshButton {
                min-height: 36px;
                min-width: 90px;
                padding: 0 16px;
                color: white;
                background-color: #16324F;
                border: none;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#refreshButton:hover {
                background-color: #1F6F8B;
            }

            QPushButton#secondaryButton,
            QPushButton#paginationButton {
                min-height: 34px;
                padding: 0 14px;
                color: #17324D;
                background-color: #D9EEF0;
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

            QFrame#greenCard,
            QFrame#blueCard,
            QFrame#yellowCard,
            QFrame#orangeCard,
            QFrame#redCard {
                background: white;
                border-radius: 10px;
                border: 1px solid #E2E8F0;
            }

            QLabel#statTitle {
                color: #64748B;
                font-size: 12px;
                font-weight: bold;
            }

            QLabel#statValue {
                color: #17324D;
                font-size: 24px;
                font-weight: bold;
            }

            QLabel#statSubtitle {
                color: #64748B;
                font-size: 11px;
            }

            QFrame#filterCard,
            QFrame#inventoryCard {
                background: white;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }

            QFrame#tableTopBar {
                background: white;
                border: none;
                border-bottom: 1px solid #E2E8F0;
            }

            QFrame#paginationBar {
                background: transparent;
                border: none;
            }

            QLabel#sectionTitle {
                color: #17324D;
                font-size: 17px;
                font-weight: bold;
            }

            QLabel#mutedLabel,
            QLabel#footerLabel {
                color: #64748B;
                font-size: 12px;
            }

            QLabel#pageLabel {
                color: #17324D;
                font-size: 12px;
                font-weight: bold;
            }

            QLineEdit,
            QComboBox {
                min-height: 36px;
                padding: 0 10px;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                background: white;
            }

            QLineEdit:focus,
            QComboBox:focus {
                border: 2px solid #168C8C;
            }

            QTableWidget {
                background: white;
                border: none;
                gridline-color: transparent;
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
                padding: 10px 8px;
                border: none;
                border-right: 1px solid #1F6F8B;
                font-weight: bold;
            }

            QScrollBar:vertical {
                background: #F4F7FA;
                width: 10px;
                margin: 0;
            }

            QScrollBar::handle:vertical {
                background: #94A3B8;
                min-height: 25px;
                border-radius: 5px;
            }

            QScrollBar::handle:vertical:hover {
                background: #94A3B8;
            }
        """)
