"""Native-coordinate rectangle editing on a letterboxed photograph."""
from math import floor,ceil
from PyQt6.QtCore import Qt,QRectF,QPointF,pyqtSignal
from PyQt6.QtGui import QColor,QPainter,QPen,QFont
from PyQt6.QtWidgets import QWidget

COLORS={"unknown":"#64748b","lit":"#4ade80","off":"#94a3b8",
        "missing":"#fbbf24","extra":"#f87171","visible":"#38bdf8","dark":"#a78bfa"}


class AnnotationCanvas(QWidget):
    drawn=pyqtSignal(object)
    picked=pyqtSignal(str)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumSize(480,220)
        self.image=self.draft=None
        self.selected=""
        self.show_all=True
        self.start=self.end=None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def set_photo(self,image,draft):
        self.image,self.draft=image,draft
        self.start=self.end=None
        self.update()

    def fitted(self):
        if self.image is None or self.image.isNull():
            return QRectF()
        scale=min(self.width()/self.image.width(),self.height()/self.image.height())
        w,h=self.image.width()*scale,self.image.height()*scale
        return QRectF((self.width()-w)/2,(self.height()-h)/2,w,h)

    def native(self,point,clamp=False):
        area=self.fitted()
        if area.isEmpty() or (not clamp and not area.contains(point)):
            return None
        x=(point.x()-area.x())/area.width()*self.image.width()
        y=(point.y()-area.y())/area.height()*self.image.height()
        return QPointF(max(0,min(self.image.width(),x)),max(0,min(self.image.height(),y)))

    def projected(self,rect):
        area=self.fitted()
        x,y,w,h=rect
        sx,sy=area.width()/self.image.width(),area.height()/self.image.height()
        return QRectF(area.x()+x*sx,area.y()+y*sy,w*sx,h*sy)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#020617"))
        if self.image is None or self.image.isNull():
            p.setPen(QColor("#94a3b8"))
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Nenhuma fotografia disponível")
            return
        area=self.fitted()
        p.drawImage(area,self.image)
        p.setClipRect(area)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(QFont("Segoe UI",9))
        if self.draft is not None:
            for name,mark in self.draft.marks.items():
                if not self.show_all and mark.state in ("off","dark","unknown") and name!=self.selected:
                    continue
                box=self.projected(mark.rect)
                color=QColor(COLORS[mark.state])
                pen=QPen(color,2.5 if name==self.selected else 1.4)
                if mark.origin=="suggested" and not self.draft.confirmed:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(box)
                label=QRectF(box.x(),max(area.y(),box.y()-15),max(28,box.width()),15)
                p.fillRect(label,QColor("#101827"))
                p.drawText(label,Qt.AlignmentFlag.AlignCenter,name)
        if self.start is not None and self.end is not None:
            p.setPen(QPen(QColor("#ffffff"),2,Qt.PenStyle.DashLine))
            r=QRectF(self.start,self.end).normalized()
            p.drawRect(self.projected((r.x(),r.y(),r.width(),r.height())))

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.draft is not None:
            self.start=self.native(event.position())
            self.end=self.start
            self.update()

    def mouseMoveEvent(self,event):
        if self.start is not None:
            self.end=self.native(event.position(),True)
            self.update()

    def mouseReleaseEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or self.start is None:
            return
        end=self.native(event.position(),True)
        r=QRectF(self.start,end).normalized()
        point=self.start
        self.start=self.end=None
        if r.width()>=3 and r.height()>=3:
            x,y=floor(r.left()),floor(r.top())
            self.drawn.emit((x,y,ceil(r.right())-x,ceil(r.bottom())-y))
        elif self.draft is not None:
            candidates=[(w*h,name) for name,mark in self.draft.marks.items()
                        for x,y,w,h in (mark.rect,) if QRectF(x,y,w,h).contains(point)]
            if candidates:
                self.picked.emit(min(candidates)[1])
        self.update()
