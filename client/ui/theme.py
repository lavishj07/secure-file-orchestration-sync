DARK_QSS = """
QWidget { background: #0f1219; color: #e8edf7; font-family: 'Inter', 'SF Pro Text', 'Segoe UI', sans-serif; font-size: 13px; }
QMainWindow, QDialog { background: #0f1219; }
QFrame#Sidebar { background: #151922; border-right: 1px solid #232a38; }
QFrame#Topbar { background: #151922; border-bottom: 1px solid #232a38; }
QFrame#Card { background: #181d28; border: 1px solid #232a38; border-radius: 16px; }
QPushButton { background: #3b82f6; color: white; border: none; border-radius: 10px; padding: 9px 16px; font-weight: 600; }
QPushButton:hover { background: #60a5fa; }
QPushButton:disabled { background: #2a3344; color: #8b95a8; }
QPushButton#ghost { background: transparent; color: #c5d0e6; border: 1px solid #2c3548; }
QPushButton#danger { background: #ef4444; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: #10141c; border: 1px solid #2c3548; border-radius: 10px; padding: 8px 10px; color: #e8edf7; }
QLineEdit:focus { border: 1px solid #3b82f6; }
QListWidget, QTreeWidget, QTableWidget { background: #121722; border: 1px solid #232a38; border-radius: 12px; }
QHeaderView::section { background: #151922; color: #9aa6bd; border: none; padding: 8px; }
QLabel#muted { color: #8b95a8; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#brand { font-size: 15px; font-weight: 700; letter-spacing: 0.4px; }
QProgressBar { background: #1c2330; border: none; border-radius: 8px; height: 8px; text-align: center; }
QProgressBar::chunk { background: #22c55e; border-radius: 8px; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #2c3548; border-radius: 5px; }
QToolTip { background: #10141c; color: #e8edf7; border: 1px solid #2c3548; }
"""

LIGHT_QSS = """
QWidget { background: #f6f7fb; color: #1b2433; font-family: 'Inter', 'SF Pro Text', 'Segoe UI', sans-serif; font-size: 13px; }
QMainWindow, QDialog { background: #f6f7fb; }
QFrame#Sidebar { background: #ffffff; border-right: 1px solid #e6eaf2; }
QFrame#Topbar { background: #ffffff; border-bottom: 1px solid #e6eaf2; }
QFrame#Card { background: #ffffff; border: 1px solid #e6eaf2; border-radius: 16px; }
QPushButton { background: #2563eb; color: white; border: none; border-radius: 10px; padding: 9px 16px; font-weight: 600; }
QPushButton:hover { background: #1d4ed8; }
QPushButton:disabled { background: #dbe3f0; color: #7b879a; }
QPushButton#ghost { background: transparent; color: #334155; border: 1px solid #d5dce8; }
QPushButton#danger { background: #dc2626; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: #ffffff; border: 1px solid #d5dce8; border-radius: 10px; padding: 8px 10px; }
QListWidget, QTreeWidget, QTableWidget { background: #ffffff; border: 1px solid #e6eaf2; border-radius: 12px; }
QHeaderView::section { background: #f8fafc; color: #64748b; border: none; padding: 8px; }
QLabel#muted { color: #64748b; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#brand { font-size: 15px; font-weight: 700; }
QProgressBar { background: #e8eef8; border: none; border-radius: 8px; }
QProgressBar::chunk { background: #16a34a; border-radius: 8px; }
"""
