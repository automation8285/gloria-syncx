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
    "synced": ("Live · up to date", SUCCESS, "#ECFDF3"),
    "syncing": ("Syncing", ACCENT, ACCENT_SOFT),
    "active": ("Active", ACCENT, ACCENT_SOFT),
    "pending": ("Live · starting", ACCENT, ACCENT_SOFT),
    "continuing": ("Live · copying in parts", ACCENT, ACCENT_SOFT),
    "low_space": ("Waiting · low disk space", WARNING, "#FFF7ED"),
    "paused": ("Paused", WARNING, "#FFF7ED"),
    "drive_disconnected": ("Drive disconnected", WARNING, "#FFF7ED"),
    "permission_denied": ("Permission denied", ERROR, "#FEF2F2"),
    "conflict": ("Conflict", WARNING, "#FFF7ED"),
    "error": ("Error", ERROR, "#FEF2F2"),
}

QSS = f"""
* {{ font-family: "{FONT}"; color: {TEXT}; }}
QDialog {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #E6F4F2, stop:0.55 #F1F6FB, stop:1 #E8EEF8); }}
QMainWindow {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QFrame#Card {{ background: rgba(255,255,255,0.62); border: 1px solid rgba(255,255,255,0.95); border-radius: 18px; }}
QFrame#TopBar {{ background: rgba(255,255,255,0.55); border-bottom: 1px solid rgba(255,255,255,0.9); }}
QLabel#Brand {{ font-size: 20px; font-weight: 700; color: {ACCENT}; }}
QLabel#SubBrand {{ font-size: 13px; color: {MUTED}; }}
QLabel#CardTitle {{ font-size: 12px; font-weight: 600; color: {MUTED}; letter-spacing: 0.5px; }}
QLabel#CardValue {{ font-size: 18px; font-weight: 700; }}
QLabel#Muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#H1 {{ font-size: 24px; font-weight: 700; }}
QLabel#Error {{ color: {ERROR}; font-size: 12px; }}
QLabel#Ok {{ color: {SUCCESS}; font-size: 12px; }}
QPushButton {{ background: rgba(255,255,255,0.7); border: 1px solid rgba(20,40,63,0.10); border-radius: 10px; padding: 8px 16px; font-size: 13px; }}
QPushButton:hover {{ background: rgba(255,255,255,0.95); border-color: #CBD5E1; }}
QPushButton:disabled {{ color: #94A3B8; background: #F8FAFC; }}
QPushButton#Primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #14918A, stop:1 {ACCENT_DARK}); color: white; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {ACCENT_DARK}; }}
QPushButton#Primary:disabled {{ background: #94A3B8; border-color: #94A3B8; }}
QPushButton#Danger {{ color: {ERROR}; }}
QPushButton#Link {{ border: none; color: {ACCENT}; padding: 4px 8px; }}
QLineEdit, QComboBox {{ background: rgba(255,255,255,0.8); border: 1px solid rgba(20,40,63,0.10); border-radius: 10px; padding: 7px 10px; font-size: 13px; selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; outline: none; selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; }}
QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 8px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QTableWidget {{ background: rgba(255,255,255,0.62); border: 1px solid rgba(255,255,255,0.95); border-radius: 18px; gridline-color: transparent; font-size: 13px; selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; alternate-background-color: rgba(255,255,255,0.35); }}
QTableWidget QWidget {{ background: transparent; }}
QTableWidget QProgressBar {{ background: rgba(20,40,63,0.08); }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; color: {MUTED}; font-size: 12px; font-weight: 600; border: none; border-bottom: 1px solid {BORDER}; padding: 8px; }}
QProgressBar {{ background: rgba(20,40,63,0.08); border: none; border-radius: 4px; height: 8px; text-align: center; font-size: 1px; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QListWidget {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; font-size: 14px; padding: 6px; }}
QListWidget::item {{ padding: 0px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QMenu {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; }}
QCheckBox {{ font-size: 13px; }}
"""
