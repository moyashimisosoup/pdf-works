"""Physical-mm paper canvas: one gesture commits one set of numeric controls."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget


class GeometryCanvas(QWidget):
    crop_changed = Signal(object)
    offset_changed = Signal(float,float)

    def __init__(self, mode, parent=None):
        super().__init__(parent)
        self.mode=mode
        self.pix=QPixmap()
        self.size_mm=None
        self.crop=[0.,0.,0.,0.]
        self.start=None
        self.end=None
        self.message="画像を読み込んでください"
        self.setMinimumSize(260,280)

    def set_image(self,pix,size_mm):
        self.pix=pix
        self.size_mm=tuple(size_mm)
        self.start=self.end=None
        self.update()

    def clear(self,message):
        self.pix=QPixmap()
        self.size_mm=None
        self.start=self.end=None
        self.message=message
        self.update()

    def paper_rect(self):
        if self.pix.isNull() or not self.size_mm:
            return QRectF()
        w,h=self.size_mm
        k=min(max(1,self.width()-24)/w,max(1,self.height()-24)/h)
        return QRectF((self.width()-w*k)/2,(self.height()-h*k)/2,w*k,h*k)

    def set_crop(self,values):
        self.crop=list(values)
        self.update()

    def point_mm(self,point):
        r=self.paper_rect()
        w,h=self.size_mm
        return QPointF(max(0.,min(w,(point.x()-r.left())/r.width()*w)),
                       max(0.,min(h,(point.y()-r.top())/r.height()*h)))

    def crop_rect(self):
        r=self.paper_rect()
        w,h=self.size_mm
        l,t,rr,b=self.crop
        if self.start is not None and self.end is not None:
            return QRectF(self.start,self.end).normalized()
        x=r.left()+l/w*r.width()
        y=r.top()+t/h*r.height()
        return QRectF(x,y,max(0.,(w-l-rr)/w*r.width()),max(0.,(h-t-b)/h*r.height()))

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#EDEBEF"))
        r=self.paper_rect()
        if r.isEmpty():
            p.setPen(QColor("#625C69"))
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,self.message)
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(r,QColor("white"))
        p.save()
        p.setClipRect(r)
        target=r
        if self.mode=="placement" and self.start is not None and self.end is not None:
            target=r.translated(self.end-self.start)
        p.drawPixmap(target,self.pix,QRectF(self.pix.rect()))
        p.restore()
        if self.mode=="crop":
            keep=self.crop_rect().intersected(r)
            shade=QColor(50,40,60,115)
            for outside in (QRectF(r.left(),r.top(),r.width(),keep.top()-r.top()),
                            QRectF(r.left(),keep.bottom(),r.width(),r.bottom()-keep.bottom()),
                            QRectF(r.left(),keep.top(),keep.left()-r.left(),keep.height()),
                            QRectF(keep.right(),keep.top(),r.right()-keep.right(),keep.height())):
                if not outside.isEmpty():
                    p.fillRect(outside,shade)
            p.setPen(QPen(QColor("#726A95"),2,Qt.PenStyle.DashLine))
            p.drawRect(keep)
        p.setPen(QPen(QColor("#A8A2AC"),1))
        p.drawRect(r)

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or not self.isEnabled() or not self.paper_rect().contains(event.position()):
            return
        self.start=self.end=event.position()
        self.update()

    def mouseMoveEvent(self,event):
        if self.start is not None:
            pos=event.position()
            if self.mode=="crop":
                r=self.paper_rect()
                pos=QPointF(max(r.left(),min(r.right(),pos.x())),max(r.top(),min(r.bottom(),pos.y())))
            self.end=pos
            self.update()

    def mouseReleaseEvent(self,event):
        if self.start is None or event.button()!=Qt.MouseButton.LeftButton:
            return
        start,end=self.start,event.position()
        self.start=self.end=None
        a,b=self.point_mm(start),self.point_mm(end)
        w,h=self.size_mm
        if self.mode=="crop":
            l,r=sorted((a.x(),b.x()))
            t,bb=sorted((a.y(),b.y()))
            if r-l>=1 and bb-t>=1:
                self.crop_changed.emit([l,t,w-r,h-bb])
        else:
            rect=self.paper_rect()
            dx=(end.x()-start.x())/rect.width()*w
            dy=(end.y()-start.y())/rect.height()*h
            if abs(dx)+abs(dy)>=0.05:
                self.offset_changed.emit(dx,dy)
        self.update()
