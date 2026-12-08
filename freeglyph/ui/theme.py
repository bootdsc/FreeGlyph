"""Colours and the Qt stylesheet."""
from __future__ import annotations

from dataclasses import dataclass

ACCENTS = {
    "Volt": "#F2EE2E",
    "Signal": "#FF5A1F",
    "Ice": "#7FE3F0",
    "Synth": "#FF2BD6",
}


@dataclass
class Theme:
    dark: bool = False
    accent: str = ACCENTS["Volt"]

    @property
    def synth(self) -> bool:
        """Dark theme + the Synth accent switches the whole app to a synthwave palette."""
        return self.dark and self.accent.upper() == ACCENTS["Synth"]

    @property
    def bg(self):        return "#140530" if self.synth else ("#141414" if self.dark else "#E4E2DC")
    @property
    def canvas(self):    return "#0B0221" if self.synth else ("#1B1B1B" if self.dark else "#ECEBE6")
    @property
    def ink(self):       return "#F6F0FF" if self.synth else ("#F1F0EA" if self.dark else "#141414")
    @property
    def panel(self):     return "#0B0221" if self.synth else ("#0F0F0F" if self.dark else "#151515")
    @property
    def panel_ink(self): return "#F1F0EA"
    @property
    def grid(self):      return "#34186B" if self.synth else ("#3A3A3A" if self.dark else "#C9C7BF")
    @property
    def grid_strong(self): return "#2DE2E6" if self.synth else ("#5A5A5A" if self.dark else "#9C9A92")
    @property
    def muted(self):     return "#9A86C8" if self.synth else "#8A887F"
    @property
    def counter_tint(self): return "#170840" if self.synth else ("#222222" if self.dark else "#E0DED6")
    @property
    def side(self):      return self.accent

    def stylesheet(self) -> str:
        a, bg, ink, panel, pink = self.accent, self.bg, self.ink, self.panel, self.panel_ink
        return f"""
* {{ font-family: 'Bahnschrift', 'Segoe UI', sans-serif; font-size: 12px; }}
QMainWindow, #central {{ background: {bg}; }}
#central QLabel {{ color: {ink}; }}
QToolTip {{ background: {panel}; color: {pink}; border: 1px solid {a}; padding: 4px; }}
#side {{ background: {a}; }}
#side QLabel {{ color: #141414; }}
#side QLabel#h2, #right QLabel#h2 {{ font-size: 18px; font-weight: 600; }}
#right {{ background: {bg}; }}
#right QLabel {{ color: {ink}; }}
#dark {{ background: {panel}; border-radius: 0px; }}
#dark QLabel {{ color: {pink}; }}
#editorFrame {{ background: {self.canvas}; border: 2px solid {ink}; }}
#topbar {{ background: {panel}; }}
#topbar QLabel {{ color: {pink}; }}
#toolbar {{ background: {panel}; }}
QLabel#small {{ font-size: 10px; color: {self.muted}; }}
QLabel#section {{ background: {panel}; color: {pink}; padding: 2px 6px; font-weight: 600; }}
#side QLabel#section {{ background: #141414; color: {a}; }}
QPushButton {{
    background: #141414; color: #F1F0EA; border: none; padding: 5px 10px;
    border-bottom-right-radius: 6px;
}}
QPushButton:hover {{ background: #2C2C2C; }}
QPushButton:pressed {{ background: {a}; color: #141414; }}
QPushButton:checked {{ background: {a}; color: #141414; }}
QPushButton:disabled {{ background: #555; color: #999; }}
QPushButton#accent {{ background: {a}; color: #141414; }}
QPushButton#accent:hover {{ background: #FFFFFF; }}
QPushButton#danger {{ background: {a}; color: #141414; }}
#topbar QPushButton {{ background: #2A2A2A; padding: 3px 8px; }}
#topbar QPushButton:checked {{ background: {a}; color: #141414; }}
QLineEdit, QComboBox, QSpinBox {{
    background: transparent; border: none; border-bottom: 2px solid #141414;
    padding: 3px 2px; color: #141414; font-size: 14px;
}}
#right QLineEdit {{ color: {ink}; border-bottom: 2px solid {ink}; }}
#right #dark QLineEdit, #toolbar QLineEdit {{ color: {pink}; border-bottom: 2px solid {pink}; }}
QLineEdit:disabled {{ color: {self.muted}; }}
QComboBox {{ background: #141414; color: {a}; border: none; padding: 5px 8px; font-weight: 600; }}
QComboBox QAbstractItemView {{ background: #141414; color: #F1F0EA; selection-background-color: {a}; selection-color: #141414; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border: none; }}
QListWidget::item:selected {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: #141414; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; }}
QScrollBar::handle:horizontal {{ background: #141414; min-width: 30px; }}
QCheckBox {{ color: {ink}; }}
#dark QCheckBox {{ color: {pink}; }}
QMenu {{ background: #141414; color: #F1F0EA; border: 1px solid {a}; }}
QMenu::item:selected {{ background: {a}; color: #141414; }}
QStatusBar {{ background: {panel}; color: {pink}; }}
QDialog {{ background: {bg}; }}
QMessageBox QLabel, QDialog QLabel {{ color: {ink}; }}
QDialog QLineEdit, QDialog QDoubleSpinBox, QDialog QSpinBox {{
    color: {ink}; background: transparent; border: none; border-bottom: 2px solid {ink}; padding: 4px 2px; font-size: 14px;
}}
"""
