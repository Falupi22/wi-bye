"""Follows the OS light/dark setting; one accent colour; visible keyboard focus everywhere."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#2563eb"
STATE_COLORS = {"online": "#16a34a", "connecting": "#d97706", "searching": "#dc2626", "idle": "#6b7280"}
# Soft background of the status card, per state and colour scheme.
STATE_TINTS = {
    "light": {"online": "#ecfdf3", "connecting": "#fff7e6", "searching": "#fef2f2", "idle": "#eef2ff"},
    "dark": {"online": "#0f2a1d", "connecting": "#2b2111", "searching": "#2c1517", "idle": "#1b2140"},
}

_QSS = """
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 10.5pt; }}
QLabel#title {{ font-size: 19pt; font-weight: 700; }}
QLabel#sectionTitle {{ font-size: 12pt; font-weight: 600; }}
QLabel#hint {{ color: {muted}; }}
QLabel#heroTitle {{ font-size: 14pt; font-weight: 700; }}
QLabel#heroFace {{ font-size: 24pt; min-width: 56px; max-width: 56px; min-height: 56px; max-height: 56px;
                   border-radius: 28px; background: {card}; }}
QLabel#statusChip {{ border-radius: 11px; padding: 3px 12px; color: white; font-weight: 600; }}
QFrame#hero {{ border-radius: 16px; }}
QFrame#card {{ background: {card}; border: 1px solid {border}; border-radius: 16px; }}
QListWidget {{ border: none; background: transparent; outline: 0; }}
QListWidget::item {{ padding: 10px 10px; border-radius: 10px; margin: 1px 0; }}
QListWidget::item:selected {{ background: {accent}; color: white; }}
QListWidget::item:hover:!selected {{ background: {hover}; }}
QPushButton {{ padding: 7px 14px; border-radius: 10px; border: 1px solid {border}; background: {card}; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:disabled {{ color: {muted}; }}
QPushButton#primary {{ background: {accent}; color: white; border: none; padding: 11px 18px; font-weight: 600;
                       font-size: 11pt; border-radius: 12px; }}
QPushButton#primary:hover {{ background: #1d4ed8; }}
QPushButton#primary:checked {{ background: {pause}; color: {text}; border: 1px solid {border}; }}
QPushButton:focus, QListWidget:focus, QLineEdit:focus, QComboBox:focus {{ border: 2px solid {accent}; }}
QLineEdit, QComboBox {{ padding: 7px; border-radius: 10px; border: 1px solid {border}; background: {base}; }}
QStatusBar {{ color: {muted}; }}
"""


def is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    dark = is_dark()
    palette = QPalette()
    if dark:
        colors = dict(window="#0f172a", base="#1e293b", text="#f8fafc", card="#1e293b",
                      border="#334155", hover="#334155", muted="#a3b1c6", pause="#334155")
    else:
        colors = dict(window="#f5f7fb", base="#ffffff", text="#0f172a", card="#ffffff",
                      border="#dbe2ec", hover="#eef2f8", muted="#4b5563", pause="#ffffff")
    palette.setColor(QPalette.Window, QColor(colors["window"]))
    palette.setColor(QPalette.Base, QColor(colors["base"]))
    palette.setColor(QPalette.AlternateBase, QColor(colors["card"]))
    palette.setColor(QPalette.Button, QColor(colors["card"]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(role, QColor(colors["text"]))
    palette.setColor(QPalette.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.HighlightedText, QColor("white"))
    palette.setColor(QPalette.PlaceholderText, QColor(colors["muted"]))
    app.setPalette(palette)
    app.setStyleSheet(_QSS.format(accent=ACCENT, **colors))
