from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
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

from modules.branch_service import (
    add_branch,
    change_branch_status,
    generate_branch_code,
    get_all_branches,
    update_branch,
)


PAGE_STYLE = """
QWidget#branchPage {
    background-color: #F4F7FA;
}
QLabel#pageTitle {
    color: #17324D;
    font-size: 27px;
    font-weight: 700;
}
QLabel#pageSubtitle {
    color: #64748B;
    font-size: 13px;
}
QFrame#summaryCard, QFrame#listCard {
    background-color: #ffffff;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}
QLabel#summaryLabel {
    color: #64748B;
    font-size: 12px;
    font-weight: 600;
}
QLabel#summaryValue {
    color: #17324D;
    font-size: 25px;
    font-weight: 700;
}
QLabel#sectionTitle {
    color: #17324D;
    font-size: 18px;
    font-weight: 700;
}
QLineEdit {
    min-height: 39px;
    padding: 0 12px;
    color: #17324D;
    background-color: #ffffff;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
}
QLineEdit:focus {
    border: 2px solid #168C8C;
}
QPushButton#primaryButton {
    min-height: 40px;
    padding: 0 18px;
    color: #ffffff;
    background-color: #16324F;
    border: none;
    border-radius: 7px;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: #107070;
}
QPushButton#secondaryButton {
    min-height: 38px;
    padding: 0 16px;
    color: #475569;
    background-color: #EEF3F7;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    font-weight: 600;
}
QPushButton#secondaryButton:hover {
    background-color: #D9EEF0;
}
QPushButton:disabled {
    color: #94A3B8;
    background-color: #EEF3F7;
}
QTableWidget {
    color: #17324D;
    background-color: #ffffff;
    alternate-background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 7px;
    gridline-color: #D9EEF0;
    selection-background-color: #D9EEF0;
    selection-color: #17324D;
}
QTableWidget::item {
    padding: 8px;
}
QHeaderView::section {
    color: #ffffff;
    background-color: #16324F;
    padding: 10px 8px;
    border: none;
    border-right: 1px solid #1F6F8B;
    font-weight: 700;
}
"""


DIALOG_STYLE = """
QDialog {
    background-color: #F4F7FA;
}
QLabel#dialogTitle {
    color: #17324D;
    font-size: 22px;
    font-weight: 700;
}
QLabel#dialogSubtitle {
    color: #64748B;
    font-size: 12px;
}
QLabel {
    color: #475569;
}
QLineEdit, QComboBox, QTextEdit {
    min-height: 38px;
    padding: 0 10px;
    color: #17324D;
    background-color: #ffffff;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
}
QTextEdit {
    padding: 8px 10px;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 2px solid #168C8C;
}
QLineEdit:read-only {
    color: #64748B;
    background-color: #EEF3F7;
}
QPushButton#primaryButton {
    min-height: 40px;
    padding: 0 20px;
    color: white;
    background-color: #16324F;
    border: none;
    border-radius: 7px;
    font-weight: 700;
}
QPushButton#secondaryButton {
    min-height: 40px;
    padding: 0 20px;
    color: #475569;
    background-color: #D9EEF0;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    font-weight: 600;
}
"""


