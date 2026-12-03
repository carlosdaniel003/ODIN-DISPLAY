"""Paint normalized masks on the exact cropped frame that was evaluated."""
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QPen


def mask_rect(fitted,roi):
    x,y,w,h = roi
    return QRectF(fitted.x()+x*fitted.width(),fitted.y()+y*fitted.height(),
                  w*fitted.width(),h*fitted.height())


def paint_masks(painter,fitted,masks):
    painter.save()
    painter.setClipRect(fitted)
    for mask in masks:
        rect = mask_rect(fitted,mask.roi)
        color = QColor(mask.color)
        fill = QColor(color)
        fill.setAlpha(40)
        painter.fillRect(rect,fill)
        painter.setPen(QPen(color,2))
        painter.drawRect(rect)
        # Short ID and reason; the exact mask remains visible underneath.
        text = mask.label
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text)+6
        height = metrics.height()+4
        x = max(fitted.left(),min(rect.left(),fitted.right()-width))
        y = max(fitted.top(),rect.top()-height)
        painter.fillRect(QRectF(x,y,width,height),QColor(2,6,23,225))
        painter.setPen(QPen(color))
        painter.drawText(QPointF(x+3,y+2+metrics.ascent()),text)
    painter.restore()
