import base64
import shutil
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from modules.medicine_service import (
    add_medicine,
    generate_next_medicine_code,
    get_categories,
    get_medicines,
    get_top_selling_medicines,
    update_medicine,
)


FORM_STYLE = """
    QDialog {
        background-color: white;
    }

    QDialog QLabel {
        color: #17324D;
    }

    QLabel#dialogTitle {
        color: #17324D;
        font-size: 22px;
        font-weight: bold;
    }

    QLabel#dialogSubtitle {
        color: #64748B;
        font-size: 13px;
    }

    QLabel#cardSubtitle {
        color: #64748B;
        font-size: 12px;
    }

    QLineEdit,
    QComboBox,
    QSpinBox {
        min-height: 36px;
        padding: 0 10px;
        border: 1px solid #C9D5DF;
        border-radius: 6px;
        background-color: #FFFFFF;
        color: #17324D;
    }

    QLineEdit:focus,
    QComboBox:focus,
    QSpinBox:focus {
        border: 2px solid #168C8C;
        background-color: #FFFFFF;
    }

    QComboBox::drop-down {
        width: 30px;
        border: none;
        border-left: 1px solid #D6E7E4;
    }

    QComboBox QAbstractItemView {
        background-color: #FFFFFF;
        color: #17324D;
        selection-background-color: #DDF2F2;
        selection-color: #14324A;
    }

    QScrollArea {
        border: none;
        background: transparent;
    }

    QPushButton#primaryButton {
        min-height: 40px;
        padding: 0 18px;
        background-color: #16324F;
        color: white;
        border: none;
        border-radius: 7px;
        font-weight: bold;
    }

    QPushButton#primaryButton:hover {
        background-color: #1F6F8B;
    }

    QPushButton#secondaryButton {
        min-height: 40px;
        padding: 0 18px;
        background-color: #D9EEF0;
        color: #17324D;
        border: 1px solid #CBD5E1;
        border-radius: 7px;
        font-weight: bold;
    }

    QPushButton#secondaryButton:hover {
        background-color: #CBE6EA;
    }
"""


