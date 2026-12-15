"""Colours, fonts and the application style sheet."""

from __future__ import annotations

import sys

BG = "#F4F7FA"
CARD = "#FFFFFF"
ACCENT = "#0F766E"
ACCENT_DARK = "#0B5F59"
ACCENT_SOFT = "#E6F4F2"
TEXT = "#14283F"
MUTED = "#64748B"
SUCCESS = "#16A34A"
WARNING = "#D97706"
ERROR = "#DC2626"
BORDER = "#E2E8F0"

FONT = "Segoe UI" if sys.platform == "win32" else (".AppleSystemUIFont" if sys.platform == "darwin" else "Inter")

STATUS_STYLE = {
    # status: (label, text colour, background)
    "synced": ("Already synced", SUCCESS, "#ECFDF3"),
    "syncing": ("Syncing", ACCENT, ACCENT_SOFT),
    "active": ("Active", ACCENT, ACCENT_SOFT),
    "pending": ("Pending", MUTED, "#F1F5F9"),
    "paused": ("Paused", WARNING, "#FFF7ED"),
    "drive_disconnected": ("Drive disconnected", WARNING, "#FFF7ED"),
    "permission_denied": ("Permission denied", ERROR, "#FEF2F2"),
    "conflict": ("Conflict", WARNING, "#FFF7ED"),
    "error": ("Error", ERROR, "#FEF2F2"),
}

QSS = f"""
* {{ font-family: "{FONT}"; color: {TEXT}; }}
QMainWindow, QDialog, QWidget#Root {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QFrame#Card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#TopBar {{ background: {CARD}; border-bottom: 1px solid {BORDER}; }}
QLabel#Brand {{ font-size: 20px; font-weight: 700; color: {ACCENT}; }}
QLabel#SubBrand {{ font-size: 13px; color: {MUTED}; }}
QLabel#CardTitle {{ font-size: 12px; font-weight: 600; color: {MUTED}; letter-spacing: 0.5px; }}
QLabel#CardValue {{ font-size: 18px; font-weight: 700; }}
QLabel#Muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#H1 {{ font-size: 24px; font-weight: 700; }}
QLabel#Error {{ color: {ERROR}; font-size: 12px; }}
QLabel#Ok {{ color: {SUCCESS}; font-size: 12px; }}
QPushButton {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 8px 16px; font-size: 13px; }}
QPushButton:hover {{ background: #F8FAFC; border-color: #CBD5E1; }}
QPushButton:disabled {{ color: #94A3B8; background: #F8FAFC; }}
QPushButton#Primary {{ background: {ACCENT}; color: white; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {ACCENT_DARK}; }}
QPushButton#Primary:disabled {{ background: #94A3B8; border-color: #94A3B8; }}
QPushButton#Danger {{ color: {ERROR}; }}
QPushButton#Link {{ border: none; color: {ACCENT}; padding: 4px 8px; }}
QLineEdit, QComboBox {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 10px; font-size: 13px; selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; outline: none; selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; }}
QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 8px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QTableWidget {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; gridline-color: transparent; font-size: 13px; selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; alternate-background-color: #FAFCFD; }}
QHeaderView::section {{ background: {CARD}; color: {MUTED}; font-size: 12px; font-weight: 600; border: none; border-bottom: 1px solid {BORDER}; padding: 8px; }}
QProgressBar {{ background: #EEF2F6; border: none; border-radius: 4px; height: 8px; text-align: center; font-size: 1px; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QListWidget {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; font-size: 14px; padding: 6px; }}
QListWidget::item {{ padding: 0px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; }}
QCheckBox {{ font-size: 13px; }}
"""
