from __future__ import annotations

from decimal import Decimal, InvalidOperation

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from modules.warehouse_service import (
    generate_next_batch_number,
    generate_next_receipt_number,
    get_active_medicines,
    get_active_suppliers,
    get_restock_requests,
    receive_stock,
    validate_new_warehouse_batch,
)


class MedicineSearchDialog(QDialog):
    """Search and select a medicine."""

    def __init__(
        self,
        medicines: list[dict],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.medicines = medicines
        self.selected_medicine: dict | None = None

        self.setWindowTitle("Select Medicine")
        self.resize(860, 560)
        self.setModal(True)

        self.setup_ui()
        self.filter_medicines("")

    def setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        title = QLabel("Select Medicine")
        title.setObjectName("dialogTitle")

        subtitle = QLabel(
            "Search by medicine code, medicine name, or generic name."
        )
        subtitle.setObjectName("dialogSubtitle")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Type medicine name, code, or generic name..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(
            self.filter_medicines
        )

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(
            [
                "Code",
                "Medicine",
                "Generic Name",
                "Unit",
            ]
        )
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(
            self.select_current_medicine
        )

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.ResizeToContents,
        )

        self.result_label = QLabel("0 results")
        self.result_label.setObjectName("mutedLabel")

        cancel_button = QPushButton("Cancel")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(self.reject)

        select_button = QPushButton("Select")
        select_button.setObjectName("primaryButton")
        select_button.clicked.connect(
            self.select_current_medicine
        )

        buttons = QHBoxLayout()
        buttons.addWidget(self.result_label)
        buttons.addStretch()
        buttons.addWidget(cancel_button)
        buttons.addWidget(select_button)

        root.addWidget(title)
        root.addWidget(subtitle)
        root.addWidget(self.search_input)
        root.addWidget(self.table, 1)
        root.addLayout(buttons)

        self.setStyleSheet(
        """
        QDialog {
            background-color: #F4F7FA;
        }

        QLabel#dialogTitle {
            color: #16324F;
            font-size: 22px;
            font-weight: bold;
        }

        QLabel#dialogSubtitle,
        QLabel#mutedLabel {
            color: #64748B;
            font-size: 13px;
        }

        QLineEdit {
            min-height: 42px;
            padding: 0 12px;
            border: 1px solid #CBD5E1;
            border-radius: 8px;
            background: white;
        }

        QLineEdit:focus {
            border: 2px solid #16324F;
        }

        QTableWidget {
            background: white;
            border: 1px solid #CBD5E1;
            border-radius: 8px;
            gridline-color: #EEF3F7;
            alternate-background-color: #F8FAFC;
            selection-background-color: #E2E8F0;
            selection-color: #17324D;
        }

        QHeaderView::section {
            background: #16324F;
            color: white;
            padding: 10px;
            border: none;
            font-weight: bold;
        }

        QPushButton#primaryButton {
            min-height: 40px;
            padding: 0 18px;
            background: #16324F;
            color: white;
            border: none;
            border-radius: 7px;
            font-weight: bold;
        }

        QPushButton#primaryButton:hover {
            background: #1F6F8B;
        }

        QPushButton#secondaryButton {
            min-height: 40px;
            padding: 0 18px;
            background: white;
            color: #16324F;
            border: 1px solid #CBD5E1;
            border-radius: 7px;
            font-weight: bold;
        }

        QPushButton#secondaryButton:hover {
            background: #F4F7FA;
        }
        """
    )

    def filter_medicines(self, text: str) -> None:
        query = text.strip().lower()

        if query:
            filtered = [
                medicine
                for medicine in self.medicines
                if query
                in " ".join(
                    [
                        str(
                            medicine.get(
                                "medicine_code",
                                "",
                            )
                        ),
                        str(
                            medicine.get(
                                "medicine_name",
                                "",
                            )
                        ),
                        str(
                            medicine.get(
                                "generic_name",
                                "",
                            )
                        ),
                    ]
                ).lower()
            ]
        else:
            filtered = self.medicines[:100]

        self.table.setRowCount(len(filtered))

        for row, medicine in enumerate(filtered):
            values = [
                medicine.get("medicine_code", ""),
                medicine.get("medicine_name", ""),
                medicine.get("generic_name", "") or "",
                medicine.get("unit", "") or "",
            ]

            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setData(
                    Qt.ItemDataRole.UserRole,
                    medicine,
                )
                self.table.setItem(
                    row,
                    column,
                    item,
                )

        self.result_label.setText(
            "1 result"
            if len(filtered) == 1
            else f"{len(filtered)} results"
        )

        if filtered:
            self.table.selectRow(0)

    def select_current_medicine(self) -> None:
        row = self.table.currentRow()

        if row < 0:
            QMessageBox.warning(
                self,
                "No Medicine Selected",
                "Please select a medicine.",
            )
            return

        item = self.table.item(row, 0)

        if item is None:
            return

        self.selected_medicine = item.data(
            Qt.ItemDataRole.UserRole
        )
        self.accept()