class MedicineFormDialog(QDialog):
    """Modal form used for both adding and editing a medicine."""

    def __init__(
        self,
        parent: QWidget | None = None,
        medicine: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.medicine = medicine
        self.is_edit_mode = medicine is not None

        self.setWindowTitle(
            "Edit Medicine" if self.is_edit_mode else "Add Medicine"
        )
        self.setModal(True)
        self.setMinimumWidth(570)
        self.resize(620, 700)

        self.photo_path = ""
        self.photo_data = ""
        self.photo_name = ""
        self.setup_ui()
        self.load_categories()

        if self.is_edit_mode:
            self.populate_form()
        else:
            self.load_next_medicine_code()

    def setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        title = QLabel(
            "Edit Medicine" if self.is_edit_mode else "Add New Medicine"
        )
        title.setObjectName("dialogTitle")

        subtitle = QLabel(
            "Update the selected medicine information."
            if self.is_edit_mode
            else "Enter the medicine information below."
        )
        subtitle.setObjectName("dialogSubtitle")

        root.addWidget(title)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setVerticalSpacing(13)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )

        self.code_input = QLineEdit()
        self.code_input.setReadOnly(True)
        self.code_input.setPlaceholderText("Generated automatically")

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Medicine name")

        self.generic_input = QLineEdit()
        self.generic_input.setPlaceholderText("Generic name")

        self.batch_prefix_input = QLineEdit()
        self.batch_prefix_input.setPlaceholderText("Example: PAN, VTC, AMX")
        self.batch_prefix_input.setMaxLength(10)

        self.category_combo = QComboBox()
        self.category_combo.currentIndexChanged.connect(
            self.category_changed
        )

        self.dosage_combo = QComboBox()
        self.dosage_combo.addItems(
            [
                "Tablet",
                "Capsule",
                "Syrup",
                "Injection",
                "Cream",
                "Powder",
                "Drops",
                "Other",
            ]
        )

        self.strength_input = QLineEdit()
        self.strength_input.setPlaceholderText("Example: 500 mg")

        self.unit_combo = QComboBox()
        self.unit_combo.addItems(
            ["Strip", "Box", "Bottle", "Sachet", "Tube", "Vial", "Piece"]
        )

        self.min_stock_input = QSpinBox()
        self.min_stock_input.setRange(0, 1_000_000)
        self.min_stock_input.setButtonSymbols(
            QSpinBox.ButtonSymbols.NoButtons
        )

        self.status_combo = QComboBox()
        self.status_combo.addItems(["Active", "Inactive"])

        self.photo_button = QPushButton("Choose Photo")
        self.photo_button.setObjectName("secondaryButton")
        self.photo_button.clicked.connect(self.choose_photo)

        self.photo_status_label = QLabel("No photo selected")
        self.photo_status_label.setObjectName("cardSubtitle")

        photo_widget = QWidget()
        photo_layout = QVBoxLayout(photo_widget)
        photo_layout.setContentsMargins(0, 0, 0, 0)
        photo_layout.setSpacing(6)
        photo_layout.addWidget(self.photo_button)
        photo_layout.addWidget(self.photo_status_label)

        form.addRow("Medicine Code:", self.code_input)
        form.addRow("Medicine Name:", self.name_input)
        form.addRow("Generic Name:", self.generic_input)
        form.addRow("Batch Prefix:", self.batch_prefix_input)
        form.addRow("Category:", self.category_combo)
        form.addRow("Dosage Form:", self.dosage_combo)
        form.addRow("Strength:", self.strength_input)
        form.addRow("Unit:", self.unit_combo)
        form.addRow("Minimum Stock:", self.min_stock_input)
        form.addRow("Status:", self.status_combo)
        form.addRow("Medicine Photo:", photo_widget)
        buttons = QHBoxLayout()
        buttons.addStretch()

        clear_button = QPushButton("Clear")
        clear_button.setObjectName("secondaryButton")
        clear_button.clicked.connect(self.clear_form)

        cancel_button = QPushButton("Cancel")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(self.reject)

        save_button = QPushButton(
            "Update Medicine" if self.is_edit_mode else "Save Medicine"
        )
        save_button.setObjectName("primaryButton")
        save_button.clicked.connect(self.submit_form)

        buttons.addWidget(clear_button)
        buttons.addWidget(cancel_button)
        buttons.addWidget(save_button)

        form_content = QWidget()
        form_content.setMinimumWidth(510)
        form_content.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        form_content_layout = QVBoxLayout(form_content)
        form_content_layout.setContentsMargins(0, 0, 0, 0)
        form_content_layout.setSpacing(16)
        form_content_layout.addLayout(form)
        form_content_layout.addLayout(buttons)

        for field in (
            self.code_input,
            self.name_input,
            self.generic_input,
            self.batch_prefix_input,
            self.category_combo,
            self.dosage_combo,
            self.strength_input,
            self.unit_combo,
            self.min_stock_input,
            self.status_combo,
        ):
            field.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed,
            )

        form_scroll = QScrollArea()
        form_scroll.setObjectName("formScroll")
        form_scroll.setWidgetResizable(True)
        form_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        form_scroll.setWidget(form_content)
        root.addWidget(form_scroll, 1)

        self.setStyleSheet(FORM_STYLE)

    def load_categories(self) -> None:
        self.category_combo.blockSignals(True)
        self.category_combo.clear()

        for category in get_categories():
            self.category_combo.addItem(
                category["category_name"],
                category["category_id"],
            )

        self.category_combo.blockSignals(False)

        if self.category_combo.count() > 0:
            self.category_combo.setCurrentIndex(0)

    def category_changed(self, _index: int) -> None:
        if not self.is_edit_mode:
            self.load_next_medicine_code()

    def load_next_medicine_code(self) -> None:
        category_id = self.category_combo.currentData()

        if category_id is None:
            self.code_input.clear()
            return

        next_code = generate_next_medicine_code(category_id)
        self.code_input.setText(next_code or "Code unavailable")

    def populate_form(self) -> None:
        medicine = self.medicine or {}
        self.code_input.setText(str(medicine.get("medicine_code", "")))
        self.name_input.setText(str(medicine.get("medicine_name", "")))
        self.generic_input.setText(str(medicine.get("generic_name") or ""))
        self.batch_prefix_input.setText(
            str(medicine.get("batch_prefix") or "")
        )

        category_index = self.category_combo.findData(
            medicine.get("category_id")
        )
        if category_index >= 0:
            self.category_combo.setCurrentIndex(category_index)

        self.dosage_combo.setCurrentText(
            str(medicine.get("dosage_form") or "Tablet")
        )
        self.strength_input.setText(
            str(medicine.get("strength") or "")
        )
        self.unit_combo.setCurrentText(
            str(medicine.get("unit") or "Strip")
        )
        self.min_stock_input.setValue(
            int(medicine.get("warehouse_min_stock") or 0)
        )
        self.status_combo.setCurrentText(
            str(medicine.get("status") or "Active")
        )
        self.photo_path = str(medicine.get("photo_path") or "")
        self.photo_data = str(medicine.get("photo_data") or "")
        self.photo_name = str(medicine.get("photo_name") or "")
        self.update_photo_preview()

    def clear_form(self) -> None:
        self.name_input.clear()
        self.generic_input.clear()
        self.batch_prefix_input.clear()
        self.strength_input.clear()
        self.min_stock_input.setValue(0)
        self.status_combo.setCurrentText("Active")
        self.dosage_combo.setCurrentIndex(0)
        self.unit_combo.setCurrentIndex(0)
        self.photo_path = ""
        self.photo_data = ""
        self.photo_name = ""
        self.update_photo_preview()

        if not self.is_edit_mode and self.category_combo.count() > 0:
            self.category_combo.setCurrentIndex(0)
            self.load_next_medicine_code()

        self.name_input.setFocus()

    def validate_form(self) -> tuple[bool, str]:
        code = self.code_input.text().strip()
        name = self.name_input.text().strip()
        batch_prefix = self.batch_prefix_input.text().strip()

        if not code or code == "Code unavailable":
            return False, "A medicine code could not be generated."
        if not name:
            return False, "Medicine name is required."
        if not batch_prefix:
            return False, "Batch prefix is required."
        if not batch_prefix.isalpha():
            return (
                False,
                "Batch prefix must contain letters only, such as PAN or AMX.",
            )
        if self.category_combo.currentData() is None:
            return False, "Please create or select a medicine category."

        return True, ""

    def form_data(self) -> dict:
        return {
            "category_id": self.category_combo.currentData(),
            "medicine_name": self.name_input.text().strip(),
            "generic_name": self.generic_input.text().strip(),
            "batch_prefix": self.batch_prefix_input.text().strip().upper(),
            "dosage_form": self.dosage_combo.currentText(),
            "strength": self.strength_input.text().strip(),
            "unit": self.unit_combo.currentText(),
            "warehouse_min_stock": self.min_stock_input.value(),
            "status": self.status_combo.currentText(),
            "photo_path": self.photo_path,
            "photo_data": self.photo_data,
            "photo_name": self.photo_name,
        }

    def submit_form(self) -> None:
        valid, message = self.validate_form()
        if not valid:
            QMessageBox.warning(self, "Invalid Information", message)
            return

        data = self.form_data()

        if self.is_edit_mode:
            success, message = update_medicine(
                self.medicine["medicine_id"], data
            )
            failure_title = "Update Failed"
        else:
            data["medicine_code"] = self.code_input.text().strip().upper()
            success, message = add_medicine(data)
            failure_title = "Save Failed"

        if not success:
            QMessageBox.critical(self, failure_title, message)
            return

        QMessageBox.information(self, "Success", message)
        self.accept()

    def choose_photo(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Medicine Photo",
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
        )

        if not file_path:
            return

        project_root = Path(__file__).resolve().parent.parent
        photo_dir = project_root / "assets" / "medicine_photos"
        photo_dir.mkdir(parents=True, exist_ok=True)

        destination_path = photo_dir / Path(file_path).name
        if destination_path.exists():
            destination_path = (
                photo_dir
                / f"{Path(file_path).stem}_{uuid4().hex}{Path(file_path).suffix}"
            )

        shutil.copy2(file_path, destination_path)
        self.photo_path = destination_path.relative_to(project_root).as_posix()
        self.photo_name = destination_path.name

        with destination_path.open("rb") as image_file:
            self.photo_data = base64.b64encode(image_file.read()).decode("utf-8")

        self.update_photo_preview()

    def update_photo_preview(self) -> None:
        if self.photo_name:
            self.photo_status_label.setText(f"Selected: {self.photo_name}")
        else:
            self.photo_status_label.setText("No photo selected")


