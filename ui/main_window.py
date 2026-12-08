from collections import Counter
from datetime import datetime, timedelta, timezone

from PyQt6.QtCore import (
    QEasingCurve,
    QObject,
    QPropertyAnimation,
    QPointF,
    QRectF,
    QThread,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtWidgets import QGraphicsOpacityEffect
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QToolTip
from PyQt6.QtWebEngineWidgets import QWebEngineView

from ui.analysis_window import InteractiveChart

from modules.stock_transfer_service import (
    receive_stock_transfer_item,
    reject_stock_transfer_item,
)


class NotificationLoader(QObject):
    """Load role-specific notifications without blocking the main window."""

    finished = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, role: str, branch_id: int | None = None) -> None:
        super().__init__()
        self.role = role
        self.branch_id = branch_id

    @pyqtSlot()
    def run(self) -> None:
        try:
            if self.role == "Manager":
                from modules.inventory_decision_service import get_inventory_decisions

                result = get_inventory_decisions()
                if result.get("error"):
                    raise RuntimeError(result["error"])
                # Managers receive ONLY Inventory Decision Support alerts.
                # Never query stock transfers for the manager notification badge.
                self.finished.emit({
                    "type": "manager",
                    **result,
                    "transfers": [],
                })
                return

            if self.role == "Cashier":
                self.finished.emit({
                    "type": "cashier",
                    "transfers": self._get_cashier_transfers(),
                })
                return

            self.finished.emit({"type": "cashier", "transfers": []})
        except Exception as error:
            self.failed.emit(str(error))

    def _get_cashier_transfers(self) -> list[dict]:
        if self.branch_id is None:
            return []

        from database.mongo_connection import get_database

        db = get_database()
        transfers = db["stock_transfers"]
        transfer_items = db["stock_transfer_items"]
        medicines = db["medicines"]

        # Keep a useful recent window so a cashier who logs in after a transfer
        # can still see it. Read status is handled locally by MainWindow.
        since = datetime.now(timezone.utc) - timedelta(days=7)
        transfer_rows = list(
            transfers.find(
                {
                    "branch_id": int(self.branch_id),
                    "status": {"$in": ["Pending", "Partially Received"]},
                    "transfer_date": {"$gte": since},
                },
                {
                    "_id": 0,
                    "transfer_id": 1,
                    "transfer_no": 1,
                    "transfer_date": 1,
                },
            ).sort("transfer_date", -1).limit(100)
        )

        if not transfer_rows:
            return []

        medicine_ids = set()
        item_rows = []
        for transfer in transfer_rows:
            items = list(
                transfer_items.find(
                    {
                        "transfer_id": transfer["transfer_id"],
                        "$or": [
                            {"receive_status": {"$exists": False}},
                            {"receive_status": "Pending"},
                        ],
                    },
                    {
                        "_id": 0,
                        "transfer_item_id": 1,
                        "medicine_id": 1,
                        "batch_number": 1,
                        "quantity": 1,
                        "receive_status": 1,
                    },
                )
            )
            for item in items:
                item["transfer_id"] = transfer["transfer_id"]
                item["transfer_no"] = transfer.get("transfer_no", "")
                item["transfer_date"] = transfer.get("transfer_date")
                medicine_ids.add(int(item.get("medicine_id", 0)))
                item_rows.append(item)

        medicine_map = {}
        if medicine_ids:
            for medicine in medicines.find(
                {"medicine_id": {"$in": list(medicine_ids)}},
                {"_id": 0, "medicine_id": 1, "medicine_name": 1},
            ):
                medicine_map[int(medicine["medicine_id"])] = medicine.get(
                    "medicine_name", "Medicine"
                )

        return [
            {
                "transfer_id": int(row.get("transfer_id", 0)),
                "transfer_item_id": int(row.get("transfer_item_id", 0)),
                "transfer_no": str(row.get("transfer_no", "")),
                "transfer_date": row.get("transfer_date"),
                "medicine_id": int(row.get("medicine_id", 0)),
                "medicine_name": medicine_map.get(
                    int(row.get("medicine_id", 0)), "Medicine"
                ),
                "batch_number": str(row.get("batch_number", "")),
                "quantity": int(row.get("quantity", 0)),
            }
            for row in item_rows
        ]


class DashboardLoader(QObject):
    """Load dashboard queries away from the Qt event loop."""

    finished = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, branch_id: int | None = None) -> None:
        super().__init__()
        self.branch_id = branch_id

    @pyqtSlot()
    def run(self) -> None:
        try:
            from modules.inventory_service import get_inventory_summary
            from modules.report_service import get_report_branches
            from modules.spark_analysis_service import get_sales_overview

            self.finished.emit({
                "overview": get_sales_overview(branch_id=self.branch_id),
                "inventory": get_inventory_summary(),
                "branches": get_report_branches(),
            })
        except Exception as error:
            self.failed.emit(str(error))


