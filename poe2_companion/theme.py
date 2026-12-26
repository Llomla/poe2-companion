"""Tema visual ARPG Dark-Gold moderno, limpio y aireado inspirado en Path of Exile 2 y Mobalytics."""

APP_STYLESHEET = """
QMainWindow, QWidget#MainRoot {
    background-color: #0a0a0f;
    color: #ece5d8;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}

QWidget {
    color: #ece5d8;
    font-family: "Segoe UI", system-ui, sans-serif;
}

QTabWidget::pane {
    border: 1px solid #2d261c;
    background-color: #0f1017;
    border-radius: 10px;
    top: -1px;
}

QTabBar::tab {
    background-color: transparent;
    color: #9e9688;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 9px 18px;
    margin-right: 4px;
    font-weight: 700;
    font-size: 12.5px;
}

QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(240, 184, 75, 0.14), stop:1 transparent);
    color: #ffd98a;
    border-bottom: 2px solid #f0b84b;
}

QTabBar::tab:hover:!selected {
    background-color: rgba(255, 255, 255, 0.04);
    color: #f0e8da;
}

QGroupBox {
    background-color: #13141d;
    border: 1px solid #2c251c;
    border-radius: 10px;
    margin-top: 14px;
    padding: 16px 12px 12px 12px;
    font-weight: 700;
    color: #e8c274;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 8px;
    color: #f0c978;
}

QFrame#Card {
    background-color: #14151f;
    border: 1px solid #2b251c;
    border-radius: 10px;
}

QFrame#ColumnCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #171824, stop:1 #11121a);
    border: 1px solid #30281d;
    border-radius: 11px;
}

QFrame#HeaderBar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14141e, stop:0.5 #1e1813, stop:1 #14141e);
    border: 1px solid #4a3921;
    border-radius: 10px;
}

QFrame#StepCardNext {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #261f12, stop:1 #17161e);
    border: 1px solid #8c6a2b;
    border-radius: 8px;
}

QFrame#StepCardFirst {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #362811, stop:1 #1c1918);
    border: 1px solid #e5a93b;
    border-radius: 8px;
}

QFrame#SkillSocketCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1b1a26, stop:1 #14141d);
    border: 1px solid #383024;
    border-radius: 9px;
}

QFrame#SupportPill {
    background-color: #122129;
    border: 1px solid #2b5a6b;
    border-radius: 6px;
}

QFrame#PassiveRowCard {
    background-color: #161722;
    border: 1px solid #2b2d38;
    border-radius: 7px;
}

QFrame#PassiveRowDone {
    background-color: #122218;
    border: 1px solid #2f6e41;
    border-radius: 7px;
}

QFrame#GearTipCard {
    background-color: #161722;
    border: 1px solid #2e2922;
    border-radius: 8px;
}

QFrame#UniqueBanner {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #23150e, stop:1 #161318);
    border: 1px solid #965220;
    border-radius: 10px;
}

QFrame#ZoneBonusBanner {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #172818, stop:1 #121a16);
    border: 1px solid #4f9446;
    border-radius: 10px;
}

QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252433, stop:1 #1a1924);
    color: #efe8dc;
    border: 1px solid #423729;
    border-radius: 7px;
    padding: 6px 13px;
    font-weight: 600;
}

QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #322e42, stop:1 #242130);
    border-color: #b0843e;
}

QPushButton:pressed {
    background-color: #15141d;
}

QPushButton:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3d2d18, stop:1 #261c11);
    color: #ffd98a;
    border: 1px solid #d49b3c;
}

QPushButton#StagePill {
    background-color: #171823;
    color: #a9a192;
    border: 1px solid #2d2936;
    border-radius: 15px;
    padding: 6px 14px;
    font-weight: 600;
    font-size: 12px;
}

QPushButton#StagePill:hover {
    background-color: #222332;
    color: #f0e6d2;
    border-color: #7d6338;
}

QPushButton#StagePillActive {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8c521e, stop:1 #633712);
    color: #fff8eb;
    border: 1px solid #f0b254;
    border-radius: 15px;
    padding: 6px 16px;
    font-weight: 700;
    font-size: 12px;
}

QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #9c5b23, stop:1 #6e3d14);
    color: #fff9f0;
    border: 1px solid #e59a4c;
    font-weight: 700;
}

QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #b56a29, stop:1 #854b19);
    border-color: #ffc175;
}

QPushButton#UniqueTagBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2b180d, stop:1 #1c120d);
    color: #ffab66;
    border: 1px solid #a85b22;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 700;
    text-align: left;
}

QPushButton#UniqueTagBtn:hover {
    background-color: #3d2212;
    border-color: #ffb36b;
}

QPushButton#SuccessBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #236b3a, stop:1 #174a27);
    color: #ecfdf3;
    border: 1px solid #45b366;
    font-weight: 700;
}

QPushButton#SuccessBtn:hover {
    background-color: #2b8246;
}

QPushButton#DangerBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #692222, stop:1 #471515);
    color: #ffe4e4;
    border: 1px solid #b54343;
    font-weight: 700;
}

QPushButton#DangerBtn:hover {
    background-color: #852b2b;
    border-color: #ff7575;
}

QFrame#QuickSummaryCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1b1710, stop:0.5 #171823, stop:1 #1b1710);
    border: 1px solid #8c6a2b;
    border-radius: 10px;
}

QLabel#QuickBlock {
    background-color: rgba(10, 11, 17, 190);
    border: 1px solid #332c22;
    border-radius: 7px;
    padding: 7px 9px;
    color: #e8e1d3;
    font-size: 12px;
}

QTabWidget#GuideTabs::pane {
    background-color: #11121a;
    border: 1px solid #2b251c;
    border-radius: 8px;
}

QTabWidget#GuideTabs::tab {
    background-color: #171823;
    color: #a9a192;
    border: 1px solid #2d2936;
    border-radius: 6px;
    padding: 7px 12px;
    min-width: 88px;
    font-weight: 600;
}

QTabWidget#GuideTabs::tab:selected {
    background-color: #3d2d18;
    color: #ffd98a;
    border: 1px solid #d49b3c;
}

QFrame#NextStepCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2a2110, stop:1 #171720);
    border: 1px solid #d49b3c;
    border-radius: 8px;
}

QProgressBar#TreeProgress {
    font-size: 10px;
}

QProgressBar {
    background-color: #0c0c12;
    border: 1px solid #3c3224;
    border-radius: 6px;
    text-align: center;
    color: #ffffff;
    font-weight: 800;
    height: 18px;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #d97706, stop:1 #22c55e);
    border-radius: 5px;
}

QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox {
    background-color: #0c0d13;
    color: #f2ece0;
    border: 1px solid #362f24;
    border-radius: 6px;
    padding: 5px 9px;
    selection-background-color: #8c5320;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {
    border: 1px solid #d4a143;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QListWidget, QTableWidget {
    background-color: #0d0e15;
    border: 1px solid #2d271e;
    border-radius: 8px;
    gridline-color: #1f1e28;
    selection-background-color: #362716;
    selection-color: #ffe0a3;
}

QListWidget::item {
    padding: 7px 9px;
    border-bottom: 1px solid #181822;
}

QListWidget::item:selected {
    background-color: #362615;
    color: #ffd482;
}

QHeaderView::section {
    background-color: #171721;
    color: #e2bc72;
    border: none;
    border-bottom: 1px solid #473823;
    border-right: 1px solid #23222d;
    padding: 7px 8px;
    font-weight: 700;
}

/* --- Mercado Renovado --- */
QFrame#MarketHeroCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1d1510, stop:0.55 #15141e, stop:1 #1a1612);
    border: 1px solid #8a642c;
    border-radius: 12px;
}

QPushButton#AttrChipBtn {
    background-color: #161824;
    color: #dcd3c2;
    border: 1px solid #35303f;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#AttrChipBtn:hover {
    background-color: #2b2217;
    color: #ffd98a;
    border-color: #c8943c;
}

QFrame#MetricCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #181926, stop:1 #12131c);
    border: 1px solid #322a20;
    border-left: 3px solid #d49b3c;
    border-radius: 9px;
}

QFrame#MetricCardGreen {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #13201b, stop:1 #0f1715);
    border: 1px solid #264d3b;
    border-left: 3px solid #34d399;
    border-radius: 9px;
}

QFrame#MetricCardBlue {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #141c28, stop:1 #0f141e);
    border: 1px solid #28405a;
    border-left: 3px solid #60a5fa;
    border-radius: 9px;
}

QFrame#ItemInspectorCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #14121b, stop:1 #0b0c12);
    border: 1.5px solid #7d5e2f;
    border-radius: 10px;
}

QTableWidget#MarketTable {
    background-color: #0e1018;
    alternate-background-color: #131622;
    border: 1px solid #2f281f;
    border-radius: 10px;
    selection-background-color: #3a2915;
    selection-color: #ffe3a8;
    outline: none;
}

QTableWidget#MarketTable::item {
    padding: 5px 8px;
    border-bottom: 1px solid #1b1d28;
}

QTableWidget#MarketTable::item:hover {
    background-color: #1e2030;
}

QTableWidget#MarketTable QHeaderView::section {
    background-color: #181924;
    color: #e8c274;
    border: none;
    border-bottom: 2px solid #594324;
    padding: 8px 8px;
    font-weight: 700;
    font-size: 12px;
}

/* --- Crafteo y Reforjas --- */
QFrame#CraftItemCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #13141c, stop:1 #0a0b10);
    border: 2px solid #5b5e6b;
    border-radius: 10px;
}

QFrame#CraftBenchSlot {
    background-color: #0e0f17;
    border: 1.5px dashed #4f422e;
    border-radius: 9px;
}

QFrame#CraftTooltipBox {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #181722, stop:1 #0f1018);
    border: 1px solid #6e552c;
    border-radius: 9px;
}

/* --- Cabecera Minimalista, Menús, Scrollbars finas y Status Bar Pro --- */
QFrame#ModeSegmented {
    background-color: #0e0f16;
    border: 1px solid #352e23;
    border-radius: 8px;
}

QFrame#ModeSegmented QPushButton {
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 11.5px;
    font-weight: 700;
    color: #a9a192;
}

QFrame#ModeSegmented QPushButton:hover {
    color: #f3ede0;
    background-color: rgba(255, 255, 255, 0.06);
}

QFrame#ModeSegmented QPushButton:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3f2f18, stop:1 #281d0f);
    color: #ffd98a;
    border: 1px solid #c9973e;
}

QMenu {
    background-color: #141520;
    border: 1px solid #4a3921;
    border-radius: 8px;
    padding: 5px;
    color: #ece5d8;
    font-size: 12px;
}

QMenu::item {
    padding: 6px 14px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #2f2518;
    color: #ffd98a;
}

QMenu::separator {
    height: 1px;
    background: #2f2a22;
    margin: 4px 8px;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #3d3426;
    min-height: 28px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #8c6a2b;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0px;
}

QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 2px;
}

QScrollBar::handle:horizontal {
    background: #3d3426;
    min-width: 28px;
    border-radius: 4px;
}

QScrollBar::handle:horizontal:hover {
    background: #8c6a2b;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
    width: 0px;
}

QStatusBar {
    background-color: #0b0c12;
    border-top: 1px solid #262119;
    color: #a9a192;
    font-size: 11px;
}

QStatusBar::item {
    border: none;
}

QSizeGrip {
    background: transparent;
    width: 14px;
    height: 14px;
}
"""
