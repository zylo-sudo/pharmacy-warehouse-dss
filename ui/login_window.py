from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QTimer,
    Qt,
)
from pathlib import Path

from PyQt6.QtGui import QFont, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from modules.auth import BranchAccessDeniedError, authenticate
from ui.main_window import MainWindow


class RoleComboBox(QComboBox):
    """Role selector with a prompt and a gentle popup reveal."""

    def showPopup(self) -> None:
        super().showPopup()
        popup = self.view()
        popup.setMaximumHeight(16777215)
        target_height = min(
            popup.sizeHintForRow(0) * popup.model().rowCount() + 4,
            180,
        )
        popup.setMaximumHeight(0)
        self.popup_animation = QPropertyAnimation(
            popup,
            b"maximumHeight",
            self,
        )
        self.popup_animation.setDuration(180)
        self.popup_animation.setStartValue(0)
        self.popup_animation.setEndValue(target_height)
        self.popup_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.popup_animation.start()

    def hidePopup(self) -> None:
        if hasattr(self, "popup_animation"):
            self.popup_animation.stop()
        popup = self.view()
        popup.setMaximumHeight(16777215)
        super().hidePopup()


class LoginWindow(QMainWindow):
    """Professional login window for managers and cashiers."""

    def __init__(self) -> None:
        super().__init__()

        self.main_window = None
        self.login_loading = False

        self.setWindowTitle("Pharmacy Decision Support System")
        self.setMinimumSize(1000, 650)
        self.setup_ui()

        # Start maximized while still keeping the normal Windows title bar.
        self.showMaximized()
        QTimer.singleShot(120, self.start_entrance_animation)

    def setup_ui(self) -> None:
        central_widget = QWidget()
        central_widget.setObjectName("page")
        self.setCentralWidget(central_widget)

        page_layout = QHBoxLayout(central_widget)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)

        # ------------------------------------------------------------------
        # Left: system identity and key capabilities
        # ------------------------------------------------------------------
        brand_panel = QFrame()
        brand_panel.setObjectName("brandPanel")
        brand_panel.setMinimumWidth(430)
        brand_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        brand_layout = QVBoxLayout(brand_panel)
        brand_layout.setContentsMargins(72, 58, 72, 52)
        brand_layout.setSpacing(0)

        logo_row = QVBoxLayout()
        logo_row.setSpacing(8)
        logo_row.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        logo_mark = QLabel("Rx")
        logo_mark.setObjectName("logoMark")
        logo_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_mark.setFixedSize(150, 133)
        logo_path = (
            Path(__file__).resolve().parent.parent
            / "assets"
            / "system_photos"
            / "pharmacy dss_logo.png"
        )
        logo_pixmap = QPixmap(str(logo_path))
        if not logo_pixmap.isNull():
            logo_mark.setPixmap(
                logo_pixmap.scaled(
                    logo_mark.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

        logo_text = QVBoxLayout()
        logo_text.setSpacing(1)

        product_name = QLabel("Pharmacy DSS")
        product_name.setObjectName("productName")
        product_name.setAlignment(Qt.AlignmentFlag.AlignCenter)

        product_type = QLabel("MANAGEMENT PLATFORM")
        product_type.setObjectName("productType")
        product_type.setAlignment(Qt.AlignmentFlag.AlignCenter)

        logo_text.addWidget(product_name)
        logo_text.addWidget(product_type)
        logo_row.addWidget(logo_mark, alignment=Qt.AlignmentFlag.AlignHCenter)
        logo_row.addLayout(logo_text)

        brand_layout.addLayout(logo_row)
        brand_layout.addStretch(2)

        eyebrow = QLabel("SMART PHARMACY OPERATIONS")
        eyebrow.setObjectName("eyebrow")

        brand_title = QLabel(
            "One system for every\nbranch, batch and decision."
        )
        brand_title.setObjectName("brandTitle")
        brand_title.setWordWrap(True)

        brand_description = QLabel(
            "Manage warehouse stock, branch inventory, sales and "
            "analytics from one secure workspace."
        )
        brand_description.setObjectName("brandDescription")
        brand_description.setWordWrap(True)
        brand_description.setMaximumWidth(570)

        brand_layout.addWidget(eyebrow)
        brand_layout.addSpacing(16)
        brand_layout.addWidget(brand_title)
        brand_layout.addSpacing(22)
        brand_layout.addWidget(brand_description)
        brand_layout.addSpacing(40)

        capabilities = QFrame()
        capabilities.setObjectName("capabilities")
        capability_layout = QVBoxLayout(capabilities)
        capability_layout.setContentsMargins(22, 18, 22, 18)
        capability_layout.setSpacing(13)

        for number, text in (
            ("01", "Multi-branch inventory control"),
            ("02", "FEFO batch and expiry management"),
            ("03", "Sales analytics and decision support"),
        ):
            item_row = QHBoxLayout()
            item_row.setSpacing(14)

            number_label = QLabel(number)
            number_label.setObjectName("capabilityNumber")
            number_label.setFixedWidth(30)

            text_label = QLabel(text)
            text_label.setObjectName("capabilityText")

            item_row.addWidget(number_label)
            item_row.addWidget(text_label)
            item_row.addStretch()
            capability_layout.addLayout(item_row)

        brand_layout.addWidget(capabilities)
        brand_layout.addStretch(3)

        security_note = QLabel(
            "SECURE ACCESS  •  ROLE-BASED CONTROL  •  LOCAL DATABASE"
        )
        security_note.setObjectName("securityNote")
        security_note.setWordWrap(True)
        brand_layout.addWidget(security_note)

        # ------------------------------------------------------------------
        # Right: sign-in form
        # ------------------------------------------------------------------
        login_panel = QFrame()
        login_panel.setObjectName("loginPanel")
        login_panel.setMinimumWidth(540)
        login_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        login_outer = QHBoxLayout(login_panel)
        login_outer.setContentsMargins(60, 44, 60, 44)

        login_outer.addItem(
            QSpacerItem(
                0,
                0,
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Minimum,
            )
        )

        form_container = QFrame()
        form_container.setObjectName("formContainer")
        form_container.setMinimumWidth(410)
        form_container.setMaximumWidth(500)
        form_container.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )

        form_layout = QVBoxLayout(form_container)
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(0)

        sign_in_label = QLabel("Sign in")
        sign_in_label.setObjectName("signInLabel")

        instruction_label = QLabel(
            "Enter your account details to access the pharmacy system."
        )
        instruction_label.setObjectName("instructionLabel")
        instruction_label.setWordWrap(True)

        username_label = QLabel("Username")
        username_label.setObjectName("fieldLabel")

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Enter your username")
        self.username_input.setClearButtonEnabled(True)

        password_label = QLabel("Password")
        password_label.setObjectName("fieldLabel")

        password_frame = QFrame()
        password_frame.setObjectName("passwordFrame")
        password_row = QHBoxLayout(password_frame)
        password_row.setContentsMargins(0, 0, 0, 0)
        password_row.setSpacing(0)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Enter your password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setObjectName("passwordInput")

        self.password_toggle = QPushButton("SHOW")
        self.password_toggle.setObjectName("passwordToggle")
        self.password_toggle.setFixedWidth(68)
        self.password_toggle.setCheckable(True)
        self.password_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.password_toggle.setToolTip("Show password")
        self.password_toggle.toggled.connect(
            self.toggle_password_visibility
        )

        password_row.addWidget(self.password_input)
        password_row.addWidget(self.password_toggle)

        role_label = QLabel("Access role")
        role_label.setObjectName("fieldLabel")

        self.role_combo = RoleComboBox()
        self.role_combo.setObjectName("roleCombo")
        self.role_combo.addItems(["Manager", "Cashier"])
        self.role_combo.setPlaceholderText("Select user role")
        self.role_combo.setCurrentIndex(-1)
        self.role_combo.currentIndexChanged.connect(
            self.update_role_placeholder_style
        )
        role_palette = self.role_combo.palette()
        role_palette.setColor(
            QPalette.ColorRole.PlaceholderText,
            Qt.GlobalColor.darkGray,
        )
        self.role_combo.setPalette(role_palette)

        self.login_button = QPushButton("Sign in")
        self.login_button.setObjectName("loginButton")
        self.login_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.login_button.clicked.connect(self.handle_login)

        form_layout.addWidget(sign_in_label)
        form_layout.addSpacing(12)
        form_layout.addWidget(instruction_label)
        form_layout.addSpacing(38)
        form_layout.addWidget(username_label)
        form_layout.addSpacing(9)
        form_layout.addWidget(self.username_input)
        form_layout.addSpacing(23)
        form_layout.addWidget(password_label)
        form_layout.addSpacing(9)
        form_layout.addWidget(password_frame)
        form_layout.addSpacing(23)
        form_layout.addWidget(role_label)
        form_layout.addSpacing(9)
        form_layout.addWidget(self.role_combo)
        form_layout.addSpacing(32)
        form_layout.addWidget(self.login_button)
        form_layout.addSpacing(22)

        help_text = QLabel(
            "Account access is managed by your system administrator."
        )
        help_text.setObjectName("helpText")
        help_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        help_text.setWordWrap(True)
        form_layout.addWidget(help_text)

        login_outer.addWidget(form_container)
        login_outer.addItem(
            QSpacerItem(
                0,
                0,
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Minimum,
            )
        )

        page_layout.addWidget(brand_panel, 46)
        page_layout.addWidget(login_panel, 54)

        # Keep references for the subtle opening animation.
        self.brand_panel = brand_panel
        self.login_panel = login_panel
        self.form_container = form_container

        self.brand_opacity = QGraphicsOpacityEffect(self.brand_panel)
        self.brand_panel.setGraphicsEffect(self.brand_opacity)
        self.brand_opacity.setOpacity(0.0)

        self.form_opacity = QGraphicsOpacityEffect(self.form_container)
        self.form_container.setGraphicsEffect(self.form_opacity)
        self.form_opacity.setOpacity(0.0)

        self.username_input.returnPressed.connect(self.handle_login)
        self.password_input.returnPressed.connect(self.handle_login)

        app_font = QFont("Segoe UI")
        app_font.setPointSize(10)
        self.setFont(app_font)

        self.setStyleSheet(
            """
            QWidget#page {
                background-color: #F5F8FB;
            }

            QFrame#brandPanel {
                background-color: #102F49;
                border: none;
            }

            QLabel#logoMark {
                background-color: transparent;
                color: white;
                border-radius: 12px;
                font-size: 22px;
                font-weight: 700;
            }

            QLabel#productName {
                color: #FFFFFF;
                font-size: 20px;
                font-weight: 700;
            }

            QLabel#productType {
                color: #8EB8C6;
                font-size: 10px;
                font-weight: 600;
                letter-spacing: 1px;
            }

            QLabel#eyebrow {
                color: #58D3D0;
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 1px;
            }

            QLabel#brandTitle {
                color: #FFFFFF;
                font-size: 34px;
                font-weight: 700;
            }

            QLabel#brandDescription {
                color: #C5D8E2;
                font-size: 15px;
            }

            QFrame#capabilities {
                background-color: #173E59;
                border: 1px solid #28556F;
                border-radius: 12px;
            }

            QLabel#capabilityNumber {
                color: #58D3D0;
                font-size: 11px;
                font-weight: 700;
            }

            QLabel#capabilityText {
                color: #F3F8FA;
                font-size: 13px;
                font-weight: 500;
            }

            QLabel#securityNote {
                color: #739DAF;
                font-size: 9px;
                font-weight: 600;
                letter-spacing: 1px;
            }

            QFrame#loginPanel {
                background-color: #F5F8FB;
                border: none;
            }

            QFrame#formContainer {
                background-color: transparent;
                border: none;
            }

            QLabel#signInLabel {
                color: #14324A;
                font-size: 32px;
                font-weight: 700;
            }

            QLabel#instructionLabel {
                color: #65778A;
                font-size: 14px;
            }

            QLabel#fieldLabel {
                color: #203B52;
                font-size: 12px;
                font-weight: 600;
            }

            QLineEdit,
            QComboBox {
                min-height: 50px;
                padding-left: 15px;
                padding-right: 12px;
                background-color: #FFFFFF;
                color: #17324D;
                border: 1px solid #C9D5DF;
                border-radius: 8px;
                font-size: 14px;
                selection-background-color: #168C8C;
            }

            QLineEdit:hover,
            QComboBox:hover {
                border-color: #8AA5B6;
            }

            QLineEdit:focus,
            QComboBox:focus {
                border: 2px solid #168C8C;
                padding-left: 14px;
            }

            QFrame#passwordFrame {
                background-color: transparent;
                border: none;
            }

            QLineEdit#passwordInput {
                border-top-right-radius: 0px;
                border-bottom-right-radius: 0px;
            }

            QPushButton#passwordToggle {
                min-height: 52px;
                padding: 0px;
                background-color: #FFFFFF;
                color: #168C8C;
                border: 1px solid #C9D5DF;
                border-left: none;
                border-top-right-radius: 8px;
                border-bottom-right-radius: 8px;
                font-size: 10px;
                font-weight: 700;
            }

            QPushButton#passwordToggle:hover,
            QPushButton#passwordToggle:checked {
                background-color: #E8F6F6;
                color: #107070;
            }

            QComboBox::drop-down {
                border: none;
                width: 34px;
            }

            QComboBox QAbstractItemView {
                background-color: #FFFFFF;
                color: #17324D;
                border: 1px solid #C9D5DF;
                selection-background-color: #DDF2F2;
                selection-color: #14324A;
                padding: 5px;
            }

            QComboBox:!editable {
                color: #17324D;
            }

            QComboBox#roleCombo[hasSelection="false"] {
                color: #7B8B99;
            }

            QComboBox#roleCombo[hasSelection="true"] {
                color: #17324D;
            }

            QComboBox QAbstractItemView::item {
                min-height: 34px;
                padding: 6px 8px;
            }

            QPushButton#loginButton {
                min-height: 52px;
                background-color: #168C8C;
                color: #FFFFFF;
                border: none;
                border-radius: 8px;
                font-size: 14px;
                font-weight: 700;
            }

            QPushButton#loginButton:hover {
                background-color: #FFFFFF;
                color: #168C8C;
                border: 1px solid #168C8C;
            }

            QPushButton#loginButton:pressed {
                background-color: #0C6666;
                color: #FFFFFF;
                border: none;
            }

            QPushButton#loginButton:disabled {
                background-color: #8AA5B6;
                color: #FFFFFF;
                border: none;
            }

            QLabel#helpText {
                color: #7B8B99;
                font-size: 11px;
            }

            QMessageBox {
                background-color: #FFFFFF;
                color: #17324D;
            }

            QMessageBox QLabel {
                color: #17324D;
            }

            QMessageBox QPushButton {
                background-color: #FFFFFF;
                color: #17324D;
                border: 1px solid #C9D5DF;
                border-radius: 6px;
                padding: 7px 16px;
            }

            QMessageBox QPushButton:hover {
                background-color: #E8F6F6;
            }
            """
        )

        self.username_input.setFocus()
        self.update_role_placeholder_style(-1)

    def update_role_placeholder_style(self, index: int) -> None:
        self.role_combo.setProperty("hasSelection", index >= 0)
        self.role_combo.style().unpolish(self.role_combo)
        self.role_combo.style().polish(self.role_combo)

    def start_entrance_animation(self) -> None:
        """Reveal the login screen with restrained professional motion."""
        form_end_position = self.form_container.pos()
        form_start_position = form_end_position + QPoint(42, 0)
        self.form_container.move(form_start_position)

        brand_fade = QPropertyAnimation(
            self.brand_opacity,
            b"opacity",
            self,
        )
        brand_fade.setDuration(520)
        brand_fade.setStartValue(0.0)
        brand_fade.setEndValue(1.0)
        brand_fade.setEasingCurve(QEasingCurve.Type.OutCubic)

        form_fade = QPropertyAnimation(
            self.form_opacity,
            b"opacity",
            self,
        )
        form_fade.setDuration(620)
        form_fade.setStartValue(0.0)
        form_fade.setEndValue(1.0)
        form_fade.setEasingCurve(QEasingCurve.Type.OutCubic)

        form_slide = QPropertyAnimation(
            self.form_container,
            b"pos",
            self,
        )
        form_slide.setDuration(620)
        form_slide.setStartValue(form_start_position)
        form_slide.setEndValue(form_end_position)
        form_slide.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.entrance_animation = QParallelAnimationGroup(self)
        self.entrance_animation.addAnimation(brand_fade)
        self.entrance_animation.addAnimation(form_fade)
        self.entrance_animation.addAnimation(form_slide)
        self.entrance_animation.start()

    def toggle_password_visibility(self, visible: bool) -> None:
        """Show or hide the password without changing its value."""
        self.password_input.setEchoMode(
            QLineEdit.EchoMode.Normal
            if visible
            else QLineEdit.EchoMode.Password
        )
        self.password_toggle.setText("HIDE" if visible else "SHOW")
        self.password_toggle.setToolTip(
            "Hide password" if visible else "Show password"
        )

    def handle_login(self) -> None:
        if self.login_loading:
            return

        username = self.username_input.text().strip()
        password = self.password_input.text()
        role = self.role_combo.currentText()

        if not username or not password:
            QMessageBox.warning(
                self,
                "Missing Information",
                "Please enter your username and password.",
            )
            return

        if not role:
            QMessageBox.warning(
                self,
                "Select User Role",
                "Please select Manager or Cashier to continue.",
            )
            self.role_combo.setFocus()
            return

        self.set_login_loading(True)
        QTimer.singleShot(
            80,
            lambda: self._authenticate_login(username, password, role),
        )

    def set_login_loading(self, loading: bool) -> None:
        self.login_loading = loading
        self.username_input.setEnabled(not loading)
        self.password_input.setEnabled(not loading)
        self.password_toggle.setEnabled(not loading)
        self.role_combo.setEnabled(not loading)
        self.login_button.setEnabled(not loading)

        if loading:
            self.login_button.setText("Signing in...")
            self.login_button.setCursor(Qt.CursorShape.WaitCursor)
        else:
            self.login_button.setText("Sign in")
            self.login_button.setCursor(Qt.CursorShape.PointingHandCursor)

    def _authenticate_login(
        self,
        username: str,
        password: str,
        role: str,
    ) -> None:
        if not self.login_loading:
            return

        try:
            user = authenticate(username, password, role)
        except BranchAccessDeniedError as error:
            self.set_login_loading(False)
            QMessageBox.warning(
                self,
                "Branch Inactive",
                str(error),
            )
            return
        except Exception as error:
            self.set_login_loading(False)
            QMessageBox.critical(
                self,
                "Sign In Error",
                str(error),
            )
            return

        if user is not None:
            self.open_main_window(
                username=user["username"],
                role=user["role"],
                branch_id=user["branch_id"],
            )
        else:
            self.set_login_loading(False)
            QMessageBox.critical(
                self,
                "Login Failed",
                "The username, password, or role is incorrect.",
            )

    def open_main_window(
        self,
        username: str,
        role: str,
        branch_id: int | None,
    ) -> None:
        self.main_window = MainWindow(
            username=username,
            role=role,
            branch_id=branch_id,
        )

        self.raise_()
        self.start_exit_transition()

    def start_exit_transition(self) -> None:
        """Split the sign-in screen before revealing the main workspace."""
        self.login_button.setEnabled(False)
        self.login_panel.setEnabled(False)

        brand_start = self.brand_panel.geometry()
        login_start = self.login_panel.geometry()

        brand_end = brand_start.translated(-brand_start.width(), 0)
        login_end = login_start.translated(login_start.width(), 0)

        brand_slide = QPropertyAnimation(
            self.brand_panel,
            b"geometry",
            self,
        )
        brand_slide.setDuration(560)
        brand_slide.setStartValue(brand_start)
        brand_slide.setEndValue(brand_end)
        brand_slide.setEasingCurve(QEasingCurve.Type.InOutCubic)

        login_slide = QPropertyAnimation(
            self.login_panel,
            b"geometry",
            self,
        )
        login_slide.setDuration(560)
        login_slide.setStartValue(login_start)
        login_slide.setEndValue(login_end)
        login_slide.setEasingCurve(QEasingCurve.Type.InOutCubic)

        self.exit_animation = QParallelAnimationGroup(self)
        self.exit_animation.addAnimation(brand_slide)
        self.exit_animation.addAnimation(login_slide)
        self.exit_animation.finished.connect(self.finish_exit_transition)
        self.exit_animation.start()

    def finish_exit_transition(self) -> None:
        """Reveal the prepared workspace only after the split is complete."""
        if self.main_window is not None:
            self.main_window.showMaximized()
            self.main_window.raise_()
        self.close()
