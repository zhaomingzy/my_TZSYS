APP_STYLE = '''
QWidget { font-family: "Segoe UI", "Microsoft YaHei UI"; color: #1C1C1E; }
QMainWindow, QWidget#canvas { background: #F2F2F7; }
QFrame#sidebar, QFrame#topbar, QFrame#card, QFrame#detailCard { background: #FFFFFF; border: 1px solid #E5E5EA; border-radius: 14px; }
QFrame#topbar { border-radius: 14px; }
QLabel#appTitle { font-size: 20px; font-weight: 700; }
QLabel#pageTitle { font-size: 24px; font-weight: 700; }
QLabel#muted { color: #6C6C70; }
QLabel#metricValue { font-size: 24px; font-weight: 700; color: #1C1C1E; }
QLabel#metricLabel { color: #6C6C70; font-size: 12px; }
QLabel#sidebarCaption { color: #8E8E93; font-size: 11px; font-weight: 700; }
QPushButton { background: transparent; color: #007AFF; border: 0; border-radius: 9px; padding: 8px 11px; font-weight: 600; }
QPushButton:hover { background: #F2F2F7; }
QPushButton#primary { background: #007AFF; color: white; padding: 9px 14px; }
QPushButton#primary:hover { background: #0066D6; }
QPushButton#danger { background: #FFF0EF; color: #FF3B30; }
QPushButton#nav { color: #1C1C1E; text-align: left; padding: 10px 12px; icon-size: 17px; }
QPushButton#nav:checked { background: #E5F0FF; color: #007AFF; }
QLineEdit, QComboBox, QDateEdit, QTextEdit { background: #F2F2F7; border: 1px solid transparent; border-radius: 8px; padding: 8px; selection-background-color: #DCEBFF; }
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTextEdit:focus { border-color: #007AFF; background: white; }
QTableView { background: white; border: 1px solid #E5E5EA; border-radius: 10px; gridline-color: #E5E5EA; selection-background-color: #DCEBFF; selection-color: #1C1C1E; }
QTableView::item { padding: 5px 8px; border-bottom: 1px solid #F2F2F7; }
QHeaderView::section { background: #F2F2F7; color: #6C6C70; border: 0; border-bottom: 1px solid #E5E5EA; padding: 9px; font-weight: 600; }
QScrollBar:vertical { width: 10px; background: transparent; } QScrollBar::handle:vertical { background: #C7C7CC; border-radius: 5px; min-height: 30px; }
'''
