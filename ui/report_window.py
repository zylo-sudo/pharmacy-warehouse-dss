"""Card-based report control center for exporting live MongoDB data."""

from __future__ import annotations

import csv
from datetime import date

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from modules.report_service import get_report, get_report_branches


class ReportWindow(QWidget):
    """Separate export card for every operational report."""

    REPORTS = (
        {
            "name": "Sales",
            "title": "Sales Report",
            "icon": "📊",
            "description": (
                "Export completed sales, invoice totals, quantities, "
                "discounts and branch information."
            ),
            "dates": True,
            "branch": True,
        },
        {
            "name": "Branch Inventory",
            "title": "Branch Inventory Report",
            "icon": "🏪",
            "description": (
                "Export current branch stock, batch numbers, minimum "
                "stock, status and inventory value."
            ),
            "dates": False,
            "branch": True,
        },
        {
            "name": "Warehouse Inventory",
            "title": "Warehouse Inventory Report",
            "icon": "📦",
            "description": (
                "Export the current warehouse stock by medicine, batch, "
                "expiry date, quantity and value."
            ),
            "dates": False,
            "branch": False,
        },
        {
            "name": "Receipt History",
            "title": "Receipt History Report",
            "icon": "🧾",
            "description": (
                "Export the existing warehouse receipt history with the "
                "correct receipt number, supplier and received items."
            ),
            "dates": True,
            "branch": False,
        },
        {
            "name": "Stock Transfer",
            "title": "Stock Transfer Report",
            "icon": "🔄",
            "description": (
                "Export transfer history with destination branch, "
                "medicine, batch, quantity and prices."
            ),
            "dates": True,
            "branch": True,
        },
        {
            "name": "Expiry",
            "title": "Expiry Report",
            "icon": "⚠️",
            "description": (
                "Export expired and near-expiry stock from the warehouse "
                "and all branches."
            ),
            "dates": False,
            "branch": True,
        },
        {
            "name": "Decision Support",
            "title": "Decision Support Report",
            "icon": "🧠",
            "description": (
                "Export current inventory decisions, stock risks and "
                "recommended actions."
            ),
            "dates": False,
            "branch": True,
        },
    )

    def __init__(self) -> None:
        super().__init__()
        self.cards: dict[str, dict] = {}
        self.branches: list[dict] = []
        self.setup_ui()
        self.load_branches()

    def setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        title = QLabel("Report Control Center")
        title.setObjectName("reportPageTitle")
        subtitle = QLabel(
            "Generate and export current pharmacy data from each existing module."
        )
        subtitle.setObjectName("reportSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setObjectName("reportScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        content = QWidget()
        content.setObjectName("reportContent")
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 6, 8, 8)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)

        for index, config in enumerate(self.REPORTS):
            grid.addWidget(
                self._create_report_card(config),
                index // 2,
                index % 2,
            )

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch((len(self.REPORTS) + 1) // 2, 1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        self.setStyleSheet(
            """
            QWidget#reportContent, QScrollArea#reportScroll {
                background: transparent;
                border: none;
            }
            QLabel#reportPageTitle {
                color: #17324D;
                font-size: 26px;
                font-weight: 700;
            }
            QLabel#reportSubtitle {
                color: #107070;
                font-size: 12px;
                padding-bottom: 4px;
            }
            QFrame#reportCard {
                background: white;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QLabel#reportIcon {
                background: #EEF3F7;
                border-radius: 8px;
                font-size: 22px;
            }
            QLabel#reportCardTitle {
                color: #17324D;
                font-size: 16px;
                font-weight: 700;
            }
            QLabel#reportCardDescription {
                color: #107070;
                font-size: 11px;
            }
            QLabel#reportFieldLabel {
                color: #475569;
                font-size: 11px;
                font-weight: 600;
            }
            QComboBox, QDateEdit {
                min-height: 32px;
                padding: 0 8px;
                background: white;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                color: #17324D;
            }
            QPushButton#reportExportButton {
                min-height: 36px;
                border: none;
                border-radius: 6px;
                background: #16324F;
                color: white;
                font-weight: 700;
            }
            QPushButton#reportExportButton:hover {
                background: #1F6F8B;
            }
            QPushButton#reportExportButton:pressed {
                background: #107070;
            }
            """
        )

    def _create_report_card(self, config: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("reportCard")
        card.setMinimumHeight(260 if config["dates"] else 220)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(11)

        heading = QHBoxLayout()
        heading.setSpacing(12)
        icon = QLabel(config["icon"])
        icon.setObjectName("reportIcon")
        icon.setFixedSize(48, 48)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel(config["title"])
        title.setObjectName("reportCardTitle")
        heading.addWidget(icon)
        heading.addWidget(title)
        heading.addStretch()
        layout.addLayout(heading)

        description = QLabel(config["description"])
        description.setObjectName("reportCardDescription")
        description.setWordWrap(True)
        layout.addWidget(description)

        controls: dict = {"config": config}

        if config["branch"]:
            branch_combo = QComboBox()
            branch_combo.addItem("All Branches", None)
            controls["branch"] = branch_combo
            layout.addLayout(
                self._field_row("Branch", branch_combo)
            )

        if config["dates"]:
            today = QDate.currentDate()
            start_date = QDateEdit(today.addYears(-1))
            end_date = QDateEdit(today)
            for field in (start_date, end_date):
                field.setCalendarPopup(True)
                field.setDisplayFormat("dd-MM-yyyy")
            controls["start"] = start_date
            controls["end"] = end_date
            layout.addLayout(self._field_row("From", start_date))
            layout.addLayout(self._field_row("To", end_date))

        layout.addStretch()
        export_button = QPushButton(f"Export {config['title']} to CSV")
        export_button.setObjectName("reportExportButton")
        export_button.clicked.connect(
            lambda checked=False, report_name=config["name"]:
            self.export_report(report_name)
        )
        layout.addWidget(export_button)

        self.cards[config["name"]] = controls
        return card

    def _field_row(self, text: str, widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        label = QLabel(text)
        label.setObjectName("reportFieldLabel")
        label.setFixedWidth(55)
        row.addWidget(label)
        row.addWidget(widget, 1)
        return row

    def load_branches(self) -> None:
        self.branches = get_report_branches()
        for controls in self.cards.values():
            combo = controls.get("branch")
            if combo is None:
                continue
            selected = combo.currentData()
            combo.clear()
            combo.addItem("All Branches", None)
            selected_index = 0
            for branch in self.branches:
                branch_id = branch.get("branch_id")
                name = branch.get("branch_name") or f"Branch {branch_id}"
                code = branch.get("branch_code", "")
                combo.addItem(
                    f"{code} - {name}" if code else name,
                    branch_id,
                )
                if branch_id == selected:
                    selected_index = combo.count() - 1
            combo.setCurrentIndex(selected_index)

    def refresh_report(self) -> None:
        """Compatibility method used by MainWindow when reopening this page."""
        self.load_branches()

    def _python_date(self, field: QDateEdit) -> date:
        value = field.date()
        return date(value.year(), value.month(), value.day())

    def export_report(self, report_name: str) -> None:
        controls = self.cards[report_name]
        today = date.today()
        start = today.replace(year=today.year - 1)
        end = today

        if controls["config"]["dates"]:
            start = self._python_date(controls["start"])
            end = self._python_date(controls["end"])
            if start > end:
                QMessageBox.warning(
                    self,
                    "Invalid Date Range",
                    "The From date cannot be after the To date.",
                )
                return

        branch_id = (
            controls["branch"].currentData()
            if controls.get("branch") is not None
            else None
        )

        try:
            report = get_report(report_name, start, end, branch_id)
        except Exception as error:
            QMessageBox.critical(
                self,
                "Report Error",
                f"The report could not be loaded.\n\n{error}",
            )
            return

        if report.get("error"):
            QMessageBox.warning(
                self,
                "Report Error",
                f"The report could not be loaded.\n\n{report['error']}",
            )
            return

        headers = report.get("headers", [])
        rows = report.get("rows", [])
        if not headers:
            QMessageBox.information(
                self,
                "Export Report",
                "There is no report data to export.",
            )
            return

        default_name = (
            report.get("title", report_name)
            .lower()
            .replace(" ", "_")
            + f"_{QDate.currentDate().toString('yyyyMMdd')}.csv"
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            f"Export {report.get('title', report_name)}",
            default_name,
            "CSV Files (*.csv)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow([report.get("title", report_name)])
                writer.writerow(
                    ["Generated", QDate.currentDate().toString("dd-MM-yyyy")]
                )
                if controls["config"]["dates"]:
                    writer.writerow(
                        [
                            "Date Range",
                            controls["start"].date().toString("dd-MM-yyyy"),
                            "to",
                            controls["end"].date().toString("dd-MM-yyyy"),
                        ]
                    )
                if controls.get("branch") is not None:
                    writer.writerow(
                        ["Branch", controls["branch"].currentText()]
                    )
                writer.writerow([])
                writer.writerow(headers)
                writer.writerows(rows)
        except OSError as error:
            QMessageBox.critical(
                self,
                "Export Error",
                f"Could not export the report.\n\n{error}",
            )
            return

        QMessageBox.information(
            self,
            "Export Complete",
            f"{len(rows):,} record(s) exported successfully:\n{path}",
        )
