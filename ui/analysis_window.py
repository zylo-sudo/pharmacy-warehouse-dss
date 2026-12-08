from __future__ import annotations

from datetime import date, timedelta
from math import ceil

from PyQt6.QtCore import (
    QDate,
    QObject,
    QPointF,
    QRectF,
    QSize,
    QThread,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QScrollArea,
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QGroupBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from modules.apriori_analysis import (
    ANALYSIS_FIX_VERSION,
    create_analysis_indexes,
    get_active_branches,
    get_analysis_dashboard,
    get_fp_growth_analysis,
)


class InteractiveChart(QWidget):
    """Small dependency-free bar/line chart with hover tooltips."""

    COLORS = [
        QColor("#16324F"),
        QColor("#168C8C"),
        QColor("#3f7f78"),
        QColor("#b85c5c"),
        QColor("#8a739f"),
        QColor("#8b9a57"),
        QColor("#d2a83e"),
        QColor("#4f7295"),
        QColor("#2563EB"),
        QColor("#6b8e75"),
    ]

    def __init__(self, title: str, mode: str = "bar") -> None:
        super().__init__()
        self.title = title
        self.mode = mode
        self.labels: list[str] = []
        self.values: list[float] = []
        self.value_prefix = ""
        self.value_suffix = ""
        self.hover_details: list[list[str]] = []
        self.hit_areas: list[tuple[QRectF, int]] = []
        self.hovered_index: int | None = None
        self.setMinimumHeight(235)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.setMouseTracking(True)
        self.setToolTipDuration(10000)

    def set_data(
        self,
        labels: list[str],
        values: list[float],
        prefix: str = "",
        suffix: str = "",
        hover_details: list[list[str]] | None = None,
    ) -> None:
        self.labels = [str(label) for label in labels]
        self.values = [float(value or 0) for value in values]
        self.value_prefix = prefix
        self.value_suffix = suffix
        self.hover_details = hover_details or []
        self.hovered_index = None
        self.update()

    @staticmethod
    def _short_label(text: str, limit: int = 16) -> str:
        return text if len(text) <= limit else f"{text[:limit - 1]}…"

    @staticmethod
    def _display_label(text: str) -> str:
        """Format ISO daily or monthly periods for chart axis labels."""
        value = str(text).strip()
        try:
            if len(value) == 7:
                return date.fromisoformat(f"{value}-01").strftime("%b %Y")
            return date.fromisoformat(value).strftime("%b %d").replace(" 0", " ")
        except ValueError:
            return value

    def _formatted_value(self, value: float) -> str:
        number = f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"
        return f"{self.value_prefix}{number}{self.value_suffix}"

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        painter.setPen(QColor("#17324D"))
        title_font = QFont()
        title_font.setPointSize(11)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.drawText(18, 26, self.title)

        self.hit_areas.clear()
        if not self.values:
            painter.setPen(QColor("#64748B"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No data for the selected filters",
            )
            return

        if self.mode == "line":
            self._paint_line(painter)
        elif self.mode == "horizontal":
            self._paint_horizontal_bars(painter)
        else:
            self._paint_bars(painter)

    def _paint_bars(self, painter: QPainter) -> None:
        area = QRectF(52, 42, max(10, self.width() - 70), max(10, self.height() - 88))
        maximum = max(self.values) or 1
        gap = 8
        bar_width = max(8, (area.width() - gap * (len(self.values) + 1)) / len(self.values))
        # Drawing a date below every monthly bar makes labels overlap when an
        # all-date analysis spans multiple years.  Keep every bar and tooltip,
        # but show only as many axis labels as the available width can hold.
        max_axis_labels = max(2, int(area.width() // 92))
        label_step = max(1, ceil(len(self.labels) / max_axis_labels))
        visible_labels = set(range(0, len(self.labels), label_step))
        visible_labels.add(len(self.labels) - 1)
        painter.setPen(QPen(QColor("#E2E8F0"), 1))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        for index, (label, value) in enumerate(zip(self.labels, self.values)):
            height = (value / maximum) * max(1, area.height() - 18)
            rect = QRectF(
                area.left() + gap + index * (bar_width + gap),
                area.bottom() - height,
                bar_width,
                height,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            color = self.COLORS[index % len(self.COLORS)]
            if index == self.hovered_index:
                color = color.lighter(118)
            painter.setBrush(color)
            painter.drawRoundedRect(rect, 4, 4)
            self.hit_areas.append((rect.adjusted(-3, -3, 3, 3), index))
            if index in visible_labels:
                painter.setPen(QColor("#64748B"))
                painter.drawText(
                    QRectF(rect.center().x() - 44, area.bottom() + 5, 88, 30),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    self._short_label(label, 11),
                )

    def _paint_horizontal_bars(self, painter: QPainter) -> None:
        left = min(290, max(190, int(self.width() * 0.4)))
        area = QRectF(left, 42, max(10, self.width() - left - 125), max(10, self.height() - 55))
        maximum = max(self.values) or 1
        row_height = max(22, area.height() / len(self.values))
        bar_height = min(10, row_height * 0.32)
        for index, (label, value) in enumerate(zip(self.labels, self.values)):
            y = area.top() + index * row_height + (row_height - bar_height) / 2
            width = (value / maximum) * area.width()
            rect = QRectF(area.left(), y, max(2, width), bar_height)
            painter.setPen(QColor("#64748B"))
            painter.drawText(
                QRectF(10, y - 3, left - 18, bar_height + 6),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                label,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            color = self.COLORS[index % len(self.COLORS)]
            if index == self.hovered_index:
                color = color.lighter(118)
            painter.setBrush(color)
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(QColor("#64748B"))
            painter.drawText(
                QRectF(area.right() + 6, y - 8, 92, 16),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                self._formatted_value(value),
            )
            self.hit_areas.append((rect.adjusted(-3, -3, 3, 3), index))

    def _paint_line(self, painter: QPainter) -> None:
        # Keep enough space at both ends for full first/last date labels.
        area = QRectF(78, 42, max(10, self.width() - 156), max(10, self.height() - 82))
        maximum = max(self.values) or 1
        painter.setPen(QPen(QColor("#EEF3F7"), 1))
        for line in range(5):
            y = area.top() + line * area.height() / 4
            painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            painter.setPen(QColor("#64748B"))
            tick_value = maximum - (maximum * line / 4)
            painter.drawText(
                QRectF(4, y - 8, 68, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                self._formatted_value(tick_value),
            )
            painter.setPen(QPen(QColor("#EEF3F7"), 1))
        step = area.width() / max(1, len(self.values) - 1)
        points = [
            QPointF(
                area.left() + index * step,
                area.bottom() - (value / maximum) * area.height(),
            )
            for index, value in enumerate(self.values)
        ]
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        painter.setPen(QPen(QColor("#16324F"), 3))
        painter.drawPath(path)
        for index, point in enumerate(points):
            is_hovered = index == self.hovered_index
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.setBrush(
                QColor("#25A6A6") if is_hovered else QColor("#168C8C")
            )
            radius = 7 if is_hovered else 5
            painter.drawEllipse(point, radius, radius)
            rect = QRectF(point.x() - 10, point.y() - 10, 20, 20)
            self.hit_areas.append((rect, index))
        painter.setPen(QColor("#64748B"))
        max_axis_labels = max(2, int(area.width() // 62))
        label_step = max(1, ceil(len(self.labels) / max_axis_labels))
        label_indexes = list(range(0, len(self.labels), label_step))
        if len(self.labels) <= max_axis_labels:
            label_indexes = list(range(len(self.labels)))
        if label_indexes[-1] != len(self.labels) - 1:
            label_indexes.append(len(self.labels) - 1)
        for index in label_indexes:
            point = points[index]
            label = self._display_label(self.labels[index])
            if index == 0:
                label_rect = QRectF(area.left(), area.bottom() + 7, 110, 24)
                alignment = (
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
                )
            elif index == len(self.labels) - 1:
                label_rect = QRectF(area.right() - 110, area.bottom() + 7, 110, 24)
                alignment = (
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop
                )
            else:
                label_rect = QRectF(point.x() - 55, area.bottom() + 7, 110, 24)
                alignment = (
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                )
            painter.drawText(
                label_rect,
                alignment,
                self._short_label(label, 12),
            )

    def mouseMoveEvent(self, event) -> None:
        new_hovered_index = None
        for rect, index in self.hit_areas:
            if rect.contains(event.position()):
                new_hovered_index = index
                lines = [
                    self.labels[index],
                    self._formatted_value(self.values[index]),
                ]
                if index < len(self.hover_details):
                    lines.extend(self.hover_details[index])
                self.setToolTip("\n".join(lines))
                break
        else:
            self.setToolTip("")

        if new_hovered_index != self.hovered_index:
            self.hovered_index = new_hovered_index
            self.update()

    def leaveEvent(self, event) -> None:
        self.hovered_index = None
        self.setToolTip("")
        self.update()
        super().leaveEvent(event)


class AnalysisWorker(QObject):
    finished = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, filters: dict) -> None:
        super().__init__()
        self.filters = filters

    def run(self) -> None:
        try:
            self.finished.emit(get_analysis_dashboard(**self.filters))
        except Exception as error:
            self.failed.emit(str(error))


class FPGrowthWorker(QObject):
    finished = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, filters: dict) -> None:
        super().__init__()
        self.filters = filters

    def run(self) -> None:
        try:
            self.finished.emit(get_fp_growth_analysis(**self.filters))
        except Exception as error:
            self.failed.emit(str(error))



class AnalysisWindow(QWidget):
    """Sales overview, trends, branch analysis, and purchase patterns."""

    def __init__(self) -> None:
        super().__init__()
        self.worker_thread: QThread | None = None
        self.worker: AnalysisWorker | None = None
        self.fp_thread: QThread | None = None
        self.fp_worker: FPGrowthWorker | None = None
        self.current_filters: dict = {}
        self.setup_ui()
        self.load_branches()
        # Populate the overview as soon as the page opens. The button remains
        # available for rerunning the analysis after filters change.
        QTimer.singleShot(0, self.refresh_analysis)

    def setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        title = QLabel("Sales Overview")
        title.setObjectName("analysisTitle")
        subtitle = QLabel(
            "Review top medicines, sales trends, branch performance, and frequent purchase patterns in one module."
        )
        subtitle.setObjectName("analysisSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        filter_card = QFrame()
        filter_card.setObjectName("filterCard")
        filters = QHBoxLayout(filter_card)
        filters.setContentsMargins(14, 10, 14, 10)
        filters.setSpacing(10)

        branch_label = QLabel("Branch")
        branch_label.setObjectName("filterLabel")
        filters.addWidget(branch_label)

        self.branch_combo = QComboBox()
        self.branch_combo.setMinimumWidth(235)
        filters.addWidget(self.branch_combo, 2)

        period_label = QLabel("Period")
        period_label.setObjectName("filterLabel")
        filters.addWidget(period_label)

        self.period_combo = QComboBox()
        self.period_combo.addItems([
            "Last 30 Days",
            "Last 90 Days",
            "This Year",
            "Custom",
            "All Dates",
        ])
        self.period_combo.setMinimumWidth(145)
        self.period_combo.currentTextChanged.connect(self.on_period_changed)
        filters.addWidget(self.period_combo)

        self.start_date = QDateEdit()
        self.end_date = QDateEdit()
        today = date.today()
        self.start_date.setDate(QDate(today.year, today.month, today.day) .addDays(-29))
        self.end_date.setDate(QDate(today.year, today.month, today.day))
        for date_input in (self.start_date, self.end_date):
            date_input.setCalendarPopup(True)
            date_input.setDisplayFormat("yyyy-MM-dd")
            date_input.setVisible(False)
        filters.addWidget(self.start_date)
        filters.addWidget(self.end_date)

        # Kept for compatibility with existing filter logic.
        self.all_dates = QCheckBox("All dates")
        self.all_dates.setVisible(False)
        self.all_dates.toggled.connect(self.toggle_date_inputs)

        self.analyze_button = QPushButton("Analyze Sales")
        self.analyze_button.setObjectName("primaryButton")
        self.analyze_button.clicked.connect(self.refresh_analysis)
        filters.addWidget(self.analyze_button)

        root.addWidget(filter_card)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.revenue_value = self.create_card(cards, "💰", "Total Revenue")
        self.invoice_value = self.create_card(cards, "🧾", "Sale Transactions")
        self.units_value = self.create_card(cards, "💊", "Units Sold")
        self.average_value = self.create_card(cards, "📈", "Average Invoice Value")
        root.addLayout(cards)

        # One Sales Overview module containing all four analytics views.
        self.tabs = QTabWidget()
        self.tabs.addTab(self.create_top_medicines_tab(), "Top 10 Medicines")
        self.tabs.addTab(self.create_branch_sales_tab(), "Branch Analysis")
        self.tabs.addTab(self.create_sales_trend_tab(), "Sales Trend")
        self.tabs.addTab(self.create_rules_tab(), "Frequent Purchase Patterns")
        self.tabs.setCurrentIndex(0)
        root.addWidget(self.tabs, 1)

        self.status_label = QLabel(
            "Ready — choose a branch and period, then click Analyze Sales."
        )
        self.status_label.setObjectName("statusLabel")
        root.addWidget(self.status_label)

        self.setStyleSheet(
            """
            QLabel#analysisTitle {
                color: #17324D; font-size: 25px; font-weight: bold;
            }
            QLabel#analysisSubtitle { color: #64748B; font-size: 13px; }
            QLabel#autoInfo {
                color: #16324F; background: #EEF3F7; border-radius: 6px;
                padding: 8px 10px;
            }
            QFrame#filterCard, QFrame#analysisCard {
                background: white; border: 1px solid #E2E8F0;
                border-radius: 9px;
            }
            QLabel#cardTitle { color: #64748B; font-size: 12px; }
            QLabel#cardIcon {
                background: #EEF3F7; color: #16324F; font-size: 20px;
                border-radius: 18px; min-width: 36px; min-height: 36px;
                max-width: 36px; max-height: 36px;
            }
            QLabel#cardValue {
                color: #16324F; font-size: 21px; font-weight: bold;
            }
            QLabel#sectionLabel {
                color: #16324F; font-size: 14px; font-weight: bold;
                padding-top: 4px;
            }
            QPushButton#primaryButton {
                background: #16324F; color: white; border: none;
                border-radius: 6px; padding: 8px 16px; font-weight: bold;
            }
            QPushButton#primaryButton:hover { background: #1F6F8B; }
            QPushButton#primaryButton:disabled { background: #94A3B8; }
            QTabBar::tab { padding: 9px 18px; }
            QTabBar::tab:selected {
                color: #16324F; font-weight: bold;
                border-bottom: 3px solid #168C8C;
            }
            QLabel#decisionPositive {
                color: #166534; background: #F0FDF4; border-radius: 6px;
                padding: 8px 10px;
            }
            QLabel#filterLabel { color: #475569; font-weight: 600; }
            QPushButton#primaryButton {
                padding: 9px 18px; font-weight: 700; border-radius: 7px;
            }
            QFrame#insightCard {
                background: #FFFFFF; border: 1px solid #D8E2EC;
                border-radius: 10px;
            }
            QLabel#insightTitle {
                color: #64748B; font-size: 11px; font-weight: 700;
            }
            QLabel#insightMain {
                color: #173A5E; font-size: 16px; font-weight: 700;
            }
            QLabel#insightValue {
                color: #0F8B8D; font-size: 12px; font-weight: 600;
            }
            QPushButton#secondaryButton {
                background: #E8F4F4; color: #126D70; border: 1px solid #B9DDDE;
                border-radius: 6px; padding: 6px 10px; font-weight: 700;
            }
            QPushButton#secondaryButton:hover {
                background: #D5ECEC;
            }
            QFrame#actionCard {
                background: #FFFFFF;
                border: 1px solid #DDE5EC;
                border-radius: 8px;
            }
            QLabel#actionTitle {
                color: #17324D; font-weight: 700; font-size: 13px;
            }
            QLabel#actionPriority {
                color: #64748B; font-size: 11px; font-weight: 700;
            }
            QListWidget#insightList {
                border: 1px solid #DDE5EC;
                border-radius: 7px;
                background: #FFFFFF;
                padding: 2px;
                font-size: 13px;
            }
            QListWidget#insightList::item {
                padding: 7px 8px;
            }
            QListWidget#medicineList {
                border: 1px solid #DDE5EC;
                border-radius: 8px;
                background: #FFFFFF;
                padding: 4px;
                color: #17324D;
                font-size: 13px;
                font-weight: 600;
            }
            QListWidget#medicineList::item {
                padding: 7px 10px;
                border-bottom: 1px solid #E5EAF0;
            }
            QListWidget#medicineList::item:selected {
                background: #F3F8FA;
                color: #17324D;
            }
            QListWidget#medicineList::item:selected {
                background: transparent;
                color: #17324D;
            }
            QLabel#actionInsight {
                color: #475569; font-size: 12px;
            }
            QLabel#actionText {
                color: #126D70; font-size: 12px; font-weight: 600;
            }
            QLabel#emptyState {
                color: #64748B; padding: 12px;
            }
            QLabel#statusLabel { color: #64748B; }
            """
        )

    def create_card(
        self, parent_layout: QHBoxLayout, icon: str, title: str
    ) -> QLabel:
        card = QFrame()
        card.setObjectName("analysisCard")
        card.setMinimumHeight(82)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        icon_label = QLabel(icon)
        icon_label.setObjectName("cardIcon")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        value_label = QLabel("0")
        value_label.setObjectName("cardValue")
        text_layout.addWidget(title_label)
        text_layout.addWidget(value_label)
        layout.addWidget(icon_label)
        layout.addLayout(text_layout, 1)
        parent_layout.addWidget(card, 1)
        return value_label


    def create_top_medicines_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        heading = QLabel("Top 10 Medicines by Units Sold")
        heading.setObjectName("sectionLabel")
        layout.addWidget(heading)
        self.top_chart = InteractiveChart(
            "Top 10 Medicines by Units Sold", "horizontal"
        )
        layout.addWidget(self.top_chart, 1)
        return page


    def create_sales_trend_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        heading = QLabel("How are sales changing over time?")
        heading.setObjectName("sectionLabel")
        layout.addWidget(heading)
        self.daily_chart = InteractiveChart("Sales Revenue Trend", "line")
        layout.addWidget(self.daily_chart, 1)
        return page

    def create_branch_sales_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        heading = QLabel("Which branches are generating the most revenue?")
        heading.setObjectName("sectionLabel")
        layout.addWidget(heading)
        self.branch_chart = InteractiveChart("Branch Revenue Ranking", "horizontal")
        layout.addWidget(self.branch_chart, 1)
        return page

    def create_rules_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        intro = QLabel(
            "Find the top medicine pairs that are frequently purchased together."
        )
        intro.setObjectName("autoInfo")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        summary = QHBoxLayout()
        self.transaction_value = QLabel("Transactions: 0")
        self.medicine_value = QLabel("Medicines: 0")
        self.rule_value = QLabel("Rules: 0")
        self.threshold_value = QLabel("Pattern thresholds: calculating...")
        summary.addWidget(self.transaction_value)
        summary.addWidget(self.medicine_value)
        summary.addWidget(self.rule_value)
        summary.addWidget(self.threshold_value)
        summary.addStretch()
        layout.addLayout(summary)
        fp_controls = QHBoxLayout()
        self.fp_status_label = QLabel(
            "Find the top medicine pairs purchased together in the selected invoices."
        )
        self.fp_status_label.setObjectName("autoInfo")
        self.fp_status_label.setWordWrap(True)
        fp_controls.addWidget(self.fp_status_label, 1)

        self.run_fp_button = QPushButton("Analyze Frequent Patterns")
        self.run_fp_button.setObjectName("primaryButton")
        self.run_fp_button.clicked.connect(self.run_fp_growth)
        fp_controls.addWidget(self.run_fp_button)
        layout.addLayout(fp_controls)

        rules_title = QLabel("Top 10 Medicine Pairs Purchased Together")
        rules_title.setObjectName("sectionLabel")
        layout.addWidget(rules_title)

        self.rules_list = QListWidget()
        self.rules_list.setObjectName("medicineList")
        self.rules_list.setSpacing(1)
        layout.addWidget(self.rules_list, 1)
        # Association rules are presented visually with hover details.
        # No large data table is shown in the manager view.
        return page

    def load_branches(self) -> None:
        selected = self.branch_combo.currentData()
        self.branch_combo.clear()
        self.branch_combo.addItem("All Branches", None)
        for branch in get_active_branches():
            label = (
                f"{branch.get('branch_code', '')} - "
                f"{branch.get('branch_name', '')}"
            ).strip(" -")
            self.branch_combo.addItem(label, branch.get("branch_id"))
        index = self.branch_combo.findData(selected)
        if index >= 0:
            self.branch_combo.setCurrentIndex(index)

    def on_period_change(self, period: str) -> None:
        """Compatibility alias for callers using the singular method name."""
        self.on_period_changed(period)

    def on_period_changed(self, period: str) -> None:
        today = QDate.currentDate()
        self.start_date.setVisible(period == "Custom")
        self.end_date.setVisible(period == "Custom")

        if period == "Last 30 Days":
            self.start_date.setDate(today.addDays(-29))
            self.end_date.setDate(today)
            self.all_dates.setChecked(False)
        elif period == "Last 90 Days":
            self.start_date.setDate(today.addDays(-89))
            self.end_date.setDate(today)
            self.all_dates.setChecked(False)
        elif period == "This Year":
            self.start_date.setDate(QDate(today.year(), 1, 1))
            self.end_date.setDate(today)
            self.all_dates.setChecked(False)
        elif period == "All Dates":
            self.all_dates.setChecked(True)
        else:
            self.all_dates.setChecked(False)

    def toggle_date_inputs(self, checked: bool) -> None:
        self.start_date.setEnabled(not checked)
        self.end_date.setEnabled(not checked)

    def refresh_analysis(self) -> None:
        if self.worker_thread and self.worker_thread.isRunning():
            return
        if (
            not self.all_dates.isChecked()
            and self.start_date.date() > self.end_date.date()
        ):
            QMessageBox.warning(
                self, "Invalid Date", "Start date cannot be after end date."
            )
            return

        start_date = None
        end_date = None
        if not self.all_dates.isChecked():
            start_date = self.start_date.date().toString("yyyy-MM-dd")
            end_date = self.end_date.date().toString("yyyy-MM-dd")

        filters = {
            "branch_id": self.branch_combo.currentData(),
            "start_date": start_date,
            "end_date": end_date,
        }
        self.current_filters = dict(filters)
        self.analyze_button.setEnabled(False)
        self.analyze_button.setText("Analyzing...")
        self.status_label.setText(
            "Loading sales data..."
        )

        self.worker_thread = QThread(self)
        self.worker = AnalysisWorker(filters)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.show_results)
        self.worker.failed.connect(self.show_error)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.failed.connect(self.worker_thread.quit)
        self.worker_thread.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.finished.connect(self.analysis_finished)
        self.worker_thread.start()

    def analysis_finished(self) -> None:
        self.analyze_button.setEnabled(True)
        self.analyze_button.setText("Analyze Sales")
        self.worker_thread = None
        self.worker = None

    def run_fp_growth(self) -> None:
        if self.fp_thread and self.fp_thread.isRunning():
            return

        # Always build the FP-Growth filters from the CURRENT controls.
        # This prevents stale branch/date filters from a previous analysis
        # from causing another branch's transactions to appear here.
        start_date = None
        end_date = None
        if not self.all_dates.isChecked():
            if self.start_date.date() > self.end_date.date():
                QMessageBox.warning(
                    self, "Invalid Date", "Start date cannot be after end date."
                )
                return
            start_date = self.start_date.date().toString("yyyy-MM-dd")
            end_date = self.end_date.date().toString("yyyy-MM-dd")

        current_filters = {
            "branch_id": self.branch_combo.currentData(),
            "start_date": start_date,
            "end_date": end_date,
        }
        self.current_filters = dict(current_filters)

        self.run_fp_button.setEnabled(False)
        self.run_fp_button.setText("Analyzing Patterns...")
        self.fp_status_label.setText(
            "Mining medicine pairs purchased together. This can take a little longer."
        )

        self.fp_thread = QThread(self)
        self.fp_worker = FPGrowthWorker(dict(current_filters))
        self.fp_worker.moveToThread(self.fp_thread)
        self.fp_thread.started.connect(self.fp_worker.run)
        self.fp_worker.finished.connect(self.show_fp_results)
        self.fp_worker.failed.connect(self.show_error)
        self.fp_worker.finished.connect(self.fp_thread.quit)
        self.fp_worker.failed.connect(self.fp_thread.quit)
        self.fp_thread.finished.connect(self.fp_worker.deleteLater)
        self.fp_thread.finished.connect(self.fp_thread.deleteLater)
        self.fp_thread.finished.connect(self.fp_finished)
        self.fp_thread.start()

    def fp_finished(self) -> None:
        self.run_fp_button.setEnabled(True)
        self.run_fp_button.setText("Analyze Frequent Patterns")
        self.fp_thread = None
        self.fp_worker = None

    def show_fp_results(self, apriori: dict) -> None:
        self.transaction_value.setText(
            f"Transactions: {apriori.get('transaction_count', 0):,}"
        )
        self.medicine_value.setText(
            f"Medicines: {apriori.get('unique_medicine_count', 0):,}"
        )
        self.rule_value.setText(
            f"Rules: {apriori.get('rule_count', 0):,}"
        )
        self.threshold_value.setText(
            "Support: "
            f"{apriori.get('auto_support', 0) * 100:.2f}%  |  "
            "Confidence: "
            f"{apriori.get('auto_confidence', 0) * 100:.1f}%"
        )

        # Frequent Purchase Patterns = strongest medicine pairs by how many
        # invoices contain the pair. This is intentionally NOT a top-medicine list.
        rules = sorted(
            apriori.get("rules", []),
            key=lambda row: (
                row.get("pair_invoices", 0),
                row.get("support", 0),
                row.get("confidence", 0),
                row.get("lift", 0),
            ),
            reverse=True,
        )
        chart_rules = rules[:10]
        self.rules_list.clear()
        for row in chart_rules:
            antecedent = str(row.get("antecedent", "")).strip()
            consequent = str(row.get("consequent", "")).strip()
            pair_invoices = int(row.get("pair_invoices", 0) or 0)
            if antecedent and consequent:
                item = QListWidgetItem(
                    f"{antecedent}  →  {consequent}    |    "
                    f"Together in {pair_invoices:,} invoices"
                )
                item.setSizeHint(QSize(0, 42))
                self.rules_list.addItem(item)

        if not rules:
            self.fp_status_label.setText(
                "Frequent pattern analysis completed. No useful medicine relationships were found."
            )
        else:
            self.fp_status_label.setText(
                f"Frequent pattern analysis completed — showing the top {min(10, len(rules)):,} medicine relationships."
            )

    def show_results(self, result: dict) -> None:
        overview = result.get("overview", {}) or {}

        self.revenue_value.setText(
            f"MMK {overview.get('total_revenue', 0):,.0f}"
        )
        self.invoice_value.setText(
            f"{overview.get('total_invoices', 0):,}"
        )
        self.units_value.setText(
            f"{overview.get('units_sold', 0):,}"
        )
        self.average_value.setText(
            f"MMK {overview.get('average_invoice', 0):,.0f}"
        )

        top_medicines = sorted(
            overview.get("top_medicines", []) or [],
            key=lambda row: (
                row.get("quantity", 0),
                row.get("revenue", 0),
                row.get("invoice_count", 0),
            ),
            reverse=True,
        )[:10]
        self.top_chart.set_data(
            [row.get("medicine_name", "") for row in top_medicines],
            [row.get("quantity", 0) for row in top_medicines],
            suffix=" units",
            hover_details=[
                [
                    f"Revenue: MMK {row.get('revenue', 0):,.0f}",
                    f"Invoice lines: {row.get('invoice_count', 0):,}",
                ]
                for row in top_medicines
            ],
        )

        daily_sales = overview.get("daily_sales", []) or []
        sales_period = overview.get("sales_period", "daily")
        self.daily_chart.mode = (
            "bar" if sales_period == "monthly" else "line"
        )
        self.daily_chart.title = (
            "Monthly Sales Revenue"
            if sales_period == "monthly"
            else "Daily Sales Revenue Trend"
        )
        self.daily_chart.set_data(
            [row.get("date", "") for row in daily_sales],
            [row.get("revenue", 0) for row in daily_sales],
            prefix="MMK ",
            hover_details=[
                [f"Invoices: {row.get('invoices', 0):,}"]
                for row in daily_sales
            ],
        )

        branch_sales = sorted(
            overview.get("branch_sales", []) or [],
            key=lambda row: (
                row.get("revenue", 0),
                row.get("invoices", 0),
            ),
            reverse=True,
        )[:10]
        self.branch_chart.set_data(
            [row.get("branch_name", "") for row in branch_sales],
            [row.get("revenue", 0) for row in branch_sales],
            prefix="MMK ",
            hover_details=[
                [f"Invoices: {row.get('invoices', 0):,}"]
                for row in branch_sales
            ],
        )

        self.status_label.setText(
            "Sales analysis completed. Use Frequent Purchase Patterns to see the top medicine pairs bought together."
        )

    def show_error(self, message: str) -> None:
        self.status_label.setText("Analysis could not be completed.")
        if "Python worker failed to connect back" in message:
            message = (
                "PySpark's Python worker could not connect to the local Spark "
                "driver.\n\n"
                "Close the system, allow python.exe and java.exe through "
                "Windows Defender Firewall for Private networks, then restart "
                "the system."
            )
        QMessageBox.critical(self, "Analysis Error", message)

    def closeEvent(self, event) -> None:
        for thread in (self.worker_thread, self.fp_thread):
            if thread and thread.isRunning():
                thread.quit()
                thread.wait(1500)
        super().closeEvent(event)


if __name__ == "__main__":
    import sys
    from PyQt6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    try:
        create_analysis_indexes()
    except Exception as error:
        print(f"Index creation skipped: {error}")
    window = AnalysisWindow()
    window.resize(1250, 780)
    window.show()
    sys.exit(app.exec())