class BranchDialog(QDialog):
    """Modal form used for both creating and editing a branch."""

    def __init__(
        self,
        parent: QWidget | None = None,
        branch: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.branch = branch
        self.setModal(True)
        self.setMinimumWidth(530)
        self.setWindowTitle("Edit Branch" if branch else "Add Branch")
        self.setStyleSheet(DIALOG_STYLE)
        self._setup_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 24)
        root.setSpacing(18)

        title = QLabel("Edit Branch" if self.branch else "Add New Branch")
        title.setObjectName("dialogTitle")
        subtitle = QLabel(
            "Update the selected branch information."
            if self.branch
            else "Enter the information for the new pharmacy branch."
        )
        subtitle.setObjectName("dialogSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(13)

        self.code_input = QLineEdit()
        self.code_input.setReadOnly(True)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Enter branch name")
        self.phone_input = QLineEdit()
        self.phone_input.setPlaceholderText("Enter phone number")
        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("Enter email address")
        self.address_input = QTextEdit()
        self.address_input.setPlaceholderText("Enter full branch address")
        self.address_input.setFixedHeight(90)
        self.status_combo = QComboBox()
        self.status_combo.addItems(["Active", "Inactive"])

        form.addRow("Branch Code *", self.code_input)
        form.addRow("Branch Name *", self.name_input)
        form.addRow("Phone", self.phone_input)
        form.addRow("Email", self.email_input)
        form.addRow("Address", self.address_input)
        form.addRow("Status", self.status_combo)
        root.addLayout(form)

        if self.branch:
            self.code_input.setText(str(self.branch.get("branch_code", "")))
            self.name_input.setText(str(self.branch.get("branch_name", "")))
            self.phone_input.setText(str(self.branch.get("phone") or ""))
            self.email_input.setText(str(self.branch.get("email") or ""))
            self.address_input.setPlainText(str(self.branch.get("address") or ""))
            self.status_combo.setCurrentText(
                str(self.branch.get("status") or "Active")
            )
        else:
            self.code_input.setText(generate_branch_code())
            self.status_combo.setCurrentText("Active")
            self.status_combo.setEnabled(False)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_button = QPushButton("Cancel")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(self.reject)
        save_button = QPushButton(
            "Update Branch" if self.branch else "Save Branch"
        )
        save_button.setObjectName("primaryButton")
        save_button.clicked.connect(self._validate_and_accept)
        buttons.addWidget(cancel_button)
        buttons.addWidget(save_button)
        root.addLayout(buttons)

    def _validate_and_accept(self) -> None:
        if not self.name_input.text().strip():
            QMessageBox.warning(
                self,
                "Missing Information",
                "Branch name is required.",
            )
            self.name_input.setFocus()
            return

        email = self.email_input.text().strip()
        if email and ("@" not in email or "." not in email.split("@")[-1]):
            QMessageBox.warning(
                self,
                "Invalid Email",
                "Please enter a valid email address.",
            )
            self.email_input.setFocus()
            return

        self.accept()

    def values(self) -> dict:
        return {
            "branch_name": self.name_input.text().strip(),
            "phone": self.phone_input.text().strip(),
            "email": self.email_input.text().strip(),
            "address": self.address_input.toPlainText().strip(),
            "status": self.status_combo.currentText(),
        }


class BranchWindow(QWidget):
    """Clean, full-width branch management page."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("branchPage")
        self._branches: list[dict] = []
        self._setup_ui()
        self.load_branches()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 25, 30, 25)
        root.setSpacing(18)

        heading_row = QHBoxLayout()
        heading_text = QVBoxLayout()
        heading_text.setSpacing(3)
        title = QLabel("Branch Management")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Manage pharmacy locations and keep branch information up to date."
        )
        subtitle.setObjectName("pageSubtitle")
        heading_text.addWidget(title)
        heading_text.addWidget(subtitle)
        heading_row.addLayout(heading_text)
        heading_row.addStretch()

        add_button = QPushButton("+  Add Branch")
        add_button.setObjectName("primaryButton")
        add_button.clicked.connect(self.open_add_dialog)
        heading_row.addWidget(add_button, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(heading_row)

        summary_row = QHBoxLayout()
        summary_row.setSpacing(14)
        self.total_value = self._add_summary_card(
            summary_row, "TOTAL BRANCHES", "0"
        )
        self.active_value = self._add_summary_card(
            summary_row, "ACTIVE BRANCHES", "0", "#2f855a"
        )
        self.inactive_value = self._add_summary_card(
            summary_row, "INACTIVE BRANCHES", "0", "#b05b4b"
        )
        root.addLayout(summary_row)

        list_card = QFrame()
        list_card.setObjectName("listCard")
        card_layout = QVBoxLayout(list_card)
        card_layout.setContentsMargins(20, 18, 20, 20)
        card_layout.setSpacing(13)

        list_header = QHBoxLayout()
        section_title = QLabel("Branch List")
        section_title.setObjectName("sectionTitle")
        list_header.addWidget(section_title)
        list_header.addStretch()

        self.edit_button = QPushButton("Edit Selected")
        self.edit_button.setObjectName("secondaryButton")
        self.edit_button.setEnabled(False)
        self.edit_button.clicked.connect(self.open_selected_branch)
        list_header.addWidget(self.edit_button)
        card_layout.addLayout(list_header)

        self.search_input = QLineEdit()
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setPlaceholderText(
            "Search by code, branch name, phone, email, or address..."
        )
        self.search_input.textChanged.connect(self.search_branches)
        card_layout.addWidget(self.search_input)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ["Code", "Branch Name", "Phone", "Email", "Address", "Status"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(self._double_click_edit)

        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        card_layout.addWidget(self.table, 1)

        self.empty_label = QLabel("No branches found.")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            "color: #64748B; font-size: 14px; padding: 12px;"
        )
        self.empty_label.hide()
        card_layout.addWidget(self.empty_label)

        root.addWidget(list_card, 1)
        self.setStyleSheet(PAGE_STYLE)

    @staticmethod
    def _add_summary_card(
        layout: QHBoxLayout,
        label_text: str,
        value_text: str,
        color: str = "#17324D",
    ) -> QLabel:
        card = QFrame()
        card.setObjectName("summaryCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 13, 18, 13)
        card_layout.setSpacing(2)

        label = QLabel(label_text)
        label.setObjectName("summaryLabel")
        value = QLabel(value_text)
        value.setObjectName("summaryValue")
        value.setStyleSheet(f"color: {color};")
        card_layout.addWidget(label)
        card_layout.addWidget(value)
        layout.addWidget(card, 1)
        return value

    def load_branches(self, search_text: str = "") -> None:
        try:
            all_branches = get_all_branches("")
            self._update_summary(all_branches)
            term = search_text.strip().casefold()
            if term:
                searchable_fields = (
                    "branch_code",
                    "branch_name",
                    "phone",
                    "email",
                    "address",
                    "status",
                )
                branches = [
                    branch
                    for branch in all_branches
                    if any(
                        term in str(branch.get(field) or "").casefold()
                        for field in searchable_fields
                    )
                ]
            else:
                branches = all_branches
        except Exception as error:
            QMessageBox.critical(
                self,
                "Load Failed",
                f"Unable to load branches.\n\n{error}",
            )
            return

        self._branches = branches
        self.table.setRowCount(len(branches))
        self.table.setVisible(bool(branches))
        self.empty_label.setVisible(not branches)

        for row, branch in enumerate(branches):
            values = [
                branch.get("branch_code", ""),
                branch.get("branch_name", ""),
                branch.get("phone") or "—",
                branch.get("email") or "—",
                branch.get("address") or "—",
                branch.get("status", "Inactive"),
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, branch)
                if column == 5:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if str(value).lower() == "active":
                        item.setForeground(QColor("#237a4b"))
                        item.setBackground(QColor("#e6f4ec"))
                    else:
                        item.setForeground(QColor("#a2453c"))
                        item.setBackground(QColor("#f8e9e7"))
                self.table.setItem(row, column, item)

        self.table.clearSelection()
        self.edit_button.setEnabled(False)

    def _update_summary(self, branches: list[dict]) -> None:
        active = sum(
            1 for branch in branches
            if str(branch.get("status", "")).lower() == "active"
        )
        self.total_value.setText(str(len(branches)))
        self.active_value.setText(str(active))
        self.inactive_value.setText(str(len(branches) - active))

    def search_branches(self, text: str = "") -> None:
        self.load_branches(text)

    def _selection_changed(self) -> None:
        self.edit_button.setEnabled(self.table.currentRow() >= 0)

    def _selected_branch(self) -> dict | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def open_add_dialog(self) -> None:
        dialog = BranchDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        data = dialog.values()
        try:
            success, message = add_branch(
                data["branch_name"],
                data["address"],
                data["phone"],
                data["email"],
            )
        except Exception as error:
            success, message = False, str(error)

        if not success:
            QMessageBox.critical(self, "Save Failed", message)
            return

        QMessageBox.information(self, "Success", message)
        self.search_input.clear()
        self.load_branches()

    def open_selected_branch(self) -> None:
        branch = self._selected_branch()
        if not branch:
            QMessageBox.warning(
                self,
                "No Branch Selected",
                "Please select a branch to edit.",
            )
            return
        self._open_edit_dialog(branch)

    def _double_click_edit(self, row: int, _column: int) -> None:
        item = self.table.item(row, 0)
        if item is not None:
            branch = item.data(Qt.ItemDataRole.UserRole)
            if branch:
                self._open_edit_dialog(branch)

    def _open_edit_dialog(self, branch: dict) -> None:
        dialog = BranchDialog(self, branch)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        data = dialog.values()
        branch_id = branch.get("branch_id")
        try:
            success, message = update_branch(
                branch_id,
                data["branch_name"],
                data["address"],
                data["phone"],
                data["email"],
            )
        except Exception as error:
            success, message = False, str(error)

        if not success:
            QMessageBox.critical(self, "Update Failed", message)
            return

        old_status = str(branch.get("status") or "Active")
        if data["status"] != old_status:
            try:
                status_success, status_message = change_branch_status(
                    branch_id, data["status"]
                )
            except Exception as error:
                status_success, status_message = False, str(error)

            if not status_success:
                QMessageBox.warning(
                    self,
                    "Status Update Failed",
                    status_message,
                )
                self.load_branches(self.search_input.text())
                return

        QMessageBox.information(
            self,
            "Success",
            "Branch updated successfully.",
        )
        self.load_branches(self.search_input.text())


if __name__ == "__main__":
    import sys

    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    window = BranchWindow()
    window.resize(1250, 760)
    window.show()
    sys.exit(app.exec())
