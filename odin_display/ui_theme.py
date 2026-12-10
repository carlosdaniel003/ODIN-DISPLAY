"""ODIN AOI-inspired visual tokens; no inspection or capture dependencies."""
INK = "#dceaf2"
MUTED = "#9bb2c1"
CYAN = "#64d4ed"
BACKGROUND = "#07111c"
PANEL = "#0c1d2a"
EDGE = "#315e71"
PREVIEW = "#040a10"
PANEL_STYLE = ("background:qlineargradient(x1:0,y1:0,x2:0,y2:1,"
               "stop:0 #102c3b,stop:0.18 #0c1d2a,stop:1 #0a1925);"
               "border:1px solid #315e71;border-radius:7px;")
STYLE = """
QMainWindow, QWidget { background:#07111c; color:#dceaf2; font-family:'Segoe UI'; font-size:13px; }
QFrame#header { background:#091823; border-bottom:1px solid #39748a; }
QFrame#toolbar, QFrame#cameraPanel, QFrame#diagnostic, QFrame#footer,
QFrame#neuralPanel, QFrame#segmentView {
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #102c3b,stop:0.18 #0c1d2a,stop:1 #0a1925);
    border:1px solid #315e71; border-radius:7px;
}
QFrame QLabel { background:transparent; }
QLabel#brand { font-family:Georgia; font-size:25px; font-weight:700; color:#f1f5f9; }
QLabel#subtitle, QLabel#details { color:#9bb2c1; font-size:12px; }
QLabel#status, QLabel#sectionTitle { color:#64d4ed; font-weight:600; }
QLabel#placeholder { background:#040a10; color:#9bb2c1; font-size:16px; }
QPushButton, QComboBox {
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1b394a,stop:1 #0b1d2a);
    border:1px solid #3a6275; border-radius:5px; padding:5px 10px;
}
QPushButton:hover { background:#214b60; border-color:#64d4ed; }
QPushButton:disabled { color:#738a99; background:#10212c; border-color:#2b4352; }
QPushButton#open:enabled { background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #14617c,stop:1 #103143); border-color:#54bbd9; }
QComboBox QAbstractItemView { background:#102431; selection-background-color:#16536a; }
QScrollArea#workspaceScroll, QWidget#workspace { background:transparent; border:0; }
QScrollBar:vertical { background:#07111c; width:10px; margin:0; }
QScrollBar::handle:vertical { background:#315e71; min-height:24px; border-radius:4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
"""
