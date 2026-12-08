from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from modules.user_service import (
    add_user,
    change_user_status,
    get_active_branches,
    get_users,
    update_user,
)


PAGE_STYLE = """
QWidget#userManagementPage { background: #F4F7FA; color: #17324D; }
QLabel#pageTitle { color: #17324D; font-size: 26px; font-weight: 700; }
QLabel#pageSubtitle { color: #64748B; font-size: 14px; }
QLineEdit#searchInput {
    min-height: 40px; padding: 0 13px; background: white;
    border: 1px solid #CBD5E1; border-radius: 8px;
}
QLineEdit#searchInput:focus { border: 2px solid #168C8C; }
QPushButton#addButton {
    min-height: 40px; padding: 0 20px; color: white;
    background: #16324F; border: none; border-radius: 8px; font-weight: 700;
}
QPushButton#addButton:hover { background: #168C8C; }
QFrame#profileCard {
    background: white; border: 1px solid #E2E8F0; border-radius: 13px;
}
QFrame#profileCard QLabel { border: none; }
QFrame#profileCard QLabel#avatar {
    min-width: 72px; max-width: 72px; min-height: 72px; max-height: 72px;
    color: white; background: #168C8C; border-radius: 36px;
    font-size: 21px; font-weight: 700;
}
QLabel#initialsPreview {
    min-width: 84px; max-width: 84px; min-height: 84px; max-height: 84px;
    color: white; background: #168C8C; border-radius: 42px;
    font-size: 22px; font-weight: 700;
}
QLabel#profileName { color: #17324D; font-size: 17px; font-weight: 700; }
QLabel#username { color: #64748B; font-size: 12px; }
QLabel#fieldName { color: #64748B; font-size: 12px; }
QLabel#fieldValue { color: #17324D; font-size: 13px; font-weight: 600; }
QLabel#activeBadge {
    color: #246b45; background: #e5f4eb; border-radius: 9px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}
QLabel#inactiveBadge {
    color: #9a403d; background: #f8e7e5; border-radius: 9px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}
QPushButton#editButton {
    min-height: 34px; color: #17324D; background: #D9EEF0;
    border: 1px solid #CBD5E1; border-radius: 7px; font-weight: 700;
}
QPushButton#editButton:hover { background: #CBE6EA; }
QPushButton#deactivateButton {
    min-height: 34px; color: #a34541; background: #fff;
    border: 1px solid #d9aaa7; border-radius: 7px; font-weight: 700;
}
QPushButton#deactivateButton:hover { background: #faeceb; }
QPushButton#activateButton {
    min-height: 34px; color: #246b45; background: #f5fcf7;
    border: 1px solid #98c8aa; border-radius: 7px; font-weight: 700;
}
QPushButton#activateButton:hover { background: #e5f4eb; }
QLabel#emptyTitle { color: #475569; font-size: 18px; font-weight: 700; }
QLabel#emptyText { color: #64748B; font-size: 13px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical {
    width: 10px; margin: 2px 0; background: transparent;
}
QScrollBar::handle:vertical {
    min-height: 34px; background: #CBD5E1; border-radius: 5px;
}
QScrollBar::handle:vertical:hover { background: #94A3B8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""


DIALOG_STYLE = """
QDialog { background: #F4F7FA; }
QLabel#dialogTitle { color: #17324D; font-size: 22px; font-weight: 700; }
QLabel#dialogSubtitle { color: #64748B; font-size: 13px; }
QLabel#hint { color: #64748B; font-size: 11px; }
QLineEdit, QComboBox {
    min-height: 38px; padding-left: 10px; background: white;
    border: 1px solid #CBD5E1; border-radius: 7px;
}
QLineEdit:focus, QComboBox:focus { border: 2px solid #168C8C; }
QComboBox:disabled { background: #EEF3F7; color: #94A3B8; }
QPushButton#saveButton {
    min-height: 40px; padding: 0 22px; color: white; background: #16324F;
    border: none; border-radius: 8px; font-weight: 700;
}
QPushButton#saveButton:hover { background: #168C8C; }
QPushButton#cancelButton {
    min-height: 40px; padding: 0 22px; color: #17324D; background: #D9EEF0;
    border: 1px solid #CBD5E1; border-radius: 8px; font-weight: 700;
}
QPushButton#cancelButton:hover { background: #CBE6EA; }
"""


def avatar_initials(full_name: str) -> str:
    parts = [part for part in str(full_name).split() if part]
    if not parts:
        return "U"
    return "".join(part[0].upper() for part in parts[:2])


def initials_avatar(full_name: str, size: int) -> QPixmap:
    """Draw a complete fallback avatar without relying on stylesheet priority."""
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)

    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#168C8C"))
    painter.drawEllipse(0, 0, size, size)

    font = QFont()
    font.setBold(True)
    font.setPixelSize(max(16, int(size * 0.29)))
    painter.setFont(font)
    painter.setPen(QColor("#ffffff"))
    painter.drawText(
        0, 0, size, size,
        Qt.AlignmentFlag.AlignCenter,
        avatar_initials(full_name),
    )
    painter.end()
    return result


class UserDetailsDialog(QDialog):
    """Modal form used for both creating and editing an account."""

    def __init__(
        self,
        branches: list[dict],
        user: dict | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.user = user
        self.branches = branches
        self.saved = False

        self.setWindowTitle("Edit User" if user else "Add User")
        self.setModal(True)
        self.setMinimumWidth(540)
        self.setup_ui()
        self.load_branches()
        if user:
            self.fill_form(user)
        self.handle_role_change()

    def setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 25, 28, 25)
        root.setSpacing(14)

        title = QLabel("Edit User Profile" if self.user else "Add New User")
        title.setObjectName("dialogTitle")
        subtitle = QLabel(
            "Update the selected account information."
            if self.user
            else "Create a manager or cashier account."
        )
        subtitle.setObjectName("dialogSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        avatar_row = QHBoxLayout()
        self.initials_preview = QLabel()
        self.initials_preview.setObjectName("initialsPreview")
        self.initials_preview.setFixedSize(84, 84)
        self.initials_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar_row.addWidget(self.initials_preview)
        avatar_row.addStretch()
        root.addLayout(avatar_row)

        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(13)

        self.full_name_input = QLineEdit()
        self.full_name_input.setPlaceholderText("Enter full name")
        self.full_name_input.textChanged.connect(self.update_initials_preview)
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Enter a unique username")
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText(
            "Leave empty to keep current password" if self.user else "At least 6 characters"
        )
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_password_input = QLineEdit()
        self.confirm_password_input.setPlaceholderText("Enter password again")
        self.confirm_password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.role_combo = QComboBox()
        self.role_combo.addItems(["Manager", "Cashier"])
        self.role_combo.currentTextChanged.connect(self.handle_role_change)
        self.branch_combo = QComboBox()
        self.status_combo = QComboBox()
        self.status_combo.addItems(["Active", "Inactive"])

        form.addRow("Full Name:", self.full_name_input)
        form.addRow("Username:", self.username_input)
        form.addRow("Password:", self.password_input)
        form.addRow("Confirm Password:", self.confirm_password_input)
        form.addRow("Role:", self.role_combo)
        form.addRow("Branch:", self.branch_combo)
        form.addRow("Status:", self.status_combo)
        root.addLayout(form)

        self.branch_hint = QLabel("Branch is required only for Cashier accounts.")
        self.branch_hint.setObjectName("hint")
        root.addWidget(self.branch_hint)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_button = QPushButton("Cancel")
        cancel_button.setObjectName("cancelButton")
        cancel_button.clicked.connect(self.reject)
        save_button = QPushButton("Update User" if self.user else "Save User")
        save_button.setObjectName("saveButton")
        save_button.clicked.connect(self.save)
        buttons.addWidget(cancel_button)
        buttons.addWidget(save_button)
        root.addLayout(buttons)
        self.setStyleSheet(DIALOG_STYLE)
        self.update_initials_preview()

    def load_branches(self) -> None:
        self.branch_combo.clear()
        self.branch_combo.addItem("Select Branch", None)
        for branch in self.branches:
            branch_id = branch.get("branch_id")
            branch_name = branch.get("branch_name") or branch.get("name") or "Unnamed Branch"
            branch_code = branch.get("branch_code")
            text = f"{branch_code} - {branch_name}" if branch_code else branch_name
            self.branch_combo.addItem(text, branch_id)

    def fill_form(self, user: dict) -> None:
        self.full_name_input.setText(str(user.get("full_name") or ""))
        self.username_input.setText(str(user.get("username") or ""))
        self.role_combo.setCurrentText(str(user.get("role") or "Manager"))
        self.status_combo.setCurrentText(str(user.get("status") or "Active"))
        branch_id = user.get("branch_id")
        for index in range(self.branch_combo.count()):
            if self.branch_combo.itemData(index) == branch_id:
                self.branch_combo.setCurrentIndex(index)
                break

    def update_initials_preview(self) -> None:
        name = self.full_name_input.text() if hasattr(self, "full_name_input") else ""
        self.initials_preview.setPixmap(initials_avatar(name, 84))
        self.initials_preview.setText("")

    def handle_role_change(self) -> None:
        cashier = self.role_combo.currentText() == "Cashier"
        self.branch_combo.setEnabled(cashier)
        self.branch_hint.setEnabled(cashier)
        if not cashier:
            self.branch_combo.setCurrentIndex(0)

    def validate(self) -> tuple[bool, str]:
        full_name = self.full_name_input.text().strip()
        username = self.username_input.text().strip()
        password = self.password_input.text()
        confirmation = self.confirm_password_input.text()

        if not full_name:
            return False, "Full name is required."
        if not username:
            return False, "Username is required."
        if not self.user and not password:
            return False, "Password is required."
        if password or confirmation:
            if password != confirmation:
                return False, "Password and confirm password do not match."
            if len(password) < 6:
                return False, "Password must contain at least 6 characters."
        if self.role_combo.currentText() == "Cashier" and self.branch_combo.currentData() is None:
            return False, "Please select a branch for the cashier."
        return True, ""

    def form_data(self) -> dict:
        role = self.role_combo.currentText()
        return {
            "full_name": self.full_name_input.text().strip(),
            "username": self.username_input.text().strip(),
            "password": self.password_input.text(),
            "role": role,
            "branch_id": self.branch_combo.currentData() if role == "Cashier" else None,
            "status": self.status_combo.currentText(),
        }

    def save(self) -> None:
        valid, message = self.validate()
        if not valid:
            QMessageBox.warning(self, "Missing or Invalid Information", message)
            return

        if self.user:
            success, message = update_user(int(self.user["user_id"]), self.form_data())
        else:
            success, message = add_user(self.form_data())

        if not success:
            QMessageBox.critical(self, "Save Failed", message)
            return

        self.saved = True
        QMessageBox.information(self, "Success", message)
        self.accept()


class UserProfileCard(QFrame):
    """Visual profile card used instead of a table row."""

    def __init__(self, user: dict, edit_callback, status_callback) -> None:
        super().__init__()
        self.setObjectName("profileCard")
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 16)
        root.setSpacing(12)

        top = QHBoxLayout()
        full_name = str(user.get("full_name") or "")
        avatar = QLabel()
        avatar.setObjectName("avatar")
        avatar.setFixedSize(72, 72)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setPixmap(initials_avatar(full_name, 72))

        identity = QVBoxLayout()
        identity.setSpacing(2)
        name = QLabel(str(user.get("full_name") or "Unnamed User"))
        name.setObjectName("profileName")
        username = QLabel(f"@{user.get('username') or '-'}")
        username.setObjectName("username")
        identity.addWidget(name)
        identity.addWidget(username)
        identity.addStretch()

        status = str(user.get("status") or "Inactive")
        badge = QLabel(status)
        badge.setObjectName("activeBadge" if status == "Active" else "inactiveBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(avatar)
        top.addLayout(identity, 1)
        top.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setStyleSheet("color: #D9EEF0;")
        root.addWidget(separator)

        branch = user.get("branch_name") or "Head Office"
        self.add_detail(root, "ROLE", str(user.get("role") or "-"))
        self.add_detail(root, "ASSIGNED BRANCH", str(branch))

        buttons = QHBoxLayout()
        edit_button = QPushButton("✎  Edit")
        edit_button.setObjectName("editButton")
        edit_button.clicked.connect(lambda: edit_callback(user))
        status_button = QPushButton(
            "Deactivate" if status == "Active" else "Activate"
        )
        status_button.setObjectName(
            "deactivateButton" if status == "Active" else "activateButton"
        )
        status_button.clicked.connect(lambda: status_callback(user))
        buttons.addWidget(edit_button, 1)
        buttons.addWidget(status_button, 1)
        root.addLayout(buttons)

    @staticmethod
    def initials(full_name: str) -> str:
        return avatar_initials(full_name)

    @staticmethod
    def add_detail(layout: QVBoxLayout, label: str, value: str) -> None:
        caption = QLabel(label)
        caption.setObjectName("fieldName")
        text = QLabel(value)
        text.setObjectName("fieldValue")
        text.setWordWrap(True)
        layout.addWidget(caption)
        layout.addWidget(text)


class UserManagementWindow(QWidget):
    """Card-based manager page for user accounts."""

    def __init__(self, current_user_id: int | None = None) -> None:
        super().__init__()
        self.current_user_id = current_user_id
        self.branches: list[dict] = []
        self.users: list[dict] = []
        self.setup_ui()
        self.load_data()

    def setup_ui(self) -> None:
        self.setObjectName("userManagementPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 25, 30, 25)
        root.setSpacing(18)

        title = QLabel("User Management")
        title.setObjectName("pageTitle")
        subtitle = QLabel("View and manage manager and cashier profiles.")
        subtitle.setObjectName("pageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        actions = QHBoxLayout()
        actions.setSpacing(12)
        self.search_input = QLineEdit()
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText("Search name, username, role, branch, or status...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.render_profiles)
        add_button = QPushButton("+  Add User")
        add_button.setObjectName("addButton")
        add_button.clicked.connect(self.open_add_dialog)
        actions.addWidget(self.search_input, 1)
        actions.addWidget(add_button)
        root.addLayout(actions)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.profile_container = QWidget()
        self.profile_grid = QGridLayout(self.profile_container)
        self.profile_grid.setContentsMargins(0, 4, 4, 8)
        self.profile_grid.setHorizontalSpacing(18)
        self.profile_grid.setVerticalSpacing(18)
        self.profile_grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.profile_container)
        root.addWidget(self.scroll, 1)
        self.setStyleSheet(PAGE_STYLE)

    def load_data(self) -> None:
        self.branches = get_active_branches()
        self.users = get_users("")
        self.render_profiles()

    def render_profiles(self) -> None:
        while self.profile_grid.count():
            item = self.profile_grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        query = self.search_input.text().strip().lower()
        users = [
            user for user in self.users
            if not query or query in " ".join(
                str(user.get(key) or "")
                for key in ("full_name", "username", "role", "branch_name", "branch_code", "status")
            ).lower()
        ]

        if not users:
            empty = QWidget()
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(20, 80, 20, 20)
            icon = QLabel("👤")
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon.setStyleSheet("font-size: 40px;")
            title = QLabel("No user profiles found")
            title.setObjectName("emptyTitle")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text = QLabel("Try another search or add a new user account.")
            text.setObjectName("emptyText")
            text.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_layout.addWidget(icon)
            empty_layout.addWidget(title)
            empty_layout.addWidget(text)
            self.profile_grid.addWidget(empty, 0, 0, 1, 3)
            return

        # Use the full page width.  self.width() is more reliable than the
        # viewport width while the page is being inserted into QStackedWidget.
        available_width = max(self.scroll.viewport().width(), self.width() - 60)
        columns = 3 if available_width >= 1080 else 2 if available_width >= 700 else 1

        # Reset stretches left by a previous window size before rebuilding.
        for column in range(3):
            self.profile_grid.setColumnStretch(column, 0)
        for index, user in enumerate(users):
            card = UserProfileCard(
                user,
                self.open_edit_dialog,
                self.change_profile_status,
            )
            self.profile_grid.addWidget(card, index // columns, index % columns)
        for column in range(columns):
            self.profile_grid.setColumnStretch(column, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "users") and hasattr(self, "profile_grid"):
            self.render_profiles()

    def open_add_dialog(self) -> None:
        dialog = UserDetailsDialog(self.branches, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.saved:
            self.load_data()

    def open_edit_dialog(self, user: dict) -> None:
        dialog = UserDetailsDialog(self.branches, user=user, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.saved:
            self.load_data()

    def change_profile_status(self, user: dict) -> None:
        name = str(user.get("full_name") or user.get("username") or "this user")
        current_status = str(user.get("status") or "Inactive")
        new_status = "Inactive" if current_status == "Active" else "Active"
        action = "deactivate" if new_status == "Inactive" else "activate"
        answer = QMessageBox.question(
            self,
            f"Confirm {action.title()}",
            (
                f"Are you sure you want to {action} '{name}'?\n\n"
                + (
                    "The account will no longer be able to log in, but its "
                    "information and transaction history will be preserved."
                    if new_status == "Inactive"
                    else "The account will be allowed to log in again."
                )
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        success, message = change_user_status(
            int(user["user_id"]),
            new_status,
            self.current_user_id,
        )
        if not success:
            QMessageBox.critical(self, "Status Change Failed", message)
            return

        QMessageBox.information(self, "Success", message)
        self.load_data()

    def refresh_data(self) -> None:
        self.load_data()