class DashboardDonutChart(QWidget):
    """Hoverable donut chart for category sales."""

    COLORS = ["#287BE5", "#42B866", "#7053D6", "#F28B2C", "#2CA6B3", "#A9B6C4"]

    def __init__(self) -> None:
        super().__init__()
        self.labels: list[str] = []
        self.values: list[float] = []
        self.hovered_index: int | None = None
        self.hit_areas: list[tuple[QRectF, int]] = []
        self.setMinimumHeight(225)
        self.setMouseTracking(True)

    def set_data(self, labels: list[str], values: list[float]) -> None:
        self.labels = labels
        self.values = [float(value or 0) for value in values]
        self.hovered_index = None
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#FFFFFF"))
        self.hit_areas.clear()
        if not self.values or sum(self.values) <= 0:
            painter.setPen(QColor("#64748B"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No category data available")
            return

        total = sum(self.values)
        size = min(self.height() - 28, self.width() * 0.48)
        chart_rect = QRectF(18, 14, size, size)
        start_angle = 90 * 16
        for index, value in enumerate(self.values):
            span = -round(value / total * 360 * 16)
            color = QColor(self.COLORS[index % len(self.COLORS)])
            if index == self.hovered_index:
                color = color.lighter(118)
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPie(chart_rect, start_angle, span)
            self.hit_areas.append((chart_rect, index))
            start_angle += span

        hole = chart_rect.adjusted(size * 0.27, size * 0.27, -size * 0.27, -size * 0.27)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(hole)
        painter.setPen(QColor("#17324D"))
        painter.drawText(hole, Qt.AlignmentFlag.AlignCenter, "Sales")

        left = chart_rect.right() + 18
        for index, (label, value) in enumerate(zip(self.labels, self.values)):
            y = 30 + index * 30
            painter.setBrush(QColor(self.COLORS[index % len(self.COLORS)]))
            painter.drawRoundedRect(QRectF(left, y - 8, 9, 9), 2, 2)
            painter.setPen(QColor("#17324D"))
            painter.drawText(QRectF(left + 16, y - 12, self.width() - left - 20, 22),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             f"{label[:18]}  {value:.0f}%")

    def mouseMoveEvent(self, event) -> None:
        position = event.position()
        hovered = None
        for area, index in self.hit_areas:
            if area.contains(position):
                hovered = index
                QToolTip.showText(
                    self.mapToGlobal(position.toPoint()),
                    f"{self.labels[index]}: {self.values[index]:.1f}%",
                    self,
                )
                break
        if hovered != self.hovered_index:
            self.hovered_index = hovered
            self.update()
        super().mouseMoveEvent(event)


class DashboardMyanmarMap(QWidget):
    """Interactive stylized Myanmar map with branch labels and sales."""

    CITY_POINTS = {
        "yangon": (0.39, 0.76), "mandalay": (0.52, 0.43),
        "naypyidaw": (0.48, 0.56), "nay pyi taw": (0.48, 0.56),
        "bago": (0.45, 0.69), "taunggyi": (0.62, 0.60),
        "pathein": (0.25, 0.70), "myitkyina": (0.58, 0.12),
        "sittwe": (0.10, 0.37), "myeik": (0.34, 0.93),
    }

    DOT_COLORS = ["#1769C2", "#42B866", "#F08A24", "#7053D6", "#2CA6B3",
                  "#D64F6E", "#8B9A57", "#4F7295", "#D2A83E", "#6B8E75"]

    def __init__(self) -> None:
        super().__init__()
        self.branches: list[dict] = []
        self.hit_areas: list[tuple[QRectF, int]] = []
        self.hovered_index: int | None = None
        self.setMinimumHeight(225)
        self.setMinimumWidth(160)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.setMouseTracking(True)

    def set_data(self, branches: list[dict]) -> None:
        self.branches = []
        for index, branch in enumerate(branches):
            name = str(branch.get("branch_name", "Branch"))
            point = next(
                (coords for city, coords in self.CITY_POINTS.items() if city in name.lower()),
                (0.25 + (index % 4) * 0.15, 0.28 + (index % 3) * 0.2),
            )
            self.branches.append({**branch, "branch_name": name, "point": point})
        self.hovered_index = None
        self.update()

    def _position(self, point: tuple[float, float]) -> QPointF:
        area = QRectF(10, 8, self.width() - 20, self.height() - 28)
        return QPointF(area.left() + point[0] * area.width(), area.top() + point[1] * area.height())

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#FFFFFF"))
        outline = [(0.42, 0.02), (0.62, 0.08), (0.70, 0.23), (0.66, 0.38),
                   (0.78, 0.52), (0.67, 0.64), (0.58, 0.73), (0.50, 0.98),
                   (0.40, 0.84), (0.30, 0.76), (0.20, 0.66), (0.08, 0.55),
                   (0.14, 0.39), (0.24, 0.30), (0.30, 0.16)]
        path = QPainterPath(self._position(outline[0]))
        for point in outline[1:]:
            path.lineTo(self._position(point))
        path.closeSubpath()
        painter.setBrush(QColor("#BFECC3"))
        painter.setPen(QPen(QColor("#6BC57B"), 2))
        painter.drawPath(path)
        painter.setPen(QColor("#4A9E5A"))
        painter.drawText(QRectF(25, self.height() - 22, 180, 18), "MYANMAR")
        self.hit_areas.clear()
        for index, branch in enumerate(self.branches):
            position = self._position(branch["point"])
            dot_color = self.DOT_COLORS[index % len(self.DOT_COLORS)]
            painter.setBrush(QColor(dot_color).lighter(118) if index == self.hovered_index else QColor(dot_color))
            painter.setPen(QPen(QColor("#FFFFFF"), 2))
            radius = 8 if index == self.hovered_index else 6
            painter.drawEllipse(position, radius, radius)
            self.hit_areas.append((QRectF(position.x() - 12, position.y() - 12, 24, 24), index))

    def mouseMoveEvent(self, event) -> None:
        position = event.position()
        hovered = None
        for area, index in self.hit_areas:
            if area.contains(position):
                hovered = index
                branch = self.branches[index]
                QToolTip.showText(
                    self.mapToGlobal(position.toPoint()),
                    f"{branch['branch_name']}\nSales: MMK {branch.get('revenue', 0):,.2f}",
                    self,
                )
                break
        if hovered != self.hovered_index:
            self.hovered_index = hovered
            self.update()
        super().mouseMoveEvent(event)


class NotificationDialog(QDialog):
    """Role-aware notification list opened from the notification bell."""

    view_details_requested = pyqtSignal()
    view_transfer_requested = pyqtSignal(object)
    accept_transfer_requested = pyqtSignal(object)
    reject_transfer_requested = pyqtSignal(object)
    acknowledge_requested = pyqtSignal()
    mute_changed = pyqtSignal(bool)

    def __init__(
        self,
        notifications: list[dict],
        sound_muted: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Notifications")
        self.resize(650, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        title = QLabel(f"🔔  Notifications ({len(notifications)})")
        title.setObjectName("notificationTitle")
        root.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        alerts_layout = QVBoxLayout(container)
        alerts_layout.setContentsMargins(0, 0, 0, 0)
        alerts_layout.setSpacing(8)

        if not notifications:
            empty = QLabel("No new notifications.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #64748B; padding: 60px;")
            alerts_layout.addWidget(empty)
        else:
            groups: dict[str, list[dict]] = {}
            for notification in notifications:
                groups.setdefault(notification["kind"], []).append(notification)

            group_order = ("Expired", "Out of Stock", "Low Stock", "Near Expiry")
            for kind in group_order:
                items = groups.pop(kind, [])
                if not items:
                    continue
                locations = Counter(item["location"] for item in items)
                location_text = ", ".join(
                    f"{location}: {count}"
                    for location, count in locations.most_common(5)
                )
                if len(locations) > 5:
                    location_text += f", +{len(locations) - 5} more locations"
                alert = QLabel(
                    f"{items[0]['icon']}  {kind}  —  {len(items)} issue(s)\n"
                    f"{location_text}"
                )
                alert.setWordWrap(True)
                alert.setStyleSheet(
                    "background: {background}; color: #17324D; "
                    "border: 1px solid {border}; border-radius: 7px; "
                    "padding: 10px;".format(
                        background=items[0]["background"],
                        border=items[0]["border"],
                    )
                )
                alerts_layout.addWidget(alert)

            # Stock transfers are actionable for Cashiers.
            transfer_items = groups.pop("Stock Transfer", [])
            for item in transfer_items:
                row = QFrame()
                row.setStyleSheet(
                    "QFrame { background: #e9f7f7; border: 1px solid #8ac9c9; "
                    "border-radius: 7px; padding: 8px; }"
                )
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(8, 6, 8, 6)
                message_label = QLabel(item["message"])
                message_label.setWordWrap(True)
                row_layout.addWidget(message_label, 1)
                view_button = QPushButton("View")
                view_button.setObjectName("secondaryButton")
                view_button.clicked.connect(
                    lambda checked=False, notification=item:
                    self.view_transfer_requested.emit(notification)
                )

                row_layout.addWidget(view_button)

                if item.get("actionable", True):
                    accept_button = QPushButton("Accept")
                    accept_button.setObjectName("primaryButton")
                    accept_button.clicked.connect(
                        lambda checked=False, notification=item:
                        self.accept_transfer_requested.emit(notification)
                    )

                    reject_button = QPushButton("Reject")
                    reject_button.setObjectName("dangerButton")
                    reject_button.clicked.connect(
                        lambda checked=False, notification=item:
                        self.reject_transfer_requested.emit(notification)
                    )

                    row_layout.addWidget(accept_button)
                    row_layout.addWidget(reject_button)
                alerts_layout.addWidget(row)

            # Safely display any unexpected alert categories as grouped cards.
            for kind, items in groups.items():
                alert = QLabel(f"{items[0]['icon']}  {kind}  —  {len(items)} issue(s)")
                alert.setStyleSheet(
                    "background: {background}; color: #17324D; "
                    "border: 1px solid {border}; border-radius: 7px; "
                    "padding: 10px;".format(
                        background=items[0]["background"],
                        border=items[0]["border"],
                    )
                )
                alerts_layout.addWidget(alert)

        alerts_layout.addStretch()
        scroll.setWidget(container)
        root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        mark_read = QPushButton("✓  Mark All as Read")
        mark_read.clicked.connect(self.acknowledge_requested.emit)
        mute_button = QPushButton()

        def toggle_mute() -> None:
            nonlocal sound_muted
            sound_muted = not sound_muted
            mute_button.setText("🔇  Unmute" if sound_muted else "🔊  Mute")
            self.mute_changed.emit(sound_muted)

        mute_button.setText("🔇  Unmute" if sound_muted else "🔊  Mute")
        mute_button.clicked.connect(toggle_mute)
        details = QPushButton("View Details")
        details.setObjectName("primaryButton")
        details.clicked.connect(self.view_details_requested.emit)
        close_button = QPushButton("OK")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(mark_read)
        buttons.addWidget(mute_button)
        buttons.addStretch()
        buttons.addWidget(details)
        buttons.addWidget(close_button)
        root.addLayout(buttons)

        self.setStyleSheet(
            "QDialog { background: #FFFFFF; color: #17324D; }"
            "QScrollArea, QScrollArea QWidget { background: #FFFFFF; }"
            "QLabel { color: #17324D; }"
            "QLabel#notificationTitle { font-size: 20px; font-weight: 700; "
            "color: #17324D; }"
            "QPushButton { padding: 8px 13px; border: 1px solid #CBD5E1; "
            "border-radius: 6px; background: #FFFFFF; color: #17324D; }"
            "QPushButton:hover { background: #F1F8F8; color: #17324D; }"
            "QPushButton#primaryButton { background: #168C8C; color: white; "
            "border: none; }"
            "QPushButton#primaryButton:hover { background: #107070; color: white; }"
            "QPushButton#dangerButton { background: #B91C1C; color: white; "
            "border: none; }"
            "QPushButton#dangerButton:hover { background: #991B1B; color: white; }"
            "QPushButton#secondaryButton { background: white; color: #17324D; "
            "border: 1px solid #CBD5E1; }"
        )

        # Keep the critical red warning effect inside this dialog only.
        self.warning_overlay = QFrame(self)
        self.warning_overlay.setObjectName("dialogWarningOverlay")
        self.warning_overlay.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )
        self.warning_overlay.setStyleSheet(
            "QFrame#dialogWarningOverlay { "
            "background: rgba(190, 25, 25, 30); "
            "border: 3px solid rgba(190, 25, 25, 150); "
            "border-radius: 9px; }"
        )
        self.warning_overlay.setGeometry(self.rect())
        self.warning_overlay.hide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.warning_overlay.setGeometry(self.rect())

    def set_warning_visible(self, visible: bool) -> None:
        self.warning_overlay.setGeometry(self.rect())
        if visible:
            self.warning_overlay.raise_()
            self.warning_overlay.show()
        else:
            self.warning_overlay.hide()


class MainWindow(QMainWindow):
    """Main application window shown after login."""

    def __init__(self, username: str, role: str, branch_id: int | None) -> None:
        super().__init__()
        self.username = username
        self.role = role
        self.branch_id = branch_id
        self.pages: dict[str, QWidget] = {}
        self.placeholder_pages: dict[str, QWidget] = {}
        self.page_scroll: QScrollArea | None = None
        self.notifications: list[dict] = []
        self.acknowledged_alert_ids: set[str] = set()
        self.notification_thread: QThread | None = None
        self.notification_loader: NotificationLoader | None = None
        self.sound_muted = False
        self.sound_timer = QTimer(self)
        self.sound_timer.setInterval(1800)
        self.sound_timer.timeout.connect(self._play_critical_sound)
        self.warning_flash_timer = QTimer(self)
        self.warning_flash_timer.setInterval(800)
        self.warning_flash_timer.timeout.connect(self._toggle_warning_flash)
        self.warning_flash_visible = False
        self.active_notification_dialog: NotificationDialog | None = None
        self.page_transition_animation: QPropertyAnimation | None = None
        self.nav_buttons: dict[str, QPushButton] = {}
        self.dashboard_labels: dict[str, QLabel] = {}
        self.dashboard_panels: dict[str, QVBoxLayout] = {}
        self.dashboard_charts: dict[str, InteractiveChart] = {}
        self.dashboard_donut = DashboardDonutChart()
        self.dashboard_map = QWebEngineView()
        self.dashboard_map.setMinimumHeight(225)
        self.dashboard_map.setMinimumWidth(160)
        self.dashboard_map.setHtml(self._empty_map_html(), QUrl("about:blank"))
        self.dashboard_branch_list: QVBoxLayout | None = None
        self.dashboard_thread: QThread | None = None
        self.dashboard_loader: DashboardLoader | None = None

        self.setWindowTitle(
            "Multi-Branch Pharmacy Warehouse and Decision Support System"
        )
        self.resize(1500, 900)
        self.setup_ui()
        QTimer.singleShot(500, self.refresh_notifications)
        self.notification_refresh_timer = QTimer(self)
        self.notification_refresh_timer.setInterval(30_000 if self.role == "Cashier" else 10_000)
        self.notification_refresh_timer.timeout.connect(self.refresh_notifications)
        self.notification_refresh_timer.start()

    def setup_ui(self) -> None:
        central_widget = QWidget()
        central_widget.setObjectName("appPage")
        self.setCentralWidget(central_widget)

        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        top_header = self.create_top_header()
        self.content_stack = QStackedWidget()
        self.page_scroll = QScrollArea()
        self.page_scroll.setObjectName("pageScroll")
        self.page_scroll.setWidgetResizable(True)
        self.page_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.page_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.page_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.page_scroll.setWidget(self.content_stack)

        root_layout.addWidget(top_header)
        root_layout.addWidget(self.page_scroll, 1)

        self.setStyleSheet(
            '''
            QMainWindow { background-color: #F5F8FB; }
            QWidget#appPage,
            QStackedWidget,
            QStackedWidget > QWidget,
            QScrollArea#pageScroll,
            QScrollArea#pageScroll > QWidget,
            QScrollArea#pageScroll QWidget#qt_scrollarea_viewport {
                background-color: #F5F8FB;
            }
            QFrame#topHeader {
                background-color: #FFFFFF;
                border-bottom: 1px solid #DCE5ED;
            }
            QPushButton#brandButton {
                color: #102F49; background: transparent; border: none;
                font-size: 18px; font-weight: 700; padding: 8px 16px;
            }
            QPushButton#brandButton:hover { color: #1769C2; }
            QToolButton#categoryButton {
                color: #17324D; background: transparent; border: none;
                padding: 10px 13px; font-size: 13px; font-weight: 600;
            }
            QToolButton#categoryButton:hover,
            QToolButton#categoryButton::menu-indicator:hover {
                color: #1769C2; background: #EEF5FF;
            }
            QMenu#categoryMenu {
                background: #FFFFFF; color: #17324D;
                border: 1px solid #DCE5ED; padding: 5px;
            }
            QMenu#categoryMenu::item {
                padding: 8px 22px 8px 12px; border-radius: 5px;
            }
            QMenu#categoryMenu::item:selected {
                color: #17324D; background: #EAF3FF;
            }
            QPushButton#headerAccount {
                color: #17324D; background: #F4F8FC;
                border: 1px solid #DCE5ED; border-radius: 17px;
                padding: 0; font-size: 18px; font-weight: 600;
            }
            QPushButton#headerAccount:hover { background: #EAF3FF; }
            QFrame#sidebar { background-color: #102F49; }
            QPushButton#notificationButton {
                background: #fff4df; color: #17324D;
                border: 1px solid #f0bf69; border-radius: 14px;
                padding: 0; font-size: 12px; font-weight: 600;
            }
            QPushButton#notificationButton:hover { background: #ffe8bd; }
            QScrollArea#menuScroll {
                background: transparent; border: none;
            }
            QScrollArea#menuScroll QWidget {
                background: transparent;
            }
            QScrollArea#pageScroll {
                background: #F5F8FB;
                border: none;
            }
            QLabel#systemName {
                color: white; font-size: 17px; font-weight: bold;
                padding: 16px 10px 20px 10px;
            }
            QLabel#userLabel {
                color: #D9EEF0; font-size: 11px;
                padding: 3px 10px 12px 10px;
            }
            QPushButton#sidebarButton {
                color: white;
                text-align: left;
                padding: 10px 16px;
                border: none;
                font-family: "Segoe UI", sans-serif;
                font-size: 13px;
                font-weight: 500;
            }
            QPushButton#sidebarButton:hover { background-color: #168C8C; }
            QPushButton#sidebarButton[active="true"] {
                background-color: #1769C2;
                border-radius: 7px;
                font-weight: 700;
            }
            QToolButton#accountButton {
                color: white; text-align: left; padding: 10px 14px;
                border: none; font-size: 12px;
            }
            QToolButton#accountButton:hover { background-color: #168C8C; }
            QMenu#accountMenu {
                background: white; color: #17324D;
                border: 1px solid #C9D5DF;
            }
            QMenu#accountMenu QWidget { background: white; color: #17324D; }
            QLabel#accountName { color: #17324D; font-weight: 700; }
            QLabel#accountDetail { color: #64748B; }
            QPushButton#accountLogout {
                background: white; color: #17324D;
                border: 1px solid #C9D5DF; border-radius: 6px; padding: 6px;
            }
            QLabel#pageTitle {
                color: #17324D; font-size: 28px; font-weight: bold;
            }
            QFrame#statCard {
                background-color: white; border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QLabel#statTitle { color: #64748B; font-size: 14px; }
            QLabel#statValue {
                color: #17324D; font-size: 25px; font-weight: bold;
            }
            QFrame#dashboardStat, QFrame#dashboardPanel {
                background: #FFFFFF; border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#dashboardStat:hover, QFrame#dashboardPanel:hover {
                border-color: #C7D8EA;
            }
            QLabel#dashboardPanelTitle {
                color: #17324D; font-size: 14px; font-weight: 700;
            }
            QLabel#dashboardMuted { color: #64748B; font-size: 11px; }
            QLabel#dashboardMetric {
                color: #17324D; font-size: 21px; font-weight: 700;
            }
            QLabel#dashboardPositive {
                color: #168C49; font-size: 11px; font-weight: 700;
            }
            QLabel#dashboardCardCaption {
                color: #64748B; font-size: 11px; font-weight: 500;
            }
            QProgressBar#dashboardBar {
                background: #EAF0F5; border: none; border-radius: 4px;
                height: 8px; text-align: right;
            }
            QProgressBar#dashboardBar::chunk {
                background: #2D82E8; border-radius: 4px;
            }
            '''
        )

        # Open the dashboard first for every signed-in role.
        self.show_page("Dashboard")

    @staticmethod
    def _notification_id(kind: str, row: dict) -> str:
        return "|".join(
            str(value)
            for value in (
                kind,
                row.get("source", "branch"),
                row.get("branch_id", 0),
                row.get("medicine_id", 0),
                row.get("batch_number", ""),
            )
        )

    def _build_notifications(self, result: dict) -> list[dict]:
        notifications: list[dict] = []
        styles = {
            "critical": ("#fde8e7", "#e28b86", "🔴"),
            "warning": ("#fff4df", "#f0bf69", "🟠"),
        }

        for row in result.get("alerts", []):
            kind = row.get("alert", "Stock Alert")
            critical = kind == "Out of Stock"
            level = "critical" if critical else "warning"
            background, border, icon = styles[level]
            quantity = row.get("quantity", 0)
            minimum = row.get("minimum_stock", 0)
            message = (
                f"{icon} {kind}: {row.get('medicine_name', 'Medicine')} at "
                f"{row.get('branch', 'Branch')} — current {quantity}, minimum {minimum}."
            )
            notifications.append(
                {
                    "id": self._notification_id(kind, row),
                    "kind": kind,
                    "location": row.get("branch", "Branch"),
                    "icon": icon,
                    "critical": critical,
                    "message": message,
                    "background": background,
                    "border": border,
                }
            )

        for row in result.get("expiry", []):
            kind = row.get("status", "Expiry Alert")
            critical = kind == "Expired"
            level = "critical" if critical else "warning"
            background, border, icon = styles[level]
            expiry = row.get("expiry_date")
            expiry_text = expiry.strftime("%Y-%m-%d") if expiry else "Unknown"
            message = (
                f"{icon} {kind}: {row.get('medicine_name', 'Medicine')} "
                f"batch {row.get('batch_number', '-')} at "
                f"{row.get('location', 'Unknown location')} — expiry {expiry_text}."
            )
            notifications.append(
                {
                    "id": self._notification_id(kind, row),
                    "kind": kind,
                    "location": row.get("location", "Unknown location"),
                    "icon": icon,
                    "critical": critical,
                    "message": message,
                    "background": background,
                    "border": border,
                }
            )

        # Restock Needed is also a DSS issue and must be represented in
        # the Manager notification count. It is kept as its own DSS action
        # item because the Inventory Decision Support page exposes it as a
        # separate recommendation category.
        if self.role == "Manager":
            for row in result.get("restock_needed", []):
                kind = "Restock Needed"
                background, border, icon = "#eaf3ff", "#8bb8e8", "🛒"
                quantity = row.get("quantity", row.get("current_quantity", 0))
                minimum = row.get(
                    "minimum_stock",
                    row.get("recommended_quantity", 0),
                )
                message = (
                    f"{icon} {kind}: "
                    f"{row.get('medicine_name', 'Medicine')} at "
                    f"{row.get('branch', row.get('location', 'Branch'))} "
                    f"— current {quantity}, minimum {minimum}."
                )
                notifications.append(
                    {
                        "id": self._notification_id(kind, row),
                        "kind": kind,
                        "location": row.get(
                            "branch",
                            row.get("location", "Branch"),
                        ),
                        "icon": icon,
                        "critical": False,
                        "message": message,
                        "background": background,
                        "border": border,
                        "medicine_id": row.get("medicine_id"),
                        "batch_number": row.get("batch_number", ""),
                    }
                )
        if self.role == "Cashier":
            for row in result.get("transfers", []):
                transfer_date = row.get("transfer_date")
                if isinstance(transfer_date, datetime):
                    date_text = transfer_date.astimezone().strftime(
                        "%Y-%m-%d %H:%M"
                    )
                else:
                    date_text = str(transfer_date or "")

                kind = "Stock Transfer"
                message = (
                    f"📦 New Stock Transfer: "
                    f"{row.get('medicine_name', 'Medicine')} "
                    f"× {row.get('quantity', 0)} — "
                    f"batch {row.get('batch_number', '-')} "
                    f"(Transfer {row.get('transfer_no', '-')}, {date_text})."
                )

                notifications.append({
                    "id": self._notification_id(kind, row),
                    "kind": kind,
                    "location": "Your Branch",
                    "icon": "📦",
                    "critical": False,
                    "message": message,
                    "background": "#e9f7f7",
                    "border": "#8ac9c9",
                    "actionable": True,
                    "transfer_id": row.get("transfer_id"),
                    "transfer_no": row.get("transfer_no", ""),
                    "transfer_item_id": row.get("transfer_item_id"),
                    "transfer_date": row.get("transfer_date"),
                    "medicine_id": row.get("medicine_id"),
                    "medicine_name": row.get("medicine_name", ""),
                    "batch_number": row.get("batch_number", ""),
                    "quantity": row.get("quantity", 0),
                })

        notifications.sort(key=lambda item: (not item["critical"], item["message"]))
        return notifications

    def refresh_notifications(self) -> None:
        if self.notification_thread is not None:
            return

        self.notification_thread = QThread(self)
        self.notification_loader = NotificationLoader(
            self.role, self.branch_id
        )
        self.notification_loader.moveToThread(self.notification_thread)
        self.notification_thread.started.connect(self.notification_loader.run)
        self.notification_loader.finished.connect(self._notifications_loaded)
        self.notification_loader.failed.connect(self._notifications_failed)
        self.notification_loader.finished.connect(self.notification_thread.quit)
        self.notification_loader.failed.connect(self.notification_thread.quit)
        self.notification_thread.finished.connect(self._notification_thread_done)
        self.notification_thread.start()

    def _notifications_loaded(self, result: dict) -> None:
        built_notifications = self._build_notifications(result)

        # The badge represents CURRENT unresolved DSS issues, not unread
        # messages. Reading or marking a notification as read must never
        # remove an unresolved inventory problem from the count.
        self.notifications = built_notifications
        self.notification_button.setText(
            f"🔔 {len(self.notifications)}"
        )

    def _notifications_failed(self, error: str) -> None:
        print(f"Notification refresh error: {error}")

    def _notification_thread_done(self) -> None:
        if self.notification_loader is not None:
            self.notification_loader.deleteLater()
        if self.notification_thread is not None:
            self.notification_thread.deleteLater()
        self.notification_loader = None
        self.notification_thread = None

    @staticmethod
    def _play_critical_sound() -> None:
        """Play the Windows critical-alert sound, with a Qt fallback."""
        try:
            import winsound

            winsound.MessageBeep(winsound.MB_ICONHAND)
        except (ImportError, RuntimeError):
            QApplication.beep()

    def _update_badge(self) -> None:
        self.notification_button.setText(f"🔔 {len(self.notifications)}")

    def _toggle_warning_flash(self) -> None:
        self.warning_flash_visible = not self.warning_flash_visible
        if self.active_notification_dialog is not None:
            self.active_notification_dialog.set_warning_visible(
                self.warning_flash_visible
            )

    def _start_alert_effect(self) -> None:
        """Start the critical sound and pulse the notification dialog."""
        self.warning_flash_visible = False
        self._toggle_warning_flash()
        self.warning_flash_timer.start()
        if not self.sound_muted:
            self._play_critical_sound()
            self.sound_timer.start()

    def set_sound_muted(self, muted: bool) -> None:
        """Mute or restore critical-alert audio without hiding the warning."""
        self.sound_muted = muted
        if muted:
            self.sound_timer.stop()
        elif self.warning_flash_timer.isActive():
            self._play_critical_sound()
            self.sound_timer.start()

    def _stop_alert_effect(self) -> None:
        """Stop every visual and audio part of the critical alert."""
        self.sound_timer.stop()
        self.warning_flash_timer.stop()
        self.warning_flash_visible = False
        if self.active_notification_dialog is not None:
            self.active_notification_dialog.set_warning_visible(False)

    def acknowledge_all_notifications(self) -> None:
        # "Mark All as Read" means the manager has seen the notifications.
        # It must NOT hide unresolved DSS issues or change the badge count.
        self._stop_alert_effect()
        self.acknowledged_alert_ids.update(
            item["id"] for item in self.notifications
        )
        self._update_badge()

    def open_notification_dialog(self) -> None:
        self._stop_alert_effect()
        critical_ids = {
            item["id"] for item in self.notifications if item["critical"]
        }
        dialog = NotificationDialog(
            self.notifications,
            sound_muted=self.sound_muted,
            parent=self,
        )
        self.active_notification_dialog = dialog
        dialog.mute_changed.connect(self.set_sound_muted)
        dialog.acknowledge_requested.connect(
            self.acknowledge_all_notifications
        )
        dialog.view_details_requested.connect(dialog.accept)
        if self.role == "Manager":
            dialog.view_details_requested.connect(
                lambda: self.show_page("Inventory Decision Support")
            )
        else:
            dialog.view_details_requested.connect(
                self._open_first_transfer_notification
            )
        dialog.view_transfer_requested.connect(
            self._open_transfer_notification
        )
        dialog.accept_transfer_requested.connect(
            self._accept_transfer_notification
        )
        dialog.reject_transfer_requested.connect(
            self._reject_transfer_notification
        )
        if critical_ids:
            self._start_alert_effect()
        dialog.exec()
        self._stop_alert_effect()
        self.active_notification_dialog = None

        # Merely viewing the dialog does not resolve an inventory issue.
        # Expired/Out-of-Stock/etc. remain in the badge until the underlying
        # DSS condition is actually resolved.
        self._update_badge()

    def _remove_transfer_notification(
        self,
        transfer_id: int,
        transfer_item_id: int | None = None,
    ) -> None:
        if transfer_item_id:
            self.notifications = [
                item
                for item in self.notifications
                if not (
                    int(item.get("transfer_id", 0)) == int(transfer_id)
                    and int(item.get("transfer_item_id", 0)) == int(transfer_item_id)
                )
            ]
        else:
            self.notifications = [
                item
                for item in self.notifications
                if int(item.get("transfer_id", 0)) != int(transfer_id)
            ]
        self._update_badge()

    def _accept_transfer_notification(self, notification: dict) -> None:
        transfer_id = int(notification.get("transfer_id") or 0)
        if transfer_id <= 0:
            QMessageBox.warning(self, "Stock Transfer", "Invalid transfer ID.")
            return

        confirmation = QMessageBox.question(
            self,
            "Accept Stock Transfer",
            (
                f"Accept transfer {notification.get('transfer_no', '-')}"
                " and add the stock to this branch?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return

        transfer_item_id = int(notification.get("transfer_item_id") or 0)

        success, message = receive_stock_transfer_item(
            transfer_id,
            transfer_item_id,
        )
        if not success:
            QMessageBox.critical(self, "Transfer Failed", message)
            self.refresh_notifications()
            return

        self._remove_transfer_notification(
            transfer_id,
            int(notification.get("transfer_item_id") or 0),
        )

        # Close the notification dialog only after the transfer is accepted.
        if self.active_notification_dialog is not None:
            self.active_notification_dialog.accept()
            self.active_notification_dialog = None

        # Show Branch Inventory immediately and focus the exact medicine/batch
        # that was just accepted. This avoids a second full inventory refresh.
        if self.role == "Cashier":
            branch_inventory_page = self.pages.get("Branch Inventory")

            if branch_inventory_page is None:
                branch_inventory_page = self.get_or_create_page(
                    "Branch Inventory"
                )

            self._show_page_widget(branch_inventory_page)

            focus_medicine = getattr(
                branch_inventory_page,
                "focus_medicine",
                None,
            )

            if callable(focus_medicine):
                focus_medicine(
                    medicine_id=notification.get("medicine_id"),
                    medicine_name=notification.get("medicine_name", ""),
                    batch_number=notification.get("batch_number", ""),
                )
            else:
                refresh_inventory = getattr(
                    branch_inventory_page,
                    "refresh_inventory",
                    None,
                )
                if callable(refresh_inventory):
                    refresh_inventory()

        # Update the badge immediately. The accepted notification was already
        # removed above, so a full database notification reload is unnecessary.
        self._update_badge()

        # Keep the confirmation lightweight so the newly accepted medicine
        # becomes visible immediately instead of waiting behind a modal dialog.
        if message:
            print(f"Transfer accepted: {message}")

    def _reject_transfer_notification(self, notification: dict) -> None:
        transfer_id = int(notification.get("transfer_id") or 0)
        if transfer_id <= 0:
            QMessageBox.warning(self, "Stock Transfer", "Invalid transfer ID.")
            return

        confirmation = QMessageBox.question(
            self,
            "Reject Stock Transfer",
            (
                f"Reject transfer {notification.get('transfer_no', '-')}"
                " and return the reserved stock to the warehouse?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return

        transfer_item_id = int(notification.get("transfer_item_id") or 0)
        success, message = reject_stock_transfer_item(
            transfer_id,
            transfer_item_id,
        )
        if not success:
            QMessageBox.critical(self, "Transfer Failed", message)
            self.refresh_notifications()
            return

        self._remove_transfer_notification(
            transfer_id,
            int(notification.get("transfer_item_id") or 0),
        )
        QMessageBox.information(self, "Transfer Rejected", message)
        self.refresh_notifications()

    def _open_first_transfer_notification(self) -> None:
        transfer = next(
            (item for item in self.notifications if item.get("kind") == "Stock Transfer"),
            None,
        )
        if transfer is not None:
            self._open_transfer_notification(transfer)

    def _open_transfer_notification(self, notification: dict) -> None:
        """View transfer details only. Do not add/open the stock in inventory."""
        transfer_date = notification.get("transfer_date")
        if isinstance(transfer_date, datetime):
            date_text = transfer_date.astimezone().strftime("%Y-%m-%d %H:%M")
        else:
            date_text = str(transfer_date or "-")

        details = (
            "Stock Transfer Details\n\n"
            f"Transfer No: {notification.get('transfer_no', '-')}\n"
            f"Medicine: {notification.get('medicine_name', 'Medicine')}\n"
            f"Batch: {notification.get('batch_number', '-')}\n"
            f"Quantity: {notification.get('quantity', 0)}\n"
            f"Transfer Date: {date_text}\n"
            "Status: PENDING\n\n"
            "The stock will NOT appear in Branch Inventory until "
            "you click Accept."
        )
        QMessageBox.information(self, "Stock Transfer", details)

    def create_top_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("topHeader")
        header.setMinimumHeight(64)

        layout = QHBoxLayout(header)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(4)

        brand_button = QPushButton("Pharmacy DSS")
        brand_button.setObjectName("brandButton")
        brand_button.setCursor(Qt.CursorShape.PointingHandCursor)
        brand_button.setToolTip("Return to Dashboard")
        brand_button.clicked.connect(lambda: self.show_page("Dashboard"))
        layout.addWidget(brand_button)

        category_groups = {
            "Warehouse": [
                ("Medicines", "Medicines"),
                ("Warehouse Inventory", "Warehouse"),
                ("Inventory", "Inventory"),
                ("Suppliers", "Suppliers"),
                ("Receipt History", "Receipt History"),
                ("Sales Records", "Sales Records"),
            ],
            "Branch": [
                ("Branches", "Branches"),
                ("Branch Inventory", "Branch Inventory"),
                ("Stock Transfer", "Stock Transfer"),
                ("Sales", "Sales"),
                ("Reports", "Reports"),
            ],
            "Analysis": [
                ("Analysis", "Sale Analysis"),
            ],
            "Inventory Decision Support": [
                ("Decision Support", "Inventory Decision Support"),
            ],
            "User Management": [
                ("Users and Roles", "User Management"),
            ],
        }

        for category, items in category_groups.items():
            category_button = QToolButton()
            category_button.setObjectName("categoryButton")
            category_button.setText(category)
            category_button.setCursor(Qt.CursorShape.PointingHandCursor)
            category_button.setPopupMode(
                QToolButton.ToolButtonPopupMode.InstantPopup
            )
            category_menu = QMenu(category_button)
            category_menu.setObjectName("categoryMenu")
            for label, page_name in items:
                if not self._can_open_page(page_name):
                    continue
                action = category_menu.addAction(label)
                action.triggered.connect(
                    lambda checked=False, name=page_name: self.show_page(name)
                )
            category_button.setMenu(category_menu)
            layout.addWidget(category_button)

        layout.addStretch(1)

        self.notification_button = QPushButton("🔔 0")
        self.notification_button.setObjectName("notificationButton")
        self.notification_button.setFixedSize(78, 34)
        self.notification_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notification_button.setToolTip("Open notifications")
        self.notification_button.clicked.connect(self.open_notification_dialog)
        layout.addWidget(self.notification_button)

        account_button = QPushButton("👤")
        account_button.setObjectName("headerAccount")
        account_button.setFixedSize(36, 36)
        account_button.setCursor(Qt.CursorShape.PointingHandCursor)
        account_button.setToolTip("Open account information")
        account_button.clicked.connect(
            lambda: self.create_account_menu(account_button).exec(
                account_button.mapToGlobal(account_button.rect().bottomLeft())
            )
        )
        layout.addWidget(account_button)
        return header

    def _can_open_page(self, page_name: str) -> bool:
        if self.role == "Cashier":
            return page_name in {
                "Branch Inventory", "Sales", "Sales Records",
            }
        return True

    def create_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(245)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(1)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 7, 12, 2)
        header_layout.setSpacing(8)

        system_name = QLabel("Pharmacy DSS")
        system_name.setObjectName("systemName")
        system_name.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(system_name, 1)

        if self.role in {"Manager", "Cashier"}:
            self.notification_button = QPushButton("🔔 0")
            self.notification_button.setObjectName("notificationButton")
            self.notification_button.setFixedSize(78, 30)
            self.notification_button.setToolTip("Open inventory notifications")
            self.notification_button.clicked.connect(
                self.open_notification_dialog
            )
            header_layout.addWidget(self.notification_button)

        layout.addWidget(header)

        menu_items = [
            "Medicines", "Suppliers", "Warehouse",
            "Inventory", "Receipt History", "Branches",
            "Stock Transfer", "Branch Inventory", "Sales",
            "Sales Records", "Reports",
            "Sale Analysis", "Inventory Decision Support",
            "User Management",
        ]

        menu_icons = {
            "Medicines": "💊",
            "Suppliers": "🚚",
            "Warehouse": "🏭",
            "Inventory": "📦",
            "Receipt History": "🧾",
            "Branches": "🏢",
            "Stock Transfer": "🔄",
            "Branch Inventory": "🏪",
            "Sales": "🛒",
            "Sales Records": "📋",
            "Reports": "📑",
            "Sale Analysis": "📊",
            "Inventory Decision Support": "🧠",
            "User Management": "👥",
        }

        cashier_allowed = {
            "Branch Inventory", "Sales", "Sales Records",
        }

        menu_container = QWidget()
        menu_layout = QVBoxLayout(menu_container)
        menu_layout.setContentsMargins(8, 0, 8, 0)
        menu_layout.setSpacing(1)

        dashboard_button = QPushButton("⌂  Dashboard")
        dashboard_button.setObjectName("sidebarButton")
        dashboard_button.setFixedHeight(40)
        dashboard_button.clicked.connect(
            lambda: self.show_page("Dashboard")
        )
        self.nav_buttons["Dashboard"] = dashboard_button
        menu_layout.addWidget(dashboard_button)

        for item in menu_items:
            if self.role == "Cashier" and item not in cashier_allowed:
                continue
            if self.role == "Manager" and item == "Sales":
                continue

            button = QPushButton(f"{menu_icons[item]}  {item}")
            button.setObjectName("sidebarButton")
            button.setFixedHeight(40)
            button.clicked.connect(
                lambda checked=False, name=item: self.show_page(name)
            )
            self.nav_buttons[item] = button
            menu_layout.addWidget(button)

        menu_layout.addStretch()

        menu_scroll = QScrollArea()
        menu_scroll.setObjectName("menuScroll")
        menu_scroll.setWidgetResizable(True)
        menu_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        menu_scroll.setWidget(menu_container)
        layout.addWidget(menu_scroll, 1)

        account_button = QToolButton()
        account_button.setObjectName("accountButton")
        account_button.setText(
            f"●  {self.username}\n    Role: {self.role}"
        )
        account_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        account_button.setMenu(self.create_account_menu(account_button))
        layout.addWidget(account_button)

        return sidebar

    def create_account_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.setObjectName("accountMenu")
        menu.setFixedWidth(260)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(14, 12, 14, 12)
        content_layout.setSpacing(7)

        name = QLabel(self.username)
        name.setObjectName("accountName")
        role = QLabel(f"Role: {self.role}")
        role.setObjectName("accountDetail")
        content_layout.addWidget(name)
        content_layout.addWidget(role)

        logout_button = QPushButton("🚪  Logout")
        logout_button.setObjectName("accountLogout")
        logout_button.clicked.connect(self.logout)
        content_layout.addWidget(logout_button)

        action = QWidgetAction(menu)
        action.setDefaultWidget(content)
        menu.addAction(action)
        return menu

    def create_dashboard_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(12)

        page_title = QLabel("Dashboard")
        page_title.setObjectName("pageTitle")
        layout.addWidget(page_title)

        welcome = QLabel(
            f"Welcome back, {self.role}! Here's what's happening in your pharmacy network."
        )
        welcome.setObjectName("dashboardMuted")
        layout.addWidget(welcome)

        card_layout = QHBoxLayout()
        card_layout.setSpacing(10)

        for title, value, icon, icon_background in [
            ("TOTAL SALES", "MMK 0.00", "$", "#DDEEFF"),
            ("TOTAL ITEMS SOLD", "0", "🛍", "#DDF4E4"),
            ("TOTAL INVOICES", "0", "🧾", "#E9E0FF"),
            ("TOTAL BRANCHES", "0", "🏢", "#FFEBD7"),
        ]:
            card_layout.addWidget(
                self.create_dashboard_stat(
                    title, value, icon, icon_background
                )
            )

        layout.addLayout(card_layout)

        upper = QHBoxLayout()
        upper.setSpacing(10)
        upper.addWidget(
            self.create_dashboard_panel(
                "Sales Trend",
                ["No sales trend data available yet.", "May 14     May 15     May 16     May 17     May 18     May 19     May 20"],
            ),
            3,
        )
        upper.addWidget(
            self.create_dashboard_panel(
                "Sales by Category",
                ["Pain Relief                         32%", "Antibiotics                         25%", "Digestive Health                  15%", "Vitamins                             10%", "Respiratory                         8%"],
            ),
            2,
        )
        layout.addLayout(upper)

        lower = QHBoxLayout()
        lower.setSpacing(10)
        lower.addWidget(
            self.create_dashboard_panel(
                "Top 5 Best Selling Medicines",
                ["1   No sales recorded", "2   No sales recorded", "3   No sales recorded", "4   No sales recorded", "5   No sales recorded"],
                bars=True,
            ),
            1,
        )
        lower.addWidget(
            self.create_dashboard_panel(
                "Low Stock Alert",
                ["No low-stock alerts", "Inventory levels are currently healthy."],
            ),
            1,
        )
        lower.addWidget(
            self.create_dashboard_panel(
                "Branch Performance",
                ["No branch sales recorded", "Branch reports will appear here."],
            ),
            1,
        )
        layout.addLayout(lower)
        layout.addStretch()
        return page

    def create_dashboard_stat(
        self,
        title: str,
        value: str,
        icon: str,
        icon_background: str,
    ) -> QFrame:
        card = QFrame()
        card.setObjectName("dashboardStat")
        card.setMinimumHeight(104)
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        icon_label = QLabel(icon)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label.setFixedSize(48, 48)
        icon_label.setStyleSheet(
            f"background: {icon_background}; color: #1769C2; "
            "border-radius: 24px; font-size: 22px; font-weight: 700;"
        )
        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("dashboardMuted")
        value_label = QLabel(value)
        value_label.setObjectName("dashboardMetric")
        self.dashboard_labels[title] = value_label
        change = QLabel("+0.0%   vs last week")
        change.setObjectName("dashboardPositive")
        text_layout.addWidget(title_label)
        text_layout.addWidget(value_label)
        text_layout.addWidget(change)
        card_layout.addWidget(icon_label)
        card_layout.addLayout(text_layout, 1)
        return card

    def create_dashboard_panel(
        self,
        title: str,
        rows: list[str],
        bars: bool = False,
    ) -> QFrame:
        panel = QFrame()
        panel.setObjectName("dashboardPanel")
        panel.setMinimumHeight(
            290 if title == "Branch Performance"
            else 235 if title in {
                "Sales Trend",
                "Sales by Category",
                "Top 5 Best Selling Medicines",
            }
            else 235
        )
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(15, 14, 15, 14)
        panel_layout.setSpacing(8)
        title_label = QLabel(title)
        title_label.setObjectName("dashboardPanelTitle")
        panel_layout.addWidget(title_label)
        body_layout = QVBoxLayout()
        body_layout.setSpacing(8)
        self.dashboard_panels[title] = body_layout
        panel_layout.addLayout(body_layout)
        if title == "Sales Trend":
            chart = InteractiveChart(title="", mode="line")
            self.dashboard_charts[title] = chart
            body_layout.addWidget(chart)
            panel_layout.addStretch()
            return panel
        if title == "Sales by Category":
            body_layout.addWidget(self.dashboard_donut)
            panel_layout.addStretch()
            return panel
        if title == "Top 5 Best Selling Medicines":
            chart = InteractiveChart(title="", mode="horizontal")
            self.dashboard_charts[title] = chart
            body_layout.addWidget(chart)
            panel_layout.addStretch()
            return panel
        if title == "Branch Performance":
            branch_h = QHBoxLayout()
            branch_h.setSpacing(6)
            branch_h.addWidget(self.dashboard_map, 2)

            right_container = QWidget()
            right_layout = QVBoxLayout(right_container)
            right_layout.setContentsMargins(4, 0, 4, 0)
            right_layout.setSpacing(4)
            self.dashboard_branch_list = right_layout

            placeholder = QLabel("Loading branch data…")
            placeholder.setObjectName("dashboardMuted")
            right_layout.addWidget(placeholder)
            right_layout.addStretch()

            view_report = QPushButton("View full report")
            view_report.setCursor(Qt.CursorShape.PointingHandCursor)
            view_report.setStyleSheet(
                "color: #1769C2; background: transparent; border: none; "
                "font-size: 11px; font-weight: 600; padding: 2px 0;"
            )
            view_report.clicked.connect(lambda: self.show_page("Reports"))
            right_layout.addWidget(
                view_report, 0, Qt.AlignmentFlag.AlignRight
            )

            branch_h.addWidget(right_container, 3)
            body_layout.addLayout(branch_h)
            panel_layout.addStretch()
            return panel
        for index, row_text in enumerate(rows):
            row = QLabel(row_text)
            row.setObjectName("dashboardMuted")
            row.setWordWrap(True)
            body_layout.addWidget(row)
            if bars:
                bar = QProgressBar()
                bar.setObjectName("dashboardBar")
                bar.setRange(0, 100)
                bar.setValue(max(15, 100 - index * 18))
                bar.setTextVisible(False)
                body_layout.addWidget(bar)
        panel_layout.addStretch()
        return panel

    @staticmethod
    def _clear_dashboard_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    @staticmethod
    def _add_dashboard_row(
        layout: QVBoxLayout,
        text: str,
        progress: int | None = None,
    ) -> None:
        label = QLabel(text)
        label.setObjectName("dashboardMuted")
        label.setWordWrap(True)
        layout.addWidget(label)
        if progress is not None:
            bar = QProgressBar()
            bar.setObjectName("dashboardBar")
            bar.setRange(0, 100)
            bar.setValue(progress)
            bar.setTextVisible(False)
            layout.addWidget(bar)

    @staticmethod
    def _empty_map_html() -> str:
        return (
            "<html><body style='margin:0;background:#f6fbf7;display:flex;"
            "align-items:center;justify-content:center;font-family:Segoe UI;"
            "color:#4A9E5A'><div>Myanmar branch map is loading...</div></body></html>"
        )

    def _update_dashboard_map(self, branch_sales: list[dict]) -> None:
        """Render branch performance as an interactive HTML map."""
        try:
            from html import escape

            import folium

            city_points = {
                "yangon": (16.8409, 96.1735), "mandalay": (21.9588, 96.0891),
                "naypyidaw": (19.7633, 96.0785), "nay pyi taw": (19.7633, 96.0785),
                "mawlamyine": (16.4905, 97.6283), "bago": (17.3368, 96.4797),
                "taunggyi": (20.7892, 97.0378), "pathein": (16.7792, 94.7321),
                "myitkyina": (25.3833, 97.4000), "sittwe": (20.1500, 92.9000),
                "myeik": (12.4333, 98.6000),
            }
            branch_map = folium.Map(
                location=[19.5, 96.5],
                zoom_start=5,
                min_zoom=4,
                max_zoom=10,
                tiles="CartoDB positron",
                control_scale=True,
            )
            max_revenue = max(
                (float(branch.get("revenue", 0) or 0) for branch in branch_sales),
                default=0,
            )
            marker_points = []
            for index, branch in enumerate(branch_sales):
                name = str(branch.get("branch_name", "Branch"))
                point = next(
                    (coords for city, coords in city_points.items() if city in name.lower()),
                    (18.0 + (index % 4) * 1.2, 95.0 + (index % 3) * 1.3),
                )
                revenue = float(branch.get("revenue", 0) or 0)
                radius = 7 + (revenue / max_revenue * 10 if max_revenue else 0)
                marker_points.append(point)
                popup = folium.Popup(
                    f"<strong>{escape(name)}</strong><br>"
                    f"Sales: MMK {revenue:,.2f}<br>"
                    f"Invoices: {int(branch.get('invoices', 0) or 0):,}",
                    max_width=260,
                )
                folium.CircleMarker(
                    point,
                    radius=radius,
                    tooltip=f"{name} - MMK {revenue:,.2f}",
                    popup=popup,
                    color="#1769C2",
                    weight=2,
                    fill=True,
                    fill_color="#42B866",
                    fill_opacity=0.82,
                ).add_to(branch_map)
            if marker_points:
                branch_map.fit_bounds(marker_points, padding=(18, 18))
            self.dashboard_map.setHtml(branch_map.get_root().render(), QUrl("about:blank"))
        except Exception as error:
            print(f"Dashboard map error: {error}")

    def refresh_dashboard_data(self) -> None:
        """Start a background refresh without blocking dashboard navigation."""
        if self.dashboard_thread is not None:
            return

        self.dashboard_thread = QThread(self)
        self.dashboard_loader = DashboardLoader(
            self.branch_id if self.role == "Cashier" else None
        )
        self.dashboard_loader.moveToThread(self.dashboard_thread)
        self.dashboard_thread.started.connect(self.dashboard_loader.run)
        self.dashboard_loader.finished.connect(self._apply_dashboard_data)
        self.dashboard_loader.failed.connect(self._dashboard_load_failed)
        self.dashboard_loader.finished.connect(self.dashboard_thread.quit)
        self.dashboard_loader.failed.connect(self.dashboard_thread.quit)
        self.dashboard_thread.finished.connect(self._dashboard_thread_done)
        self.dashboard_thread.start()

    def _dashboard_load_failed(self, error: str) -> None:
        print(f"Dashboard refresh error: {error}")

    def _dashboard_thread_done(self) -> None:
        if self.dashboard_loader is not None:
            self.dashboard_loader.deleteLater()
        if self.dashboard_thread is not None:
            self.dashboard_thread.deleteLater()
        self.dashboard_loader = None
        self.dashboard_thread = None

    def _apply_dashboard_data(self, data: dict) -> None:
        """Apply worker results on the UI thread."""
        try:
            overview = data.get("overview", {})
            inventory = data.get("inventory", {})
            branches = data.get("branches", [])

            self.dashboard_labels["TOTAL SALES"].setText(
                f"MMK {overview.get('total_revenue', 0):,.2f}"
            )
            self.dashboard_labels["TOTAL ITEMS SOLD"].setText(
                f"{overview.get('units_sold', 0):,}"
            )
            self.dashboard_labels["TOTAL INVOICES"].setText(
                f"{overview.get('total_invoices', 0):,}"
            )
            self.dashboard_labels["TOTAL BRANCHES"].setText(f"{len(branches):,}")

            daily_sales = overview.get("daily_sales", [])
            self.dashboard_charts["Sales Trend"].set_data(
                [item.get("date", "-") for item in daily_sales[-7:]],
                [item.get("revenue", 0) for item in daily_sales[-7:]],
                prefix="MMK ",
            )

            categories = overview.get("category_sales", [])
            total_revenue = sum(item.get("revenue", 0) for item in categories) or 1
            self.dashboard_donut.set_data(
                [item.get("category_name", "Uncategorized") for item in categories[:6]],
                [round(item.get("revenue", 0) / total_revenue * 100) for item in categories[:6]],
            )

            top_medicines = overview.get("top_medicines", [])
            self.dashboard_charts["Top 5 Best Selling Medicines"].set_data(
                [item.get("medicine_name", "Medicine") for item in top_medicines[:5]],
                [item.get("quantity", 0) for item in top_medicines[:5]],
                suffix=" units",
                hover_details=[
                    [
                        f"Revenue: MMK {item.get('revenue', 0):,.2f}",
                        f"Invoices: {item.get('invoice_count', 0):,}",
                    ]
                    for item in top_medicines[:5]
                ],
            )
            low_stock = self.dashboard_panels["Low Stock Alert"]
            self._clear_dashboard_layout(low_stock)
            low_count = inventory.get("low_stock", 0)
            low_stock_items = inventory.get("low_stock_items", [])
            near_count = inventory.get("near_expiry", 0)
            expired_count = inventory.get("expired", 0)
            alert = QFrame()
            alert.setStyleSheet(
                "QFrame { background: #FFFDFD; border: 1px solid #F1A4A0; "
                "border-radius: 7px; padding: 7px; }"
            )
            alert_layout = QVBoxLayout(alert)
            alert_layout.setContentsMargins(8, 5, 8, 5)
            alert_layout.setSpacing(2)
            alert_title = QLabel("Low Stock Alert")
            alert_title.setStyleSheet("color: #9F2925; font-weight: 700;")
            alert_layout.addWidget(alert_title)
            if low_stock_items:
                for item in low_stock_items[:4]:
                    medicine_name = item.get("medicine_name", "Medicine")
                    quantity = item.get("quantity", 0)
                    minimum = item.get("minimum_stock", 0)
                    detail = QLabel(
                        f"{medicine_name}: {quantity:,} / {minimum:,} {item.get('unit', 'units')}"
                    )
                    detail.setStyleSheet("color: #B0443D; font-size: 11px;")
                    detail.setWordWrap(True)
                    alert_layout.addWidget(detail)
                if low_count > len(low_stock_items[:4]):
                    more = QLabel(
                        f"+ {low_count - len(low_stock_items[:4]):,} more items"
                    )
                    more.setStyleSheet("color: #B0443D; font-size: 11px;")
                    alert_layout.addWidget(more)
            else:
                detail = QLabel("No medicines require replenishment.")
                detail.setStyleSheet("color: #B0443D; font-size: 11px;")
                alert_layout.addWidget(detail)
            low_stock.addWidget(alert)

            expiry_alert = QFrame()
            expiry_alert.setStyleSheet(
                "QFrame { background: #FFFDFD; border: 1px solid #F1A4A0; "
                "border-radius: 7px; padding: 7px; }"
            )
            expiry_layout = QVBoxLayout(expiry_alert)
            expiry_layout.setContentsMargins(8, 5, 8, 5)
            expiry_layout.setSpacing(2)
            expiry_title = QLabel("Expiry Watch")
            expiry_title.setStyleSheet("color: #9F2925; font-weight: 700;")
            expiry_detail = QLabel(
                f"Near expiry: {near_count:,}  |  Expired: {expired_count:,}"
            )
            expiry_detail.setStyleSheet("color: #B0443D; font-size: 11px;")
            expiry_layout.addWidget(expiry_title)
            expiry_layout.addWidget(expiry_detail)
            low_stock.addWidget(expiry_alert)

            branch_sales = overview.get("branch_sales", [])
            self._update_dashboard_map(branch_sales)

            if self.dashboard_branch_list is not None:
                bl = self.dashboard_branch_list
                # Clear existing items except the last (View full report btn)
                while bl.count() > 1:
                    item = bl.takeAt(0)
                    w = item.widget()
                    if w is not None:
                        w.deleteLater()

                if not branch_sales:
                    no_data = QLabel("No branch data available.")
                    no_data.setObjectName("dashboardMuted")
                    bl.insertWidget(0, no_data)
                else:
                    for idx, branch in enumerate(branch_sales):
                        name = str(branch.get("branch_name", "Branch"))
                        revenue = branch.get("revenue", 0)
                        row_widget = QWidget()
                        row_layout = QHBoxLayout(row_widget)
                        row_layout.setContentsMargins(0, 3, 0, 3)
                        row_layout.setSpacing(6)
                        name_label = QLabel(name)
                        name_label.setStyleSheet(
                            "color: #17324D; font-size: 12px;"
                        )
                        sales_label = QLabel(f"MMK {revenue:,.2f}")
                        sales_label.setStyleSheet(
                            "color: #17324D; font-size: 12px; font-weight: 600;"
                        )
                        sales_label.setAlignment(
                            Qt.AlignmentFlag.AlignRight
                            | Qt.AlignmentFlag.AlignVCenter
                        )
                        row_layout.addWidget(name_label, 1)
                        row_layout.addWidget(sales_label)
                        bl.insertWidget(idx, row_widget)
        except Exception as error:
            print(f"Dashboard display error: {error}")

    def create_stat_card(self, title: str, value: str) -> QFrame:
        card = QFrame()
        card.setObjectName("statCard")
        card.setMinimumHeight(120)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)

        title_label = QLabel(title)
        title_label.setObjectName("statTitle")

        value_label = QLabel(value)
        value_label.setObjectName("statValue")

        layout.addWidget(title_label)
        layout.addStretch()
        layout.addWidget(value_label)
        return card

    def get_or_create_page(self, page_name: str) -> QWidget:
        if page_name in self.pages:
            return self.pages[page_name]

        if page_name == "Dashboard":
            page = self.create_dashboard_page()
        elif page_name == "Medicines":
            from ui.medicine_window import MedicineWindow
            page = MedicineWindow()
        elif page_name == "Suppliers":
            from ui.supplier_window import SupplierWindow
            page = SupplierWindow()
        elif page_name == "Warehouse":
            from ui.warehouse_window import WarehouseWindow
            page = WarehouseWindow()
        elif page_name == "Inventory":
            from ui.inventory_window import InventoryWindow
            page = InventoryWindow()
        elif page_name == "Receipt History":
            from ui.receipt_history_window import ReceiptHistoryWindow
            page = ReceiptHistoryWindow()
        elif page_name == "Branches":
            from ui.branch_window import BranchWindow
            page = BranchWindow()
        elif page_name == "Stock Transfer":
            from ui.stock_transfer_window import StockTransferWindow
            page = StockTransferWindow()
        elif page_name == "Branch Inventory":
            from ui.branch_inventory_window import BranchInventoryWindow
            page = BranchInventoryWindow(
                current_branch_id=(
                    self.branch_id if self.role == "Cashier" else None
                )
            )
        elif page_name == "User Management":
            from ui.user_management_window import UserManagementWindow
            page = UserManagementWindow()
        elif page_name == "Sales":
            from ui.sales_window import SalesWindow
            page = SalesWindow(
                username=self.username,
                branch_id=self.branch_id,
            )
        elif page_name == "Sales Records":
            from ui.sales_records_window import SalesRecordsWindow
            page = SalesRecordsWindow(
                username=self.username,
                role=self.role,
                branch_id=self.branch_id,
            )
        elif page_name == "Reports":
            from ui.report_window import ReportWindow
            page = ReportWindow()
        elif page_name == "Sale Analysis":
            from ui.analysis_window import AnalysisWindow
            page = AnalysisWindow()
        elif page_name == "Inventory Decision Support":
            from ui.inventory_decision_window import InventoryDecisionWindow
            page = InventoryDecisionWindow(manager_name=self.username)
            page.stock_transfer_requested.connect(
                self.open_stock_transfer_action
            )
        else:
            return self.get_or_create_placeholder(page_name)

        self.pages[page_name] = page
        self.content_stack.addWidget(page)
        return page

    def _show_page_widget(self, page: QWidget) -> None:
        """Show a page and keep its full form/table area reachable."""
        self.content_stack.setCurrentWidget(page)
        page.setMinimumSize(page.sizeHint())
        if page is self.pages.get("Dashboard") and self.page_scroll is not None:
            self.page_scroll.verticalScrollBar().setValue(0)

        opacity_effect = page.graphicsEffect()
        if not isinstance(opacity_effect, QGraphicsOpacityEffect):
            opacity_effect = QGraphicsOpacityEffect(page)
            page.setGraphicsEffect(opacity_effect)

        opacity_effect.setOpacity(0.0)
        self.page_transition_animation = QPropertyAnimation(
            opacity_effect,
            b"opacity",
            self,
        )
        self.page_transition_animation.setDuration(220)
        self.page_transition_animation.setStartValue(0.0)
        self.page_transition_animation.setEndValue(1.0)
        self.page_transition_animation.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )
        self.page_transition_animation.start()

    def show_page(self, page_name: str) -> None:
        try:
            page_already_exists = page_name in self.pages
            page = self.get_or_create_page(page_name)

            for name, button in self.nav_buttons.items():
                button.setProperty("active", name == page_name)
                button.style().unpolish(button)
                button.style().polish(button)

            refresh_methods = {
                "Medicines": ["load_medicines"],
                "Suppliers": ["load_suppliers"],
                "Warehouse": [
                    "load_receipt_number",
                    "load_suppliers",
                    "load_medicines",
                ],
                "Inventory": ["refresh_inventory"],
                "Receipt History": ["load_receipts"],
                "Branches": ["load_branches"],
                "Stock Transfer": [
                    "load_branches",
                    "load_next_transfer_number",
                    "load_warehouse_stock",
                ],
                "Branch Inventory": ["refresh_inventory"],
                "User Management": ["load_branches", "load_users"],
                "Sales": ["refresh_sales"],
                "Sales Records": ["load_sales_records"],
                "Reports": ["load_branches", "refresh_report"],
                "Sale Analysis": ["load_branches", "refresh_analysis"],
                "Inventory Decision Support": [
                    "load_branches",
                    "refresh_decisions",
                ],
            }

            if page_already_exists:
                for method_name in refresh_methods.get(page_name, []):
                    method = getattr(page, method_name, None)
                    if callable(method):
                        method()

            if page_name == "Dashboard":
                self.refresh_dashboard_data()

            self._show_page_widget(page)

        except Exception as error:
            QMessageBox.critical(
                self,
                "Module Error",
                f"Could not open {page_name}.\n\n{error}",
            )
            print(f"Error opening {page_name}: {error}")

    def open_stock_transfer_action(self, context: dict) -> None:
        """Navigate from a decision row to a prepared stock transfer."""
        try:
            transfer_page = self.get_or_create_page("Stock Transfer")
            prepare_action = getattr(transfer_page, "prepare_action", None)
            if not callable(prepare_action):
                raise RuntimeError(
                    "The Stock Transfer page does not support decision actions."
                )
            prepare_action(context)
            self._show_page_widget(transfer_page)
        except Exception as error:
            QMessageBox.critical(
                self,
                "Could Not Open Stock Transfer",
                f"The recommended transfer could not be prepared.\n\n{error}",
            )

    def get_or_create_placeholder(self, page_name: str) -> QWidget:
        if page_name in self.placeholder_pages:
            return self.placeholder_pages[page_name]

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 30, 35, 30)

        title = QLabel(page_name)
        title.setObjectName("pageTitle")

        message = QLabel(
            f"{page_name} module will be developed in the next steps."
        )
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        message.setStyleSheet(
            '''
            background-color: white;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 50px;
            color: #64748B;
            font-size: 16px;
            '''
        )

        layout.addWidget(title)
        layout.addWidget(message, 1)

        self.placeholder_pages[page_name] = page
        self.content_stack.addWidget(page)
        return page

    def logout(self) -> None:
        reply = QMessageBox.question(
            self,
            "Logout Confirmation",
            "Are you sure you want to logout?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        from ui.login_window import LoginWindow

        self.login_window = LoginWindow()
        self.login_window.show()
        self.close()
