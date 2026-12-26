"""Clean professional Qt stylesheet for the desktop application."""

APP_STYLESHEET = """
QMainWindow, QDialog, QWidget {
    background-color: #f5f7fa;
    color: #1f2937;
    font-family: "Segoe UI";
    font-size: 10pt;
}
QFrame#HeaderBar {
    background-color: #0f172a;
    color: #f8fafc;
    border-bottom: 2px solid #1e40af;
}
QFrame#HeaderBar QLabel {
    background-color: transparent;
    color: #f8fafc;
}
QFrame#CardPanel {
    background-color: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 6px;
}
QFrame#CardPanel QLabel {
    background-color: transparent;
}
QLineEdit, QPlainTextEdit, QComboBox, QDateEdit {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 6px 8px;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus {
    border: 1px solid #2563eb;
}
QPushButton {
    background-color: #e2e8f0;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #cbd5e1;
}
QPushButton:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
}
QPushButton#PrimaryButton {
    background-color: #1d4ed8;
    color: #ffffff;
    border: 1px solid #1e40af;
}
QPushButton#PrimaryButton:hover {
    background-color: #1e40af;
}
QPushButton#PrimaryButton:disabled {
    background-color: #93c5fd;
    border-color: #93c5fd;
}
QPushButton#DangerButton {
    background-color: #b91c1c;
    color: #ffffff;
    border: 1px solid #991b1b;
}
QPushButton#DangerButton:hover {
    background-color: #991b1b;
}
QTableView {
    background-color: #ffffff;
    alternate-background-color: #f8fafc;
    border: 1px solid #cbd5e1;
    gridline-color: #e2e8f0;
    selection-background-color: #dbeafe;
    selection-color: #0f172a;
}
QHeaderView::section {
    background-color: #f1f5f9;
    color: #334155;
    padding: 6px 8px;
    border: none;
    border-right: 1px solid #e2e8f0;
    border-bottom: 1px solid #cbd5e1;
    font-weight: 600;
}
QLabel#ErrorLabel {
    color: #b91c1c;
    font-weight: 600;
}
QLabel#InfoBanner {
    background-color: #fef3c7;
    color: #92400e;
    border: 1px solid #fcd34d;
    border-radius: 4px;
    padding: 6px 10px;
}
"""
