from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMessageBox,
)

from modules.receipt_history_service import (
    get_receipts,
    get_receipt_items,
)


class ReceiptHistoryWindow(QWidget):
    """Display warehouse receipts and their items."""

    def __init__(self):
        super().__init__()

        self.receipts = []

        self.build_ui()
        self.load_receipts()

    def build_ui(self):
        main_layout = QVBoxLayout(self)

        # Page title and refresh button
        header_layout = QHBoxLayout()

        title_label = QLabel("Warehouse Receipt History")
        title_label.setStyleSheet(
            "font-size: 22px; font-weight: bold;"
        )

        refresh_button = QPushButton("Refresh")
        refresh_button.clicked.connect(self.load_receipts)

        header_layout.addWidget(title_label)
        header_layout.addStretch()
        header_layout.addWidget(refresh_button)

        main_layout.addLayout(header_layout)

        # Receipt list
        receipt_label = QLabel("Receipts")
        receipt_label.setStyleSheet(
            "font-size: 16px; font-weight: bold;"
        )

        main_layout.addWidget(receipt_label)

        self.receipt_table = QTableWidget()
        self.receipt_table.setColumnCount(6)
        self.receipt_table.setHorizontalHeaderLabels(
            [
                "Receipt No",
                "Date",
                "Supplier",
                "Supplier Invoice",
                "Items",
                "Status",
            ]
        )

        self.receipt_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.receipt_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.receipt_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.receipt_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        self.receipt_table.itemSelectionChanged.connect(
            self.load_selected_receipt_items
        )

        main_layout.addWidget(self.receipt_table)

        # Selected receipt items
        item_label = QLabel("Selected Receipt Items")
        item_label.setStyleSheet(
            "font-size: 16px; font-weight: bold;"
        )

        main_layout.addWidget(item_label)

        self.item_table = QTableWidget()
        self.item_table.setColumnCount(7)
        self.item_table.setHorizontalHeaderLabels(
            [
                "Medicine Code",
                "Medicine",
                "Generic Name",
                "Batch",
                "Expiry Date",
                "Quantity",
                "Purchase Price",
            ]
        )

        self.item_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.item_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )

        self.item_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        main_layout.addWidget(self.item_table)

        self.setStyleSheet(
            """
            QWidget {
                background-color: #F4FAF8;
                color: #163C3A;
            }

            QTableWidget {
                background-color: #FFFFFF;
                color: #163C3A;
                alternate-background-color: #F8FCFB;
                border: 1px solid #D6E7E4;
                gridline-color: #D6E7E4;
                selection-background-color: #DDF3EE;
                selection-color: #163C3A;
            }

            QTableWidget::item {
                color: #163C3A;
                padding: 6px;
            }

            QTableWidget::item:selected {
                color: #163C3A;
                background-color: #DDF3EE;
            }

            QHeaderView::section {
                background-color: #187C74;
                color: #FFFFFF;
                padding: 8px;
                border: none;
                font-weight: bold;
            }
            """
        )

    def load_receipts(self):
        """Load all warehouse receipts into the top table."""

        self.receipts = get_receipts()

        self.receipt_table.setRowCount(0)
        self.item_table.setRowCount(0)

        for receipt in self.receipts:
            row = self.receipt_table.rowCount()
            self.receipt_table.insertRow(row)

            receipt_no_item = QTableWidgetItem(
                receipt["receipt_no"]
            )

            # Store the database receipt ID inside the table item.
            receipt_no_item.setData(
                Qt.ItemDataRole.UserRole,
                receipt["receipt_id"],
            )

            self.receipt_table.setItem(
                row,
                0,
                receipt_no_item,
            )

            self.receipt_table.setItem(
                row,
                1,
                QTableWidgetItem(
                    str(receipt["receipt_date"])
                ),
            )

            self.receipt_table.setItem(
                row,
                2,
                QTableWidgetItem(
                    receipt["supplier_name"]
                ),
            )

            self.receipt_table.setItem(
                row,
                3,
                QTableWidgetItem(
                    receipt["supplier_invoice_no"] or ""
                ),
            )

            self.receipt_table.setItem(
                row,
                4,
                QTableWidgetItem(
                    str(receipt["total_items"])
                ),
            )

            self.receipt_table.setItem(
                row,
                5,
                QTableWidgetItem(
                    receipt["status"]
                ),
            )

    def load_selected_receipt_items(self):
        """Load items belonging to the selected receipt."""

        selected_rows = self.receipt_table.selectionModel().selectedRows()

        if not selected_rows:
            self.item_table.setRowCount(0)
            return

        selected_row = selected_rows[0].row()

        receipt_item = self.receipt_table.item(
            selected_row,
            0,
        )

        if receipt_item is None:
            return

        receipt_id = receipt_item.data(
            Qt.ItemDataRole.UserRole
        )

        items = get_receipt_items(receipt_id)

        self.item_table.setRowCount(0)

        for item in items:
            row = self.item_table.rowCount()
            self.item_table.insertRow(row)

            self.item_table.setItem(
                row,
                0,
                QTableWidgetItem(
                    item["medicine_code"]
                ),
            )

            self.item_table.setItem(
                row,
                1,
                QTableWidgetItem(
                    item["medicine_name"]
                ),
            )

            self.item_table.setItem(
                row,
                2,
                QTableWidgetItem(
                    item["generic_name"] or ""
                ),
            )

            self.item_table.setItem(
                row,
                3,
                QTableWidgetItem(
                    item["batch_number"]
                ),
            )

            self.item_table.setItem(
                row,
                4,
                QTableWidgetItem(
                    str(item["expiry_date"])
                ),
            )

            self.item_table.setItem(
                row,
                5,
                QTableWidgetItem(
                    str(item["quantity_received"])
                ),
            )

            self.item_table.setItem(
                row,
                6,
                QTableWidgetItem(
                    f"{item['purchase_price']:,.2f}"
                ),
            )

    def refresh_history(self):
        """Allow the main window to refresh this page."""

        self.load_receipts()