class WarehouseWindow(QWidget):
    """Modern warehouse receipt-entry page."""

    def __init__(self) -> None:
        super().__init__()

        self.receipt_items: list[dict] = []
        self.medicines: list[dict] = []
        self.selected_medicine: dict | None = None
        self.current_restock_request: dict | None = None

        self.setup_ui()
        self.load_receipt_number()
        self.load_suppliers()
        self.load_medicines()
        self.refresh_items_table()

    def setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        root.addLayout(self.create_header())
        root.addWidget(
            self.create_receipt_information_card()
        )

        body = QHBoxLayout()
        body.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(
            self.create_add_medicine_card()
        )
        left.addWidget(
            self.create_notes_card()
        )
        left.addStretch()

        body.addLayout(left, 3)
        body.addWidget(
            self.create_receipt_items_card(),
            7,
        )

        root.addLayout(body, 1)

        self.apply_styles()

    def create_header(self) -> QHBoxLayout:
        row = QHBoxLayout()

        title_group = QVBoxLayout()
        title_group.setSpacing(3)

        title = QLabel("New Stock Receipt")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "Create a supplier delivery and add medicines "
            "to the central warehouse."
        )
        subtitle.setObjectName("pageSubtitle")

        title_group.addWidget(title)
        title_group.addWidget(subtitle)

        badge = QFrame()
        badge.setObjectName("receiptBadge")

        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(16, 9, 16, 9)
        badge_layout.setSpacing(1)

        badge_title = QLabel("Receipt No.")
        badge_title.setObjectName("badgeTitle")

        self.receipt_number_label = QLabel("-")
        self.receipt_number_label.setObjectName(
            "badgeValue"
        )

        badge_layout.addWidget(badge_title)
        badge_layout.addWidget(
            self.receipt_number_label
        )

        row.addLayout(title_group)
        row.addStretch()
        requests_button = QPushButton("Restock Requests")
        requests_button.setObjectName("secondaryButton")
        requests_button.clicked.connect(self.open_restock_requests)
        row.addWidget(requests_button)
        row.addWidget(badge)

        return row

    def create_receipt_information_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        title = QLabel("Receipt Information")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        form = QGridLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)

        self.supplier_combo = QComboBox()

        self.receipt_date_input = QDateEdit()
        self.receipt_date_input.setCalendarPopup(True)
        self.receipt_date_input.setDisplayFormat(
            "dd/MM/yyyy"
        )
        self.receipt_date_input.setDate(
            QDate.currentDate()
        )

        self.invoice_input = QLineEdit()
        self.invoice_input.setPlaceholderText(
            "Enter supplier invoice number"
        )

        form.addWidget(QLabel("Supplier *"), 0, 0)
        form.addWidget(
            QLabel("Receipt Date *"),
            0,
            1,
        )
        form.addWidget(
            QLabel("Supplier Invoice"),
            0,
            2,
        )

        form.addWidget(self.supplier_combo, 1, 0)
        form.addWidget(
            self.receipt_date_input,
            1,
            1,
        )
        form.addWidget(self.invoice_input, 1, 2)

        form.setColumnStretch(0, 2)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(2, 2)

        layout.addLayout(form)
        return card

    def create_add_medicine_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel("Add Medicine Item")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        layout.addWidget(QLabel("Medicine *"))

        self.select_medicine_button = QPushButton(
            "Search and select medicine..."
        )
        self.select_medicine_button.setObjectName(
            "medicineSelectButton"
        )
        self.select_medicine_button.clicked.connect(
            self.open_medicine_dialog
        )
        layout.addWidget(
            self.select_medicine_button
        )

        self.medicine_info_label = QLabel(
            "No medicine selected"
        )
        self.medicine_info_label.setObjectName(
            "medicineInfo"
        )
        self.medicine_info_label.setWordWrap(True)
        layout.addWidget(self.medicine_info_label)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        self.batch_input = QLineEdit()
        self.batch_input.setPlaceholderText(
            "Example DH2600011"
        )

        self.expiry_input = QDateEdit()
        self.expiry_input.setCalendarPopup(True)
        self.expiry_input.setDisplayFormat(
            "dd/MM/yyyy"
        )
        self.expiry_input.setMinimumDate(
            QDate.currentDate().addDays(1)
        )
        self.expiry_input.setDate(
            QDate.currentDate().addYears(1)
        )

        self.quantity_input = QSpinBox()
        self.quantity_input.setRange(
            1,
            1_000_000,
        )
        self.quantity_input.setValue(1)

        self.price_input = QLineEdit()
        self.price_input.setPlaceholderText(
            "Price per unit in MMK"
        )

        grid.addWidget(
            QLabel("Batch Number *"),
            0,
            0,
        )
        grid.addWidget(
            QLabel("Expiry Date *"),
            0,
            1,
        )
        grid.addWidget(self.batch_input, 1, 0)
        grid.addWidget(self.expiry_input, 1, 1)

        grid.addWidget(
            QLabel("Quantity *"),
            2,
            0,
        )
        grid.addWidget(
            QLabel("Purchase Price (MMK) *"),
            2,
            1,
        )
        grid.addWidget(self.quantity_input, 3, 0)
        grid.addWidget(self.price_input, 3, 1)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        layout.addLayout(grid)

        self.add_item_button = QPushButton(
            "+ Add Item to Receipt"
        )
        self.add_item_button.setObjectName(
            "primaryButton"
        )
        self.add_item_button.clicked.connect(
            self.add_item
        )

        layout.addWidget(self.add_item_button)

        return card

    def create_notes_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)

        title = QLabel("Notes (Optional)")
        title.setObjectName("sectionTitleSmall")

        self.notes_input = QTextEdit()
        self.notes_input.setPlaceholderText(
            "Enter any notes about this receipt..."
        )
        self.notes_input.setFixedHeight(82)

        layout.addWidget(title)
        layout.addWidget(self.notes_input)

        return card

    def create_receipt_items_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        header_row = QHBoxLayout()

        title = QLabel("Receipt Items")
        title.setObjectName("sectionTitle")

        self.item_count_label = QLabel("0 items")
        self.item_count_label.setObjectName(
            "mutedLabel"
        )

        header_row.addWidget(title)
        header_row.addStretch()
        header_row.addWidget(
            self.item_count_label
        )

        layout.addLayout(header_row)

        self.items_table = QTableWidget()
        self.items_table.setColumnCount(8)
        self.items_table.setHorizontalHeaderLabels(
            [
                "Code",
                "Medicine",
                "Batch",
                "Expiry",
                "Unit",
                "Qty",
                "Unit Price",
                "Line Total",
            ]
        )
        self.items_table.setAlternatingRowColors(True)
        self.items_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.items_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.items_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.items_table.verticalHeader().setVisible(
            False
        )
        self.items_table.setMinimumHeight(440)

        header = self.items_table.horizontalHeader()
        header.setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch,
        )

        layout.addWidget(self.items_table, 1)

        summary = QFrame()
        summary.setObjectName("summaryPanel")

        summary_layout = QHBoxLayout(summary)
        summary_layout.setContentsMargins(
            14,
            12,
            14,
            12,
        )

        self.total_items_value = QLabel("0")
        self.total_items_value.setObjectName(
            "summaryValue"
        )

        self.total_amount_value = QLabel(
            "0.00 MMK"
        )
        self.total_amount_value.setObjectName(
            "summaryValue"
        )

        item_group = QVBoxLayout()
        item_group.addWidget(QLabel("Total Items"))
        item_group.addWidget(
            self.total_items_value
        )

        amount_group = QVBoxLayout()
        amount_group.addWidget(
            QLabel("Receipt Total")
        )
        amount_group.addWidget(
            self.total_amount_value
        )

        self.remove_button = QPushButton(
            "Remove Selected"
        )
        self.remove_button.setObjectName(
            "dangerButton"
        )
        self.remove_button.clicked.connect(
            self.remove_selected_item
        )

        self.clear_button = QPushButton("Clear All")
        self.clear_button.setObjectName(
            "secondaryButton"
        )
        self.clear_button.clicked.connect(
            self.clear_receipt
        )

        self.receive_button = QPushButton(
            "Receive Stock"
        )
        self.receive_button.setObjectName(
            "primaryButton"
        )
        self.receive_button.setEnabled(False)
        self.receive_button.clicked.connect(
            self.receive_current_stock
        )

        summary_layout.addLayout(item_group)
        summary_layout.addSpacing(30)
        summary_layout.addLayout(amount_group)
        summary_layout.addStretch()
        summary_layout.addWidget(self.remove_button)
        summary_layout.addWidget(self.clear_button)
        summary_layout.addWidget(self.receive_button)

        layout.addWidget(summary)

        return card

    def apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget {
                color: #17324D;
                font-size: 13px;
            }

            QLabel#pageTitle {
                font-size: 27px;
                font-weight: bold;
                color: #17324D;
            }

            QLabel#pageSubtitle {
                color: #64748B;
                font-size: 14px;
            }

            QLabel#sectionTitle {
                color: #16324F;
                font-size: 17px;
                font-weight: bold;
            }

            QLabel#sectionTitleSmall {
                color: #16324F;
                font-size: 14px;
                font-weight: bold;
            }

            QLabel#mutedLabel {
                color: #64748B;
            }

            QLabel#badgeTitle {
                color: #64748B;
                font-size: 11px;
            }

            QLabel#badgeValue {
                color: #168C8C;
                font-size: 20px;
                font-weight: bold;
            }

            QLabel#medicineInfo {
                background: #F4F7FA;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                padding: 9px;
                color: #475569;
            }

            QLabel#summaryValue {
                color: #168C8C;
                font-size: 18px;
                font-weight: bold;
            }

            QFrame#receiptBadge,
            QFrame#card,
            QFrame#summaryPanel {
                background: white;
                border: 1px solid #CBD5E1;
                border-radius: 10px;
            }

            QFrame#summaryPanel {
                background: #F4F7FA;
            }

            QLineEdit,
            QComboBox,
            QDateEdit,
            QSpinBox,
            QTextEdit {
                min-height: 38px;
                padding-left: 9px;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                background: white;
            }

            QLineEdit:focus,
            QComboBox:focus,
            QDateEdit:focus,
            QSpinBox:focus,
            QTextEdit:focus {
                border: 2px solid #16324F;
            }

            QPushButton#medicineSelectButton {
                min-height: 42px;
                padding: 0 12px;
                text-align: left;
                background: white;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
            }

            QPushButton#medicineSelectButton:hover {
                border: 2px solid #16324F;
            }

            QPushButton#primaryButton {
                min-height: 42px;
                padding: 0 18px;
                background: #16324F;
                color: white;
                border: none;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#primaryButton:hover {
                background: #1F6F8B;
            }

            QPushButton#primaryButton:disabled {
                background: #CBD5E1;
                color: white;
            }

            QPushButton#secondaryButton {
                min-height: 40px;
                padding: 0 16px;
                background: white;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#secondaryButton:hover {
                background: #F4F7FA;
            }

            QPushButton#dangerButton {
                min-height: 40px;
                padding: 0 16px;
                background: white;
                color: #B64B43;
                border: 1px solid #E6B4AF;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#dangerButton:hover {
                background: #FFF0EE;
            }

            QTableWidget {
                background: white;
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                gridline-color: #EEF3F7;
                alternate-background-color: #F8FAFC;
                selection-background-color: #E2E8F0;
                selection-color: #17324D;
            }

            QHeaderView::section {
                background: #16324F;
                color: white;
                padding: 10px;
                border: none;
                font-weight: bold;
            }
            """
        )

    def load_receipt_number(self) -> None:
        self.receipt_number_label.setText(
            generate_next_receipt_number()
        )

    def load_suppliers(self) -> None:
        suppliers = get_active_suppliers()

        self.supplier_combo.clear()

        for supplier in suppliers:
            label = (
                f"{supplier['supplier_code']} - "
                f"{supplier['supplier_name']}"
            )

            self.supplier_combo.addItem(
                label,
                supplier["supplier_id"],
            )

    def load_medicines(self) -> None:
        self.medicines = get_active_medicines()

    def open_restock_requests(self) -> None:
        requests = get_restock_requests("Pending")
        dialog = QDialog(self)
        dialog.setWindowTitle("Pending Supplier Restock Requests")
        dialog.resize(1050, 560)
        layout = QVBoxLayout(dialog)

        title = QLabel("Pending Supplier Restock Requests")
        title.setObjectName("dialogTitle")
        subtitle = QLabel(
            "Select a request and prepare its supplier delivery in Warehouse Receipt."
        )
        subtitle.setObjectName("dialogSubtitle")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        table = QTableWidget(0, 8)
        table.setHorizontalHeaderLabels(
            [
                "Request No.",
                "Branch",
                "Code",
                "Medicine",
                "Supplier",
                "Requested Qty",
                "Requested By",
                "Created",
            ]
        )
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        table.setRowCount(len(requests))
        for row_index, request in enumerate(requests):
            created = request.get("created_at")
            created_text = (
                created.astimezone().strftime("%Y-%m-%d %H:%M")
                if hasattr(created, "astimezone")
                else str(created or "")
            )
            values = [
                request.get("request_no", ""),
                request.get("branch_name", ""),
                request.get("medicine_code", ""),
                request.get("medicine_name", ""),
                request.get("supplier_name") or "Not selected",
                request.get("requested_quantity", 0),
                request.get("requested_by", ""),
                created_text,
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, request)
                table.setItem(row_index, column, item)
        layout.addWidget(table, 1)

        count_label = QLabel(
            f"{len(requests)} pending request"
            if len(requests) == 1
            else f"{len(requests)} pending requests"
        )
        count_label.setObjectName("mutedLabel")
        close_button = QPushButton("Close")
        close_button.setObjectName("secondaryButton")
        close_button.clicked.connect(dialog.reject)
        prepare_button = QPushButton("Prepare Receipt")
        prepare_button.setObjectName("primaryButton")
        prepare_button.setEnabled(bool(requests))

        def prepare_selected() -> None:
            row = table.currentRow()
            if row < 0:
                QMessageBox.warning(
                    dialog,
                    "No Request Selected",
                    "Please select a restock request.",
                )
                return
            item = table.item(row, 0)
            request = item.data(Qt.ItemDataRole.UserRole) if item else None
            if request:
                self.prepare_restock_receipt(request)
                dialog.accept()

        prepare_button.clicked.connect(prepare_selected)
        table.doubleClicked.connect(lambda _index: prepare_selected())
        buttons = QHBoxLayout()
        buttons.addWidget(count_label)
        buttons.addStretch()
        buttons.addWidget(close_button)
        buttons.addWidget(prepare_button)
        layout.addLayout(buttons)
        dialog.setStyleSheet(self.styleSheet())
        dialog.exec()

    def prepare_restock_receipt(self, request: dict) -> None:
        """Prefill a pending request; receiving it will close the request."""

        self.clear_receipt()
        self.current_restock_request = dict(request)

        supplier_id = request.get("supplier_id")
        if supplier_id is not None:
            index = self.supplier_combo.findData(supplier_id)
            if index >= 0:
                self.supplier_combo.setCurrentIndex(index)

        medicine_id = request.get("medicine_id")
        self.selected_medicine = next(
            (
                medicine
                for medicine in self.medicines
                if medicine.get("medicine_id") == medicine_id
            ),
            None,
        )
        self.update_selected_medicine()
        self.quantity_input.setValue(
            max(int(request.get("requested_quantity") or 1), 1)
        )
        self.notes_input.setPlainText(
            f"Restock request {request.get('request_no', '')} for "
            f"{request.get('branch_name', '')}. Reason: "
            f"{request.get('reason', '')}"
        )
        self.select_medicine_button.setFocus()
        QMessageBox.information(
            self,
            "Receipt Prepared",
            f"{request.get('request_no', 'Restock request')} is prepared.\n\n"
            "Enter the new batch, expiry date, purchase price, and supplier "
            "invoice. Then add the item and receive stock.",
        )

    def open_medicine_dialog(self) -> None:
        if not self.medicines:
            QMessageBox.warning(
                self,
                "No Medicines",
                "No active medicines are available.",
            )
            return

        dialog = MedicineSearchDialog(
            self.medicines,
            self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.selected_medicine = (
                dialog.selected_medicine
            )
            self.update_selected_medicine()

    def update_selected_medicine(self) -> None:
        medicine = self.selected_medicine

        if not medicine:
            self.select_medicine_button.setText(
                "Search and select medicine..."
            )
            self.medicine_info_label.setText(
                "No medicine selected"
            )
            self.batch_input.clear()
            return

        self.select_medicine_button.setText(
            f"{medicine['medicine_code']} - "
            f"{medicine['medicine_name']}"
        )

        generic = (
            medicine.get("generic_name") or "-"
        )
        unit = medicine.get("unit") or "-"

        self.medicine_info_label.setText(
            f"Generic: {generic}   •   Unit: {unit}"
        )

        prefix = (
            medicine.get("batch_prefix")
            or medicine["medicine_code"]
        ).upper()

        self.batch_input.setText(
            generate_next_batch_number(prefix)
        )

    def add_item(self) -> None:
        medicine = self.selected_medicine

        if not medicine:
            QMessageBox.warning(
                self,
                "Missing Medicine",
                "Please select a medicine.",
            )
            return

        batch_number = (
            self.batch_input.text()
            .strip()
            .upper()
        )

        price_text = (
            self.price_input.text()
            .strip()
            .replace(",", "")
        )

        quantity = self.quantity_input.value()

        if not batch_number or not price_text:
            QMessageBox.warning(
                self,
                "Missing Information",
                (
                    "Batch number and purchase "
                    "price are required."
                ),
            )
            return

        try:
            purchase_price = Decimal(price_text)

            if purchase_price <= 0:
                raise InvalidOperation

        except (InvalidOperation, ValueError):
            QMessageBox.warning(
                self,
                "Invalid Purchase Price",
                (
                    "Purchase price must be "
                    "greater than zero."
                ),
            )
            return

        duplicate_exists = any(
            item["medicine_id"]
            == medicine["medicine_id"]
            and item["batch_number"]
            == batch_number
            for item in self.receipt_items
        )

        if duplicate_exists:
            QMessageBox.warning(
                self,
                "Duplicate Item",
                (
                    "This medicine and batch are "
                    "already in the current receipt."
                ),
            )
            return

        batch_is_new, batch_message = validate_new_warehouse_batch(
            medicine["medicine_id"],
            batch_number,
        )

        if not batch_is_new:
            QMessageBox.warning(
                self,
                "Batch Already Exists",
                batch_message,
            )
            return

        item = {
            "medicine_id": medicine["medicine_id"],
            "medicine_code": medicine["medicine_code"],
            "medicine_name": medicine["medicine_name"],
            "batch_number": batch_number,
            "expiry_date": (
                self.expiry_input.date().toString(
                    "yyyy-MM-dd"
                )
            ),
            "unit": medicine.get("unit") or "",
            "quantity_received": quantity,
            "purchase_price": purchase_price,
            "line_total": purchase_price * quantity,
        }

        self.receipt_items.append(item)

        self.refresh_items_table()
        self.clear_item_form()

    def refresh_items_table(self) -> None:
        self.items_table.setRowCount(
            len(self.receipt_items)
        )

        for row, item in enumerate(
            self.receipt_items
        ):
            values = [
                item["medicine_code"],
                item["medicine_name"],
                item["batch_number"],
                item["expiry_date"],
                item["unit"],
                item["quantity_received"],
                f"{item['purchase_price']:,.2f}",
                f"{item['line_total']:,.2f}",
            ]

            for column, value in enumerate(values):
                table_item = QTableWidgetItem(
                    str(value)
                )

                if column in {5, 6, 7}:
                    table_item.setTextAlignment(
                        Qt.AlignmentFlag.AlignCenter
                    )

                self.items_table.setItem(
                    row,
                    column,
                    table_item,
                )

        count = len(self.receipt_items)
        total = sum(
            item["line_total"]
            for item in self.receipt_items
        )

        self.item_count_label.setText(
            "1 item"
            if count == 1
            else f"{count} items"
        )

        self.total_items_value.setText(str(count))
        self.total_amount_value.setText(
            f"{total:,.2f} MMK"
        )
        self.receive_button.setEnabled(count > 0)

    def clear_item_form(self) -> None:
        self.selected_medicine = None
        self.select_medicine_button.setText(
            "Search and select medicine..."
        )
        self.medicine_info_label.setText(
            "No medicine selected"
        )
        self.batch_input.clear()
        self.quantity_input.setValue(1)
        self.price_input.clear()
        self.expiry_input.setDate(
            QDate.currentDate().addYears(1)
        )

    def remove_selected_item(self) -> None:
        row = self.items_table.currentRow()

        if row < 0:
            QMessageBox.warning(
                self,
                "No Item Selected",
                "Please select an item from the table.",
            )
            return

        self.receipt_items.pop(row)
        self.refresh_items_table()

    def receive_current_stock(self) -> None:
        if not self.receipt_items:
            QMessageBox.warning(
                self,
                "No Items",
                "Please add at least one medicine.",
            )
            return

        receipt_data = {
            "receipt_no": (
                self.receipt_number_label.text()
                .strip()
            ),
            "receipt_date": (
                self.receipt_date_input.date()
                .toString("yyyy-MM-dd")
            ),
            "supplier_id": (
                self.supplier_combo.currentData()
            ),
            "supplier_invoice_no": (
                self.invoice_input.text().strip()
            ),
            "notes": (
                self.notes_input
                .toPlainText()
                .strip()
            ),
            "restock_request_id": (
                getattr(self, "current_restock_request", None).get(
                    "restock_request_id"
                )
                if getattr(self, "current_restock_request", None)
                else None
            ),
        }

        success, message = receive_stock(
            receipt_data,
            self.receipt_items,
        )

        if success:
            QMessageBox.information(
                self,
                "Stock Received",
                message,
            )
            self.reset_after_save()
            self.load_receipt_number()
        else:
            QMessageBox.critical(
                self,
                "Error Receiving Stock",
                message,
            )

    def reset_after_save(self) -> None:
        self.receipt_items.clear()
        self.current_restock_request = None
        self.invoice_input.clear()
        self.notes_input.clear()
        self.receipt_date_input.setDate(
            QDate.currentDate()
        )
        self.clear_item_form()
        self.refresh_items_table()

        if self.supplier_combo.count() > 0:
            self.supplier_combo.setCurrentIndex(0)

    def clear_receipt(self) -> None:
        if self.receipt_items:
            answer = QMessageBox.question(
                self,
                "Clear Receipt",
                (
                    "Remove all items from "
                    "the current receipt?"
                ),
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
            )

            if (
                answer
                != QMessageBox.StandardButton.Yes
            ):
                return

        self.reset_after_save()


if __name__ == "__main__":
    import sys
    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv)

    window = WarehouseWindow()
    window.resize(1500, 900)
    window.show()

    sys.exit(app.exec())
