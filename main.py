import sys

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

from database.mongo_connection import close_database, load_env_file
from ui.login_window import LoginWindow


def _cleanup_resources() -> None:
    """Release MongoDB and optional PySpark resources cleanly on exit."""
    try:
        from modules.spark_analysis_service import stop_spark_session

        stop_spark_session()
    except Exception:
        pass
    close_database()


def main() -> None:
    """Start the Pharmacy Decision Support System."""

    load_env_file()
    app = QApplication(sys.argv)
    app.aboutToQuit.connect(_cleanup_resources)

    app.setApplicationName(
        "Multi-Branch Pharmacy Warehouse and Decision Support System"
    )

    # Prevent the Windows 8514oem font error
    app.setFont(QFont("Segoe UI", 10))

    # Keep labels and form controls readable when a module stylesheet omits
    # an explicit foreground color.
    app.setStyleSheet(
        """
        QLabel { color: #17324D; }
        QLineEdit, QComboBox, QDateEdit, QSpinBox, QTextEdit {
            color: #17324D;
            background-color: #FFFFFF;
            border: 1px solid #C9D5DF;
            border-radius: 8px;
        }
        QLineEdit:focus, QComboBox:focus, QDateEdit:focus,
        QSpinBox:focus, QTextEdit:focus {
            border: 2px solid #168C8C;
            background-color: #FFFFFF;
        }
        QComboBox QAbstractItemView {
            color: #17324D;
            background-color: #FFFFFF;
            selection-background-color: #DDF2F2;
            selection-color: #14324A;
        }
        QCalendarWidget {
            color: #17324D;
            background-color: #FFFFFF;
            border: 1px solid #C9D5DF;
        }
        QCalendarWidget QWidget {
            color: #17324D;
            background-color: #FFFFFF;
        }
        QCalendarWidget QAbstractItemView {
            color: #17324D;
            background-color: #FFFFFF;
            selection-background-color: #DDF2F2;
            selection-color: #14324A;
            alternate-background-color: #FFFFFF;
        }
        QTableWidget {
            color: #17324D;
            background-color: #FFFFFF;
            alternate-background-color: #F8FAFC;
            selection-background-color: #DDF2F2;
            selection-color: #14324A;
            gridline-color: #EEF3F7;
        }
        QTableWidget::item {
            color: #17324D;
            background-color: transparent;
        }
        QTableWidget::item:selected {
            color: #14324A;
            background-color: #DDF2F2;
        }
        QHeaderView::section {
            color: #FFFFFF;
            background-color: #102F49;
            border: none;
            padding: 8px;
            font-weight: bold;
        }
        QMessageBox {
            background-color: #FFFFFF;
            color: #17324D;
        }
        QMessageBox QLabel {
            color: #17324D;
            background-color: #FFFFFF;
        }
        QMessageBox QPushButton {
            color: #17324D;
            background-color: #FFFFFF;
            border: 1px solid #C9D5DF;
            border-radius: 6px;
            padding: 7px 16px;
        }
        QMessageBox QPushButton:hover {
            background-color: #F8FAFC;
        }
        """
    )

    login_window = LoginWindow()
    login_window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()