import re
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from modules.supplier_service import (
    add_supplier,
    generate_next_supplier_code,
    get_suppliers,
    update_supplier,
)


class SupplierWindow(QWidget):
    """Supplier management page."""

    def __init__(self) -> None:
        super().__init__()

        self.selected_supplier_id: int | None = None

        self.setup_ui()
        self.load_suppliers()
        self.load_next_supplier_code()

    def setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(30, 25, 30, 25)
        root_layout.setSpacing(20)

        title = QLabel("Supplier Management")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "Add, search, and update medicine suppliers."
        )
        subtitle.setObjectName("pageSubtitle")

        root_layout.addWidget(title)
        root_layout.addWidget(subtitle)

        content_layout = QHBoxLayout()
        content_layout.setSpacing(20)

        form_card = self.create_form_card()
        list_card = self.create_list_card()

        content_layout.addWidget(form_card, 1)
        content_layout.addWidget(list_card, 2)

        root_layout.addLayout(content_layout, 1)

        self.setStyleSheet(
            """
            QLabel#pageTitle {
                color: #17324D;
                font-size: 26px;
                font-weight: bold;
            }

            QLabel#pageSubtitle {
                color: #64748B;
                font-size: 14px;
            }

            QFrame#card {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }

            QLabel#sectionTitle {
                color: #17324D;
                font-size: 18px;
                font-weight: bold;
            }

            QLineEdit,
            QComboBox,
            QTextEdit {
                min-height: 36px;
                padding-left: 8px;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                background-color: white;
            }

            QLineEdit:focus,
            QComboBox:focus,
            QTextEdit:focus {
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

            QPushButton#secondaryButton {
                min-height: 40px;
                background-color: #D9EEF0;
                color: #17324D;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                font-weight: bold;
            }

            QTableWidget {
                background-color: white;
                border: 1px solid #E2E8F0;
                gridline-color: #EEF3F7;
                alternate-background-color: #F8FAFC;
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

    def create_form_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(18)

        section_title = QLabel("Supplier Details")
        section_title.setObjectName("sectionTitle")

        layout.addWidget(section_title)

        form = QFormLayout()
        form.setVerticalSpacing(13)

        self.code_input = QLineEdit()
        self.code_input.setReadOnly(True)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Supplier company name")

        self.contact_input = QLineEdit()
        self.contact_input.setPlaceholderText("Contact person")

        self.phone_input = QLineEdit()
        self.phone_input.setPlaceholderText("Phone number")

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("Email address")

        self.address_input = QTextEdit()
        self.address_input.setPlaceholderText("Supplier address")
        self.address_input.setFixedHeight(80)

        self.status_combo = QComboBox()
        self.status_combo.addItems(["Active", "Inactive"])

        form.addRow("Supplier Code:", self.code_input)
        form.addRow("Supplier Name:", self.name_input)
        form.addRow("Contact Person:", self.contact_input)
        form.addRow("Phone:", self.phone_input)
        form.addRow("Email:", self.email_input)
        form.addRow("Address:", self.address_input)
        form.addRow("Status:", self.status_combo)

        layout.addLayout(form)

        button_layout = QHBoxLayout()

        save_button = QPushButton("Save Supplier")
        save_button.setObjectName("primaryButton")
        save_button.clicked.connect(self.save_supplier)

        self.update_button = QPushButton("Update Supplier")
        self.update_button.setObjectName("secondaryButton")
        self.update_button.setEnabled(False)
        self.update_button.clicked.connect(
            self.update_selected_supplier
        )

        clear_button = QPushButton("Clear")
        clear_button.setObjectName("secondaryButton")
        clear_button.clicked.connect(self.clear_form)

        button_layout.addWidget(save_button)
        button_layout.addWidget(self.update_button)
        button_layout.addWidget(clear_button)

        layout.addLayout(button_layout)
        layout.addStretch()

        return card

    def create_list_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(15)

        section_title = QLabel("Supplier List")
        section_title.setObjectName("sectionTitle")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by code, supplier, contact, or phone..."
        )
        self.search_input.textChanged.connect(
            self.search_suppliers
        )

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            [
                "Code",
                "Supplier",
                "Contact",
                "Phone",
                "Email",
                "Status",
            ]
        )

        self.table.setAlternatingRowColors(True)

        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )

        self.table.cellClicked.connect(
            self.load_selected_supplier
        )

        header = self.table.horizontalHeader()

        header.setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )

        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch,
        )

        layout.addWidget(section_title)
        layout.addWidget(self.search_input)
        layout.addWidget(self.table, 1)

        return card

    def load_next_supplier_code(self) -> None:
        code = generate_next_supplier_code()
        self.code_input.setText(code)

    def load_suppliers(self, search_text: str = "") -> None:
        suppliers = get_suppliers(search_text)

        # Always display supplier codes in numeric order:
        # SUP001, SUP002, SUP003, SUP004, ...
        # This keeps the UI order correct even if MongoDB returns documents
        # in insertion order or an older record was inserted later.
        def supplier_code_key(supplier: dict) -> tuple[int, str]:
            code = str(supplier.get("supplier_code", "")).strip().upper()
            match = re.search(r"(\d+)$", code)
            return (int(match.group(1)) if match else 10**9, code)

        suppliers.sort(key=supplier_code_key)

        self.table.setRowCount(len(suppliers))

        for row_index, supplier in enumerate(suppliers):
            values = [
                supplier["supplier_code"],
                supplier["supplier_name"],
                supplier["contact_person"] or "",
                supplier["phone"] or "",
                supplier["email"] or "",
                supplier["status"],
            ]

            for column_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))

                if column_index == 0:
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        supplier,
                    )

                self.table.setItem(
                    row_index,
                    column_index,
                    item,
                )

    def search_suppliers(self) -> None:
        search_text = self.search_input.text().strip()
        self.load_suppliers(search_text)

    def save_supplier(self) -> None:
        code = self.code_input.text().strip()
        name = self.name_input.text().strip()
        contact = self.contact_input.text().strip()
        phone = self.phone_input.text().strip()
        email = self.email_input.text().strip()
        address = self.address_input.toPlainText().strip()

        if not code or not name:
            QMessageBox.warning(
                self,
                "Missing Information",
                "Supplier code and supplier name are required.",
            )
            return

        data = {
            "supplier_code": code,
            "supplier_name": name,
            "contact_person": contact,
            "phone": phone,
            "email": email,
            "address": address,
            "status": self.status_combo.currentText(),
        }

        success, message = add_supplier(data)

        if success:
            QMessageBox.information(
                self,
                "Success",
                message,
            )
            self.clear_form()
            self.load_suppliers()
        else:
            QMessageBox.critical(
                self,
                "Save Failed",
                message,
            )

    def load_selected_supplier(
        self,
        row: int,
        _column: int,
    ) -> None:
        first_item = self.table.item(row, 0)

        if first_item is None:
            return

        supplier = first_item.data(
            Qt.ItemDataRole.UserRole
        )

        if not supplier:
            return

        self.selected_supplier_id = supplier["supplier_id"]

        self.code_input.setText(
            supplier["supplier_code"]
        )

        self.name_input.setText(
            supplier["supplier_name"]
        )

        self.contact_input.setText(
            supplier["contact_person"] or ""
        )

        self.phone_input.setText(
            supplier["phone"] or ""
        )

        self.email_input.setText(
            supplier["email"] or ""
        )

        self.address_input.setPlainText(
            supplier["address"] or ""
        )

        self.status_combo.setCurrentText(
            supplier["status"]
        )

        self.update_button.setEnabled(True)

    def update_selected_supplier(self) -> None:
        if self.selected_supplier_id is None:
            QMessageBox.warning(
                self,
                "No Supplier Selected",
                "Please select a supplier from the table.",
            )
            return

        name = self.name_input.text().strip()
        contact = self.contact_input.text().strip()
        phone = self.phone_input.text().strip()
        email = self.email_input.text().strip()
        address = self.address_input.toPlainText().strip()

        if not name:
            QMessageBox.warning(
                self,
                "Missing Information",
                "Supplier name is required.",
            )
            return

        data = {
            "supplier_name": name,
            "contact_person": contact,
            "phone": phone,
            "email": email,
            "address": address,
            "status": self.status_combo.currentText(),
        }

        success, message = update_supplier(
            self.selected_supplier_id,
            data,
        )

        if success:
            QMessageBox.information(
                self,
                "Success",
                message,
            )
            self.clear_form()
            self.load_suppliers()
        else:
            QMessageBox.critical(
                self,
                "Update Failed",
                message,
            )

    def clear_form(self) -> None:
        self.selected_supplier_id = None
        self.update_button.setEnabled(False)

        self.table.clearSelection()

        self.name_input.clear()
        self.contact_input.clear()
        self.phone_input.clear()
        self.email_input.clear()
        self.address_input.clear()

        self.status_combo.setCurrentText("Active")

        self.load_next_supplier_code()
        self.name_input.setFocus()
