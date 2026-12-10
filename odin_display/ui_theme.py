"""Shared, restrained ODIN AOI visual identity."""
INK = "#e4eff5"
MUTED = "#9fb6c3"
CYAN = "#63cde7"
BACKGROUND = "#061019"
PANEL = "#0a1b28"
EDGE = "#326276"
PREVIEW = "#040a10"
PANEL_STYLE = ("background:qlineargradient(x1:0,y1:0,x2:0,y2:1,"
               "stop:0 #112c3b,stop:0.12 #0b1e2b,stop:0.92 #0a1b28,stop:1 #0e2330);"
               "border:1px solid #326276;border-radius:5px;")
SECTION_STYLE = ("color:#e4eff5;font-weight:700;font-size:13px;"
                 "border-bottom:1px solid #254657;padding-bottom:4px;")
STYLE = """
QMainWindow, QWidget { background:#061019; color:#e4eff5; font-family:'Segoe UI'; font-size:13px; }
QFrame#header { background:#07121b; border-bottom:1px solid #326276; }
QFrame#toolbar, QFrame#cameraPanel, QFrame#footer, QFrame#neuralPanel, QFrame#segmentView {
""" + PANEL_STYLE + """
}
QFrame QLabel { background:transparent; }
QLabel#brand { font-family:Georgia; font-size:25px; font-weight:700; color:#f4f8fa; }
QLabel#subtitle { color:#b8cfda; font-size:10px; font-weight:600; }
QLabel#details { color:#9fb6c3; font-size:12px; }
QLabel#status { color:#63cde7; font-weight:600; }
QLabel#sectionTitle { """ + SECTION_STYLE + """ }
QLabel#placeholder { background:#040a10; color:#9fb6c3; font-size:16px; }
QPushButton, QComboBox, QDoubleSpinBox {
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #17374a,stop:0.42 #102939,stop:1 #0a1c29);
    border:1px solid #365a6d; border-radius:4px; padding:5px 10px;
}
QPushButton:hover { background:#173d50; border-color:#63cde7; }
QPushButton:disabled { color:#708796; background:#0b1b27; border-color:#293e4b; }
QPushButton#open:enabled {
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #227b99,stop:0.48 #12475d,stop:1 #17617a);
    border:1px solid #63cde7;
}
QComboBox QAbstractItemView { background:#0a1b28; selection-background-color:#16536a; }
QScrollArea#workspaceScroll, QScrollArea#cameraSettingsScroll, QWidget#workspace, QWidget#settingsBody {
    background:transparent; border:0;
}
QScrollBar:vertical { background:#061019; width:10px; margin:0; }
QScrollBar::handle:vertical { background:#326276; min-height:24px; border-radius:3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QSlider::groove:horizontal { height:5px; background:#142d3c; border:1px solid #326276; }
QSlider::handle:horizontal { width:13px; margin:-5px 0; background:#63cde7; border-radius:3px; }
"""
