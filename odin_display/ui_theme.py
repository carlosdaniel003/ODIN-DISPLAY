"""ODIN DISPLAY: restrained warm gold palette inspired by Tron Legacy."""
INK = "#f4efdd"
MUTED = "#c7bb9b"
CYAN = "#ffd84d"  # Historical accent token; gold in ODIN DISPLAY.
BACKGROUND = "#080909"
PANEL = "#14120e"
EDGE = "#806924"
PREVIEW = "#050504"
PANEL_STYLE = ("background:qlineargradient(x1:0,y1:0,x2:0,y2:1,"
               "stop:0 #251e10,stop:0.12 #19160e,stop:0.92 #14120e,stop:1 #201a0e);"
               "border:1px solid #806924;border-radius:5px;")
SECTION_STYLE = ("color:#f4efdd;font-weight:700;font-size:13px;"
                 "border-bottom:1px solid #59491f;padding-bottom:4px;")
STYLE = """
QMainWindow, QWidget { background:#080909; color:#f4efdd; font-family:'Segoe UI'; font-size:13px; }
QFrame#header { background:#0d0c09; border-bottom:1px solid #806924; }
QFrame#toolbar, QFrame#cameraPanel, QFrame#footer, QFrame#neuralPanel, QFrame#segmentView {
""" + PANEL_STYLE + """
}
QFrame QLabel { background:transparent; }
QLabel#brand { font-family:Georgia; font-size:25px; font-weight:700; color:#f8f4e7; }
QLabel#subtitle { color:#d4c8a7; font-size:10px; font-weight:600; }
QLabel#details { color:#c7bb9b; font-size:12px; }
QLabel#status { color:#ffd84d; font-weight:600; }
QLabel#sectionTitle { """ + SECTION_STYLE + """ }
QLabel#placeholder { background:#050504; color:#c7bb9b; font-size:16px; }
QPushButton, QComboBox, QDoubleSpinBox {
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #30260e,stop:0.42 #221b0b,stop:1 #16130b);
    border:1px solid #806924; border-radius:4px; padding:5px 10px;
}
QPushButton:hover { background:#3b2d10; border-color:#ffd84d; }
QPushButton:disabled { color:#8d846e; background:#17140e; border-color:#40351b; }
QPushButton#open:enabled {
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #8c6918,stop:0.48 #59420e,stop:1 #725416);
    border:1px solid #ffd84d;
}
QComboBox QAbstractItemView { background:#14120e; selection-background-color:#67501a; }
QScrollArea#workspaceScroll, QScrollArea#cameraSettingsScroll, QWidget#workspace, QWidget#settingsBody {
    background:transparent; border:0;
}
QScrollBar:vertical { background:#080909; width:10px; margin:0; }
QScrollBar::handle:vertical { background:#806924; min-height:24px; border-radius:3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QSlider::groove:horizontal { height:5px; background:#2b230e; border:1px solid #806924; }
QSlider::handle:horizontal { width:13px; margin:-5px 0; background:#ffd84d; border-radius:3px; }
"""
