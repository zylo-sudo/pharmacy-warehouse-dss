import math
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.stock_transfer_service import (
    create_stock_transfer,
    generate_next_transfer_number,
    get_active_branches,
    get_branch_minimum_stock,
    get_warehouse_stock,
    save_branch_minimum_stock,
)


class StockTransferWindow(QWidget):
    """Warehouse-to-branch transfer page with paginated stock loading."""

    PAGE_SIZE = 20

    def __init__(
        self,
        current_user_id: int | None = None,
    ) -> None:
        super().__init__()

        self.current_user_id = current_user_id
        self.transfer_items: list[dict] = []

        self.current_page = 1
        self.total_records = 0
        self.total_pages = 1
        self.action_context: dict | None = None

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(
            self.reset_page_and_load_stock
        )

        self.setup_ui()
        self.load_branches()
        self.load_next_transfer_number()
        self.load_warehouse_stock()

    def setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(30, 25, 30, 25)
        root_layout.setSpacing(20)

        title = QLabel("Stock Transfer")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "Transfer medicine batches from the warehouse "
            "to a pharmacy branch."
        )
        subtitle.setObjectName("pageSubtitle")

        root_layout.addWidget(title)
        root_layout.addWidget(subtitle)

        self.action_banner = QFrame()
        self.action_banner.setObjectName("actionBanner")
        action_banner_layout = QHBoxLayout(self.action_banner)
        action_banner_layout.setContentsMargins(14, 10, 14, 10)
        self.action_banner_label = QLabel()
        self.action_banner_label.setWordWrap(True)
        self.action_banner_label.setObjectName("actionBannerLabel")
        clear_action_button = QPushButton("Clear Action")
        clear_action_button.setObjectName("secondaryButton")
        clear_action_button.clicked.connect(self.clear_action_context)
        action_banner_layout.addWidget(self.action_banner_label, 1)
        action_banner_layout.addWidget(clear_action_button)
        self.action_banner.hide()
        root_layout.addWidget(self.action_banner)

        content_layout = QHBoxLayout()
        content_layout.setSpacing(20)
        content_layout.addWidget(self.create_form_card(), 1)
        content_layout.addWidget(self.create_list_card(), 2)

        root_layout.addLayout(content_layout, 1)
        self.apply_styles()

    def create_form_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(18)

        section_title = QLabel("Transfer Details")
        section_title.setObjectName("sectionTitle")
        layout.addWidget(section_title)

        form = QFormLayout()
        form.setVerticalSpacing(13)

        self.transfer_number_input = QLineEdit()
        self.transfer_number_input.setReadOnly(True)

        self.branch_combo = QComboBox()
        # Only react when the user actively chooses a destination branch.
        # This avoids the branch selector being reset by programmatic index
        # changes while the branch list is loaded/refreshed.
        self.branch_combo.activated.connect(
            self.on_destination_branch_changed
        )

        self.quantity_input = QSpinBox()
        self.quantity_input.setMinimum(1)
        self.quantity_input.setMaximum(1)
        self.quantity_input.setButtonSymbols(
            QAbstractSpinBox.ButtonSymbols.NoButtons
        )

        self.selling_price_input = QLineEdit()
        self.selling_price_input.setPlaceholderText(
            "Enter selling price"
        )

        self.minimum_stock_input = QSpinBox()
        self.minimum_stock_input.setRange(0, 1_000_000)
        self.minimum_stock_input.setSpecialValueText("")
        self.minimum_stock_input.setButtonSymbols(
            QAbstractSpinBox.ButtonSymbols.NoButtons
        )

        self.save_minimum_button = QPushButton("Save Minimum")
        self.save_minimum_button.setObjectName("secondaryButton")
        self.save_minimum_button.clicked.connect(
            self.save_minimum_stock
        )

        form.addRow("Transfer Number:", self.transfer_number_input)
        form.addRow("Destination Branch:", self.branch_combo)
        form.addRow("Transfer Quantity:", self.quantity_input)
        form.addRow(
            "Selling Price (per unit):",
            self.selling_price_input,
        )
        minimum_row = QHBoxLayout()
        minimum_row.addWidget(self.minimum_stock_input, 1)
        minimum_row.addWidget(self.save_minimum_button)
        form.addRow("Minimum Stock:", minimum_row)

        layout.addLayout(form)

        add_button = QPushButton("Add Selected Batch")
        add_button.setObjectName("primaryButton")
        add_button.clicked.connect(self.add_selected_batch)
        layout.addWidget(add_button)

        selected_title = QLabel("Selected Items")
        selected_title.setObjectName("sectionTitle")
        layout.addWidget(selected_title)

        self.selected_table = QTableWidget()
        self.selected_table.setColumnCount(5)
        self.selected_table.setHorizontalHeaderLabels(
            [
                "Medicine",
                "Batch",
                "Quantity",
                "Selling Price",
                "Remove",
            ]
        )
        self.selected_table.setAlternatingRowColors(True)
        self.selected_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.selected_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.selected_table.verticalHeader().setVisible(False)

        selected_header = self.selected_table.horizontalHeader()
        selected_header.setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        selected_header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.Stretch,
        )

        layout.addWidget(self.selected_table, 1)

        self.total_label = QLabel("Total Quantity: 0")
        self.total_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.total_label)

        button_layout = QHBoxLayout()

        transfer_button = QPushButton("Complete Transfer")
        transfer_button.setObjectName("primaryButton")
        transfer_button.clicked.connect(self.complete_transfer)

        clear_button = QPushButton("Clear")
        clear_button.setObjectName("secondaryButton")
        clear_button.clicked.connect(self.clear_form)

        button_layout.addWidget(transfer_button)
        button_layout.addWidget(clear_button)
        layout.addLayout(button_layout)

        return card

    def create_list_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 18)
        layout.setSpacing(15)

        title_row = QHBoxLayout()

        section_title = QLabel("Warehouse Inventory")
        section_title.setObjectName("sectionTitle")

        self.result_count_label = QLabel("0 available batches")
        self.result_count_label.setObjectName("mutedLabel")

        title_row.addWidget(section_title)
        title_row.addStretch()
        title_row.addWidget(self.result_count_label)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search medicine code, name, generic, or batch..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.schedule_search)

        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(
            [
                "Code",
                "Medicine",
                "Generic",
                "Batch",
                "Expiry",
                "Available",
                "Purchase Price",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.cellDoubleClicked.connect(
            self.load_selected_stock
        )
        self.table.cellClicked.connect(
            self.on_stock_row_clicked
        )
        self.table.itemSelectionChanged.connect(
            self.update_quantity_limit
        )
        self.table.itemSelectionChanged.connect(
            self.load_current_minimum_stock
        )

        header = self.table.horizontalHeader()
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

        layout.addLayout(title_row)
        layout.addWidget(self.search_input)
        layout.addWidget(self.table, 1)
        layout.addWidget(pagination_bar)

        return card

    def load_next_transfer_number(self) -> None:
        self.transfer_number_input.setText(
            generate_next_transfer_number()
        )

    def load_branches(self) -> None:
        current_branch_id = self.branch_combo.currentData()

        self.branch_combo.blockSignals(True)
        self.branch_combo.clear()
        self.branch_combo.addItem(
            "Select destination branch",
            None,
        )

        selected_index = 0

        for branch in get_active_branches():
            self.branch_combo.addItem(
                f"{branch['branch_code']} - {branch['branch_name']}",
                branch["branch_id"],
            )

            if branch["branch_id"] == current_branch_id:
                selected_index = self.branch_combo.count() - 1

        self.branch_combo.setCurrentIndex(selected_index)
        self.branch_combo.blockSignals(False)

    def on_destination_branch_changed(self, _index: int) -> None:
        """Reset transfer items only after the user chooses a branch."""
        self.transfer_items.clear()
        self.load_transfer_items()

        self.quantity_input.setMaximum(1)
        self.quantity_input.setValue(1)
        self.selling_price_input.clear()

        # Load the minimum stock for the newly selected destination branch.
        self.load_current_minimum_stock()

    def schedule_search(self) -> None:
        self.search_timer.start()

    def reset_page_and_load_stock(self) -> None:
        self.search_timer.stop()
        self.current_page = 1
        self.load_warehouse_stock()

    def load_warehouse_stock(self) -> None:
        action_context = self.action_context or {}
        stocks, total_records = get_warehouse_stock(
            search_text=self.search_input.text().strip(),
            page=self.current_page,
            page_size=self.PAGE_SIZE,
            medicine_id=action_context.get("medicine_id"),
            batch_number=action_context.get("batch_number", ""),
        )

        self.total_records = total_records
        self.total_pages = max(
            1,
            math.ceil(self.total_records / self.PAGE_SIZE),
        )

        if self.current_page > self.total_pages:
            self.current_page = self.total_pages
            stocks, total_records = get_warehouse_stock(
                search_text=self.search_input.text().strip(),
                page=self.current_page,
                page_size=self.PAGE_SIZE,
                medicine_id=action_context.get("medicine_id"),
                batch_number=action_context.get("batch_number", ""),
            )
            self.total_records = total_records

        self.table.setRowCount(len(stocks))

        for row_index, stock in enumerate(stocks):
            expiry = stock.get("expiry_date")

            if isinstance(expiry, datetime):
                expiry_text = expiry.strftime("%Y-%m-%d")
            else:
                expiry_text = "" if expiry is None else str(expiry)

            values = [
                stock["medicine_code"],
                stock["medicine_name"],
                stock["generic_name"],
                stock["batch_number"],
                expiry_text,
                f"{stock['quantity_available']:,}",
                f"{stock['purchase_price']:,.2f}",
            ]

            for column_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))

                if column_index == 0:
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        stock,
                    )

                if column_index in (5, 6):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignCenter
                    )

                self.table.setItem(
                    row_index,
                    column_index,
                    item,
                )

        self.result_count_label.setText(
            "1 available batch"
            if self.total_records == 1
            else f"{self.total_records:,} available batches"
        )

        self.update_pagination_controls()
        self.quantity_input.setMaximum(1)
        self.quantity_input.setValue(1)
        self._select_action_stock(stocks)

    def prepare_action(self, context: dict) -> None:
        """Open this page for one decision-support recommendation."""
        self.action_context = dict(context or {})
        self.transfer_items.clear()
        self.load_transfer_items()
        self.load_branches()

        branch_id = self.action_context.get("branch_id")
        if branch_id is not None:
            branch_index = self.branch_combo.findData(branch_id)
            if branch_index >= 0:
                self.branch_combo.setCurrentIndex(branch_index)

        medicine = (
            self.action_context.get("medicine_name")
            or self.action_context.get("medicine_code")
            or "selected medicine"
        )
        reason = self.action_context.get("status", "Stock recommendation")
        batch = self.action_context.get("batch_number")
        batch_text = f" • Batch {batch}" if batch else ""
        self.action_banner_label.setText(
            f"Decision Support: {reason} • {medicine}{batch_text}. "
            "The earliest valid warehouse batch is selected first (FEFO). "
            "Review the quantity, selling price, and minimum stock before completing."
        )
        self.action_banner.show()

        self.search_input.blockSignals(True)
        self.search_input.setText(
            str(self.action_context.get("medicine_code") or medicine)
        )
        self.search_input.blockSignals(False)
        self.current_page = 1
        self.load_warehouse_stock()

    def _select_action_stock(self, stocks: list[dict]) -> None:
        if not self.action_context or not stocks:
            return

        target_id = self.action_context.get("medicine_id")
        target_batch = str(
            self.action_context.get("batch_number") or ""
        ).strip()
        selected_row = 0
        for row_index, stock in enumerate(stocks):
            if target_id and stock.get("medicine_id") != target_id:
                continue
            if target_batch and stock.get("batch_number") != target_batch:
                continue
            selected_row = row_index
            break

        self.table.selectRow(selected_row)
        self.update_quantity_limit()
        self.load_current_minimum_stock()

        recommended = int(
            self.action_context.get("recommended_quantity") or 0
        )
        available = int(stocks[selected_row].get("quantity_available") or 0)
        if recommended > 0 and available > 0:
            self.quantity_input.setValue(min(recommended, available))

    def clear_action_context(self) -> None:
        self.action_context = None
        self.action_banner.hide()
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        self.current_page = 1
        self.load_warehouse_stock()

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
            self.load_warehouse_stock()

    def go_to_next_page(self) -> None:
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.load_warehouse_stock()

    def get_selected_stock(self) -> dict | None:
        selected_row = self.table.currentRow()

        if selected_row < 0:
            return None

        stock_item = self.table.item(selected_row, 0)

        if stock_item is None:
            return None

        return stock_item.data(Qt.ItemDataRole.UserRole)

    def update_quantity_limit(self) -> None:
        stock = self.get_selected_stock()

        if not stock:
            self.quantity_input.setMaximum(1)
            self.quantity_input.setValue(1)
            return

        maximum = max(
            1,
            int(stock.get("quantity_available", 1)),
        )
        self.quantity_input.setMaximum(maximum)

        if self.quantity_input.value() > maximum:
            self.quantity_input.setValue(maximum)

    def load_current_minimum_stock(self) -> None:
        branch_id = self.branch_combo.currentData()
        stock = self.get_selected_stock()

        self.minimum_stock_input.blockSignals(True)
        if branch_id is None or not stock:
            self.minimum_stock_input.setValue(0)
        else:
            minimum = get_branch_minimum_stock(
                branch_id,
                stock["medicine_id"],
            )
            self.minimum_stock_input.setValue(
                0 if minimum is None else minimum
            )
        self.minimum_stock_input.blockSignals(False)

    def save_minimum_stock(self) -> None:
        branch_id = self.branch_combo.currentData()
        stock = self.get_selected_stock()

        if branch_id is None:
            QMessageBox.warning(
                self,
                "Missing Information",
                "Please select a destination branch.",
            )
            return
        if not stock:
            QMessageBox.warning(
                self,
                "No Stock Selected",
                "Please select a warehouse medicine batch.",
            )
            return

        success, message = save_branch_minimum_stock(
            branch_id,
            stock["medicine_id"],
            self.minimum_stock_input.value(),
            self.current_user_id,
        )
        if success:
            QMessageBox.information(self, "Success", message)
        else:
            QMessageBox.critical(self, "Save Failed", message)

    def on_stock_row_clicked(
        self,
        row: int,
        _column: int,
    ) -> None:
        """Refresh the quantity limit whenever a warehouse row is clicked."""
        self.table.selectRow(row)
        self.update_quantity_limit()
        self.load_current_minimum_stock()

    def load_selected_stock(
        self,
        row: int,
        _column: int,
    ) -> None:
        self.table.selectRow(row)
        self.update_quantity_limit()
        self.load_current_minimum_stock()

    def add_selected_batch(self) -> None:
        stock = self.get_selected_stock()

        if not stock:
            QMessageBox.warning(
                self,
                "No Stock Selected",
                "Please select a warehouse stock row.",
            )
            return

        transfer_quantity = self.quantity_input.value()
        minimum_stock = self.minimum_stock_input.value()

        if minimum_stock <= 0:
            QMessageBox.warning(
                self,
                "Minimum Stock Required",
                "Please enter a minimum stock value greater than 0.",
            )
            return

        try:
            selling_price = float(
                self.selling_price_input.text().strip()
            )
        except ValueError:
            QMessageBox.warning(
                self,
                "Invalid Selling Price",
                "Please enter a valid selling price.",
            )
            return

        if selling_price <= 0:
            QMessageBox.warning(
                self,
                "Invalid Selling Price",
                "Selling price must be greater than 0.",
            )
            return

        available_quantity = int(
            stock["quantity_available"]
        )

        if transfer_quantity > available_quantity:
            QMessageBox.warning(
                self,
                "Insufficient Stock",
                f"Only {available_quantity} units are available.",
            )
            return

        for item in self.transfer_items:
            if (
                item["warehouse_stock_id"]
                == stock["warehouse_stock_id"]
            ):
                new_quantity = (
                    item["quantity"] + transfer_quantity
                )

                if new_quantity > available_quantity:
                    QMessageBox.warning(
                        self,
                        "Insufficient Stock",
                        f"Total selected quantity cannot exceed "
                        f"{available_quantity}.",
                    )
                    return

                item["quantity"] = new_quantity
                item["selling_price"] = selling_price
                item["minimum_stock"] = minimum_stock

                self.load_transfer_items()
                self.quantity_input.setValue(1)
                self.selling_price_input.clear()
                return

        self.transfer_items.append(
            {
                "warehouse_stock_id": (
                    stock["warehouse_stock_id"]
                ),
                "medicine_id": stock["medicine_id"],
                "medicine_name": stock["medicine_name"],
                "batch_number": stock["batch_number"],
                "quantity": transfer_quantity,
                "available_quantity": available_quantity,
                "purchase_price": stock["purchase_price"],
                "selling_price": selling_price,
                "minimum_stock": minimum_stock,
            }
        )

        self.load_transfer_items()
        self.quantity_input.setValue(1)
        self.selling_price_input.clear()

    def load_transfer_items(self) -> None:
        self.selected_table.setRowCount(
            len(self.transfer_items)
        )

        total_quantity = 0

        for row_index, item in enumerate(
            self.transfer_items
        ):
            total_quantity += item["quantity"]

            values = [
                item["medicine_name"],
                item["batch_number"],
                item["quantity"],
                f"{float(item['selling_price']):,.2f}",
            ]

            for column_index, value in enumerate(values):
                self.selected_table.setItem(
                    row_index,
                    column_index,
                    QTableWidgetItem(str(value)),
                )

            remove_button = QPushButton("Remove")
            remove_button.setObjectName("removeButton")
            remove_button.clicked.connect(
                lambda _checked=False, row=row_index:
                self.remove_transfer_item(row)
            )
            self.selected_table.setCellWidget(
                row_index,
                4,
                remove_button,
            )

        self.total_label.setText(
            f"Total Quantity: {total_quantity:,}"
        )

    def remove_transfer_item(self, row_index: int) -> None:
        if 0 <= row_index < len(self.transfer_items):
            self.transfer_items.pop(row_index)
            self.load_transfer_items()

    def complete_transfer(self) -> None:
        transfer_number = (
            self.transfer_number_input.text().strip()
        )
        branch_id = self.branch_combo.currentData()

        if not transfer_number:
            QMessageBox.warning(
                self,
                "Missing Information",
                "Transfer number is required.",
            )
            return

        if branch_id is None:
            QMessageBox.warning(
                self,
                "Missing Information",
                "Please select a destination branch.",
            )
            return

        if not self.transfer_items:
            QMessageBox.warning(
                self,
                "No Transfer Items",
                "Please add at least one medicine batch.",
            )
            return

        confirmation = QMessageBox.question(
            self,
            "Confirm Transfer",
            (
                "Are you sure you want to transfer these medicines "
                f"to {self.branch_combo.currentText()}?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
        )

        if confirmation != QMessageBox.StandardButton.Yes:
            return

        success, message = create_stock_transfer(
            {
                "transfer_no": transfer_number,
                "branch_id": branch_id,
                "notes": None,
                "created_by": self.current_user_id,
            },
            [
                {
                    "warehouse_stock_id": item[
                        "warehouse_stock_id"
                    ],
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                    "quantity": item["quantity"],
                    "selling_price": item["selling_price"],
                    "minimum_stock": item["minimum_stock"],
                }
                for item in self.transfer_items
            ],
        )

        if not success:
            QMessageBox.critical(
                self,
                "Transfer Failed",
                message,
            )
            return

        QMessageBox.information(self, "Success", message)

        self.clear_form()
        self.current_page = 1
        self.load_warehouse_stock()

    def clear_form(self) -> None:
        self.action_context = None
        self.action_banner.hide()
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        self.branch_combo.setCurrentIndex(0)
        self.quantity_input.setMaximum(1)
        self.quantity_input.setValue(1)
        self.selling_price_input.clear()
        self.minimum_stock_input.setValue(0)

        self.transfer_items.clear()
        self.load_transfer_items()
        self.load_next_transfer_number()

    def refresh_transfers(self) -> None:
        self.search_timer.stop()
        self.load_branches()
        self.load_next_transfer_number()
        self.current_page = 1
        self.load_warehouse_stock()

    def apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QLabel#pageTitle {
                color: #17324D;
                font-size: 26px;
                font-weight: bold;
            }

            QLabel#pageSubtitle,
            QLabel#mutedLabel {
                color: #64748B;
                font-size: 13px;
            }

            QLabel#pageLabel {
                color: #17324D;
                font-size: 12px;
                font-weight: bold;
            }

            QFrame#actionBanner {
                background-color: #E7F7F6;
                border: 1px solid #8FD3CF;
                border-radius: 7px;
            }

            QLabel#actionBannerLabel {
                color: #135E60;
                font-size: 13px;
                font-weight: 600;
            }

            QFrame#card {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }

            QFrame#paginationBar {
                background: transparent;
                border: none;
            }

            QLabel#sectionTitle {
                color: #17324D;
                font-size: 18px;
                font-weight: bold;
            }

            QLineEdit,
            QComboBox,
            QTextEdit,
            QSpinBox {
                min-height: 36px;
                padding-left: 8px;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                background-color: white;
            }

            QLineEdit:focus,
            QComboBox:focus,
            QTextEdit:focus,
            QSpinBox:focus {
                border: 2px solid #168C8C;
            }

            QPushButton#primaryButton {
                min-height: 40px;
                background-color: #16324F;
                color: white;
                border: none;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#secondaryButton,
            QPushButton#paginationButton {
                min-height: 38px;
                padding-left: 14px;
                padding-right: 14px;
                background-color: #D9EEF0;
                color: #17324D;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#paginationButton:disabled {
                color: #94A3B8;
                background-color: #EEF3F7;
                border-color: #E2E8F0;
            }

            QPushButton#removeButton {
                min-height: 28px;
                background-color: #f4e4e1;
                color: #8b3a32;
                border: 1px solid #ddbab5;
                border-radius: 5px;
            }

            QTableWidget {
                background-color: white;
                border: 1px solid #E2E8F0;
                gridline-color: #EEF3F7;
                alternate-background-color: #F8FAFC;
            }

            QTableWidget::item {
                padding: 6px;
            }

            QHeaderView::section {
                background-color: #16324F;
                color: white;
                padding: 8px;
                border: none;
                font-weight: bold;
            }
            """
        )


if __name__ == "__main__":
    import sys
    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    window = StockTransferWindow()
    window.resize(1400, 820)
    window.show()
    sys.exit(app.exec())