class MedicineWindow(QWidget):
    """Medicine list page with add and edit actions in a separate dialog."""

    def __init__(self) -> None:
        super().__init__()
        self.selected_medicine_id = None

        # Debounce search so MongoDB is not queried on every keystroke.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._run_debounced_search)
        self._pending_search_text = ""

        # Top sellers are expensive to calculate with an aggregation pipeline.
        # Cache them and refresh only after add/update operations.
        self._top_medicines_cache = get_top_selling_medicines(3)

        self.setup_ui()
        self.load_medicines()

    def setup_ui(self) -> None:
        self.setObjectName("medicinePage")
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 25, 30, 25)
        root.setSpacing(20)

        title = QLabel("Medicine Management")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "Search, view and manage medicine master information."
        )
        subtitle.setObjectName("pageSubtitle")

        root.addWidget(title)
        root.addWidget(subtitle)
        root.addWidget(self.create_list_card(), 1)

        self.setStyleSheet(
            """
            QWidget#medicinePage {
                background-color: #F4FAF8;
                color: #163C3A;
            }

            QLabel#pageTitle {
                color: #163C3A;
                font-size: 26px;
                font-weight: bold;
            }

            QLabel#pageSubtitle {
                color: #607A78;
                font-size: 14px;
            }

            QFrame#card {
                background-color: #FFFFFF;
                border: 1px solid #D6E7E4;
                border-radius: 12px;
            }

            QLabel#sectionTitle {
                color: #163C3A;
                font-size: 18px;
                font-weight: bold;
            }

            QLineEdit {
                min-height: 38px;
                padding-left: 10px;
                border: 1px solid #C7DDD9;
                border-radius: 7px;
                background-color: #FFFFFF;
                color: #163C3A;
            }

            QLineEdit:focus {
                border: 2px solid #2A9D8F;
            }

            QPushButton#addButton {
                min-height: 40px;
                padding: 0 20px;
                background-color: #187C74;
                color: white;
                border: none;
                border-radius: 7px;
                font-weight: bold;
            }

            QPushButton#addButton:hover {
                background-color: #12635D;
            }

            QScrollArea {
                border: none;
                background: #F4FAF8;
            }

            QScrollArea > QWidget > QWidget {
                background: #F4FAF8;
            }

            QWidget#medicineCard {
                background-color: #FFFFFF;
                border: 1px solid #D6E7E4;
                border-radius: 12px;
            }

            QLabel#cardTitle {
                color: #163C3A;
                font-size: 16px;
                font-weight: bold;
            }

            QLabel#cardSubtitle {
                color: #607A78;
                font-size: 12px;
            }

            QLabel#pillLabel {
                color: white;
                font-size: 11px;
                font-weight: bold;
                padding: 4px 10px;
                border-radius: 999px;
            }

            QPushButton#editButton {
                background-color: #187C74;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: bold;
            }

            QPushButton#editButton:hover {
                background-color: #12635D;
            }

            QPushButton#galleryButton {
                background-color: #FFFFFF;
                border: 1px solid #D6E7E4;
                border-radius: 14px;
                padding: 10px;
                text-align: left;
                min-height: 285px;
            }

            QPushButton#galleryButton:hover {
                border: 2px solid #2A9D8F;
                background-color: #FBFFFE;
            }

            QPushButton#galleryButton:checked {
                border: 2px solid #2A9D8F;
                background-color: #EAF7F4;
            }

            QLabel#galleryName {
                color: #163C3A;
                font-size: 14px;
                font-weight: bold;
                padding: 2px 4px;
            }

            QLabel#galleryCode {
                color: #607A78;
                font-size: 11px;
                padding-bottom: 2px;
            }

            QLabel#salesBadge {
                color: #163C3A;
                background-color: #F1D68A;
                border-radius: 999px;
                padding: 5px 10px;
                font-size: 11px;
                font-weight: bold;
            }
            """
        )

    def create_list_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(15)

        heading_row = QHBoxLayout()
        section_title = QLabel("Medicine Gallery")
        section_title.setObjectName("sectionTitle")

        add_button = QPushButton("+  Add Medicine")
        add_button.setObjectName("addButton")
        add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        add_button.clicked.connect(self.open_add_dialog)

        heading_row.addWidget(section_title)
        heading_row.addStretch()
        heading_row.addWidget(add_button)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search medicine name, code or category..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.search_medicines)

        self.gallery_container = QWidget()
        self.gallery_layout = QGridLayout(self.gallery_container)
        self.gallery_layout.setContentsMargins(8, 8, 8, 8)
        self.gallery_layout.setHorizontalSpacing(18)
        self.gallery_layout.setVerticalSpacing(18)
        self.gallery_layout.setColumnStretch(0, 1)
        self.gallery_layout.setColumnStretch(1, 1)
        self.gallery_layout.setColumnStretch(2, 1)

        self.gallery_scroll = QScrollArea()
        self.gallery_scroll.setWidgetResizable(True)
        self.gallery_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.gallery_scroll.setWidget(self.gallery_container)

        layout.addLayout(heading_row)
        layout.addWidget(self.search_input)
        layout.addWidget(self.gallery_scroll, 1)
        return card

    def load_medicines(self, search_text: str = "") -> None:
        while self.gallery_layout.count():
            child = self.gallery_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        search_text = search_text.strip()
        medicines = get_medicines(search_text)

        # Do NOT run the expensive sales aggregation during every search.
        # Use the cached result and only show/filter it when appropriate.
        top_medicines = list(self._top_medicines_cache)

        # Keep the top-selling section visible above the normal medicine gallery.
        current_search = search_text.strip().lower()
        if current_search:
            top_medicines = [
                medicine
                for medicine in top_medicines
                if current_search in str(medicine.get("medicine_name") or "").lower()
                or current_search in str(medicine.get("medicine_code") or "").lower()
            ]

        if not top_medicines and not medicines:
            empty_state = QLabel("No medicines match your search yet.")
            empty_state.setObjectName("cardSubtitle")
            empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_state.setStyleSheet(
                "color: #64748B; padding: 24px; background: white; border: 1px dashed #CBD5E1; border-radius: 12px;"
            )
            self.gallery_layout.addWidget(empty_state, 0, 0, 1, 3)
            return

        grid_index = 0

        if top_medicines:
            top_title = QLabel("Top 3 Most Sold")
            top_title.setObjectName("sectionTitle")
            self.gallery_layout.addWidget(top_title, grid_index, 0, 1, 3)
            grid_index += 1

            for medicine in top_medicines:
                row = grid_index + (medicine.get("sales_rank", 1) - 1) // 3
                col = (medicine.get("sales_rank", 1) - 1) % 3
                button = self.create_medicine_card(medicine, show_sales=True)
                self.gallery_layout.addWidget(button, row, col)

            grid_index += (len(top_medicines) + 2) // 3

        if medicines:
            all_title = QLabel("All Medicines")
            all_title.setObjectName("sectionTitle")
            self.gallery_layout.addWidget(all_title, grid_index, 0, 1, 3)
            grid_index += 1

            for index, medicine in enumerate(medicines):
                row = grid_index + index // 3
                col = index % 3
                button = self.create_medicine_card(medicine)
                self.gallery_layout.addWidget(button, row, col)

    def create_medicine_card(
        self, medicine: dict, show_sales: bool = False
    ) -> QPushButton:
        button = QPushButton()
        button.setObjectName("galleryButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setCheckable(True)
        button.setMinimumSize(320, 285)
        button.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        button.clicked.connect(
            lambda checked=False, med=medicine: self.select_medicine_card(med)
        )

        is_selected = (
            self.selected_medicine_id is not None
            and medicine.get("medicine_id") == self.selected_medicine_id
        )
        button.setChecked(is_selected)

        layout = QVBoxLayout(button)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(9)

        photo_label = QLabel()
        photo_label.setMinimumSize(0, 195)
        photo_label.setMaximumHeight(195)
        photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo_label.setStyleSheet(
            "border: 1px solid #CBD5E1; border-radius: 10px; "
            "background-color: #F8FAFC; color: #64748B;"
        )

        photo_data = medicine.get("photo_data") or ""
        photo_path = medicine.get("photo_path") or ""
        pixmap = QPixmap()

        if photo_data:
            try:
                image_bytes = base64.b64decode(photo_data)
                pixmap.loadFromData(image_bytes)
            except Exception:
                pixmap = QPixmap()
        elif photo_path:
            resolved_path = Path(photo_path)
            if not resolved_path.is_absolute():
                resolved_path = (
                    Path(__file__).resolve().parent.parent / resolved_path
                )
            if resolved_path.exists():
                pixmap.load(str(resolved_path))

        if not pixmap.isNull():
            scaled_pixmap = pixmap.scaled(
                300,
                185,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            photo_label.setPixmap(scaled_pixmap)
        else:
            photo_label.setText("No medicine photo")

        title = QLabel(str(medicine.get("medicine_name", "")))
        title.setObjectName("galleryName")
        title.setWordWrap(True)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setMinimumHeight(40)

        code = QLabel(str(medicine.get("medicine_code", "")))
        code.setObjectName("galleryCode")
        code.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(photo_label)
        layout.addWidget(title)
        layout.addWidget(code)

        if show_sales:
            sold = QLabel(
                f"Rank #{int(medicine.get('sales_rank') or 0)}  •  "
                f"{int(medicine.get('sold_quantity') or 0):,} units sold"
            )
            sold.setObjectName("salesBadge")
            sold.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(sold)

        return button

    def select_medicine_card(self, medicine: dict) -> None:
        # Open the editor directly. Do not keep a selected card state, because
        # rebuilding the gallery while a card is selected caused the same
        # medicine to be reopened whenever the user searched or clicked again.
        self.selected_medicine_id = None
        self.open_edit_dialog(medicine)

    def search_medicines(self, search_text: str) -> None:
        # Searching should never be affected by a previously selected medicine.
        self.selected_medicine_id = None

        # Wait until the user pauses typing before querying MongoDB.
        self._pending_search_text = search_text.strip()
        self._search_timer.start()

    def _run_debounced_search(self) -> None:
        self.load_medicines(self._pending_search_text)

    def open_add_dialog(self) -> None:
        dialog = MedicineFormDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._top_medicines_cache = get_top_selling_medicines(3)
            self.load_medicines(self.search_input.text().strip())

    def open_edit_dialog(self, medicine: dict | None = None) -> None:
        if not medicine:
            QMessageBox.warning(
                self,
                "No Medicine Selected",
                "Please select a medicine from the list.",
            )
            return

        dialog = MedicineFormDialog(self, medicine)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._top_medicines_cache = get_top_selling_medicines(3)
            self.load_medicines(self.search_input.text().strip())
