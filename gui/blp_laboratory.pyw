import sys,re,os,shutil
import windows_tools as win
from warcraft import decode_blp,inspect_texture
from cutout import CutoutJob, border_color, color_mask, excessive_removal
from appearance import THEMES,GlassBackdrop,enable_acrylic,supports_acrylic,fade_in
from PySide6 import QtSvg  # Include Qt SVG support in the frozen application.
from mpq import Archive,display,import_copy,PSEUDO
from PySide6.QtCore import QTimer,QSignalBlocker,QSettings,QThread,Signal,QEventLoop
from PySide6.QtGui import QShortcut,QKeySequence
from textures import decode,encode,batch_convert,resize_output
from pathlib import Path
from io import BytesIO
from PIL import Image
from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QImage,QPixmap,QIcon,QPainter,QColor,QRadialGradient
from PySide6.QtWidgets import *
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
RES=Path(getattr(sys,"_MEIPASS",ROOT))
EXT={".blp",".dds",".png",".jpg",".jpeg",".tga",".bmp"}
def qpix(im):
 im=im.convert("RGBA"); return QPixmap.fromImage(QImage(im.tobytes(),im.width,im.height,im.width*4,QImage.Format_RGBA8888).copy())
from functools import lru_cache
from math import sin, cos, pi, asin, atan2, sqrt
from PySide6.QtCore import QPointF
from PySide6.QtGui import QTransform, QBrush


@lru_cache(maxsize=1)
def sphere_map():
    # Orthographic projection. Cache longitude, latitude and diffuse lighting.
    rows = []
    light = Image.new("L", (448,448))
    pixels = light.load()
    for j in range(448):
        y = (223.5-j)/224
        row = []
        for i in range(448):
            x = (i-223.5)/224
            z2 = 1-x*x-y*y
            if z2 <= 0:
                continue
            z = sqrt(z2)
            pixels[i,j] = int(255*min(1, .53+.48*max(0, -.45*x+.55*y+.70*z)))
            row.append(int(2048*(.5+atan2(x,z)/(2*pi))))
        rows.append((int(1024*(.5-asin(y)/pi)), row))
    return rows, light


def sphere(image, angle):
    from PIL import ImageChops
    rows, light = sphere_map()
    src = image.load()
    out = Image.new("RGBA", (448,448))
    shift = int(angle*2048/(2*pi))
    data = []
    empty = (0,0,0,0)
    for v,row in rows:
        pad = [empty]*((448-len(row))//2)
        y = v*image.height//1024
        data.extend(pad)
        data.extend(src[((u+shift)%2048)*image.width//2048,y] for u in row)
        data.extend(pad)
    out.putdata(data)
    shaded = ImageChops.multiply(out.convert("RGB"),light.convert("RGB"))
    shaded.putalpha(out.getchannel("A"))
    return qpix(shaded)


def cube(image, angle):
    result = QPixmap(640,640)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.setRenderHint(QPainter.Antialiasing)
    texture = qpix(image)
    # Project the rotated object axes. Each visible face has its own UV basis.
    tilt = .42
    axes = [(cos(angle),-sin(angle)*sin(tilt),-sin(angle)*cos(tilt)),
            (0,-cos(tilt),sin(tilt)),
            (sin(angle),cos(angle)*sin(tilt),cos(angle)*cos(tilt))]
    def vec(i):
        x,y,_ = axes[i]
        return QPointF(x*182,y*182)
    for normal,u,v in [(0,2,1),(1,0,2),(2,0,1)]:
        sign = 1 if axes[normal][2]>0 else -1
        if abs(axes[normal][2]) < .001:
            continue
        right = vec(u)*(-sign if normal==0 else sign if normal==2 else 1)
        down = vec(v)*(sign if normal==1 else -1)
        origin = QPointF(320,320)+vec(normal)*sign-right-down
        painter.setTransform(QTransform(right.x()*2,right.y()*2,down.x()*2,down.y()*2,origin.x(),origin.y()))
        from PySide6.QtCore import QRectF
        rect = QRectF(0,0,1,1)
        painter.drawPixmap(rect,texture,QRectF(texture.rect()))
        painter.setCompositionMode(QPainter.CompositionMode_SourceAtop)
        painter.fillRect(rect,QColor(0,5,20,[65,0,20][normal]))
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
    painter.end()
    return result


class Preview(QLabel):
    angle = .62
    mode = 0
    anchor = None

    def mousePressEvent(self,event):
        if self.mode and event.button()==Qt.LeftButton:
            self.anchor = event.position().x()

    def mouseMoveEvent(self,event):
        if self.anchor is not None:
            x = event.position().x()
            self.angle += (x-self.anchor)*.012
            self.anchor = x
            self.window().render()

    def mouseReleaseEvent(self,event):
        self.anchor = None

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self.window(),"preview"):
            self.window().render()

    def show_texture(self,image,zoom,checker,split,smooth=True):
        pix = (qpix(image) if not self.mode else
               cube(image,self.angle) if self.mode==1 else sphere(image,self.angle))
        size = self.size()-QSize(24,24)
        if size.isEmpty():
            return
        target = pix.size().scaled(size*zoom,Qt.KeepAspectRatio)
        canvas = QPixmap(size)
        canvas.fill(Qt.transparent)
        painter = QPainter(canvas)
        if checker:
            tile = QPixmap(32,32)
            tile.fill(QColor("#263551"))
            brush = QPainter(tile)
            for i in (0,16):
                brush.fillRect(i,i,16,16,QColor("#435270"))
            brush.end()
            painter.fillRect(canvas.rect(),QBrush(tile))
        painter.setRenderHint(QPainter.SmoothPixmapTransform,smooth)
        x,y = (size.width()-target.width())//2,(size.height()-target.height())//2
        painter.drawPixmap(x,y,target.width(),target.height(),pix)
        if split is not None:
            painter.setPen(QColor("#adf6ff"))
            cut = x+round(target.width()*split/100)
            painter.drawLine(cut,y,cut,y+target.height())
        painter.end()
        self.setPixmap(canvas)

def glyph(name):
 return QIcon(str(RES/"assets"/"icons"/(name+".svg")))

class ColorPicker(Preview):
    def mousePressEvent(self,event):
        if event.button()!=Qt.LeftButton:return
        image=self.window().source
        frame=self.size()-QSize(24,24)
        size=QSize(*image.size).scaled(frame,Qt.KeepAspectRatio)
        x=int(event.position().x())-(self.width()-frame.width())//2-(frame.width()-size.width())//2
        y=int(event.position().y())-(self.height()-frame.height())//2-(frame.height()-size.height())//2
        if 0<=x<size.width() and 0<=y<size.height():
            self.window().color=image.getpixel((x*image.width//size.width(),y*image.height//size.height()))[:3]
            self.window().render()


class UVDialog(QDialog):
    def __init__(self,parent,source):
        super().__init__(parent)
        self.setWindowTitle("Удаление фона по цвету • UV")
        self.resize(990,640)
        self.source=source
        self.color=border_color(source)
        self.sample=source.copy()
        self.sample.thumbnail((960,960),Image.Resampling.NEAREST)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("Щёлкните по фону слева. Выбранный цвет удалится по всей текстуре, включая промежутки между деталями."))
        row=QHBoxLayout()
        self.left=ColorPicker()
        self.left.setCursor(Qt.CrossCursor)
        self.right=Preview()
        for label,widget in [("Исходник  •  Пипетка",self.left),("Результат  •  Прозрачность",self.right)]:
            col=QVBoxLayout()
            col.addWidget(QLabel(label))
            widget.setObjectName("preview")
            widget.setAlignment(Qt.AlignCenter)
            widget.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
            col.addWidget(widget,1)
            row.addLayout(col,1)
        layout.addLayout(row,1)
        options=QHBoxLayout()
        self.swatch=QLabel()
        options.addWidget(self.swatch)
        self.tolerance=QSpinBox()
        self.softness=QSpinBox()
        for text,field in [("Допуск",self.tolerance),("Смягчение",self.softness)]:
            options.addWidget(QLabel(text))
            field.setRange(0,255)
            field.valueChanged.connect(self.render)
            options.addWidget(field)
        options.addStretch()
        cancel=QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        options.addWidget(cancel)
        self.apply=QPushButton("Применить")
        self.apply.setProperty("kind","primary")
        self.apply.clicked.connect(self.accept)
        options.addWidget(self.apply)
        layout.addLayout(options)
        self.preview=self.right
        self.render()

    def make_mask(self,image):
        return color_mask(image,self.color,self.tolerance.value(),self.softness.value())

    def render(self,*args):
        color=QColor(*self.color)
        self.swatch.setText(color.name().upper())
        ink="#101622" if color.lightness()>135 else "#ffffff"
        self.swatch.setStyleSheet(f"background:{color.name()};color:{ink};padding:8px;border:1px solid #8da3bc;border-radius:6px")
        result=self.sample.copy()
        result.putalpha(self.make_mask(self.sample))
        self.left.show_texture(self.sample,1,True,None,smooth=False)
        self.right.show_texture(result,1,True,None,smooth=False)

    def accept(self):
        self.mask=self.make_mask(self.source)
        if not self.mask.getbbox():
            QMessageBox.warning(self,"Фон","Исчезнет вся текстура. Уменьшите допуск или выберите другой цвет.")
            return
        super().accept()


class GamePreview(QDialog):
    """Read-only check of the stored file, independent of editor changes."""
    def __init__(self,parent,path,reader):
        super().__init__(parent)
        self.setWindowTitle("Warcraft III 1.26a • Текстура интерфейса")
        self.resize(820,680)
        self.path,self.reader=path,reader
        self.images=[]
        layout=QVBoxLayout(self)
        title=QLabel(path)
        title.setTextFormat(Qt.PlainText)
        title.setObjectName("brand")
        title.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(QLabel("Проверяется исходный файл без несохранённых правок. Загрузка BLP1 / TGA."))
        bar=QHBoxLayout()
        self.limit=QComboBox()
        self.limit.addItem("Без ограничения",0)
        for size in (2048,1024,512,256,128,64):
            self.limit.addItem(f"{size} px",size)
        self.sampling=QComboBox()
        self.sampling.addItems(["Билинейная","Трилинейная","Ближайший пиксель"])
        self.alpha=QCheckBox("Alpha")
        for w in (QLabel("Лимит устройства"),self.limit,QLabel("Фильтрация"),self.sampling,self.alpha):
            bar.addWidget(w)
        layout.addLayout(bar)
        self.preview=Preview()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.preview.setObjectName("preview")
        layout.addWidget(self.preview,1)
        row=QHBoxLayout()
        self.lod=QSlider(Qt.Horizontal)
        self.details=QLabel()
        row.addWidget(self.details)
        row.addWidget(self.lod,1)
        layout.addLayout(row)
        self.report=QLabel()
        self.report.setTextFormat(Qt.PlainText)
        self.report.setWordWrap(True)
        layout.addWidget(self.report)
        self.limit.currentIndexChanged.connect(self.reload)
        self.sampling.currentIndexChanged.connect(self.render)
        self.alpha.toggled.connect(self.render)
        self.lod.valueChanged.connect(self.render)
        self.reload()

    def reload(self):
        try:
            self.images,self.first,name,notes=inspect_texture(self.path,self.reader,self.limit.currentData())
        except Exception as exc:
            self.images=[]
            self.preview.clear()
            self.report.setText(str(exc))
            return
        with QSignalBlocker(self.lod):
            self.lod.setRange(0,100*(len(self.images)-1))
            self.lod.setValue(0)
            self.lod.setEnabled(len(self.images)>1)
        status="Зелёная заглушка • исходная текстура не загружена"
        if name:
            status=("Загружено" if name==self.path else "Использована замена")+" • "+name
        self.report.setText(status+"\n"+"\n".join(notes))
        self.render()

    def render(self,*args):
        if not self.images:return
        value=self.lod.value()/100
        linear=self.sampling.currentIndex()==1
        index=int(value) if linear else round(value)
        im=self.images[index]
        if linear and value>index:
            other=self.images[index+1].resize(im.size,Image.Resampling.BILINEAR)
            im=Image.blend(im,other,value-index)
        level=self.first+(value if linear else index)
        self.details.setText(f"Mipmap {level:g}   •   {im.width} × {im.height}")
        if self.alpha.isChecked():im=im.getchannel("A").convert("RGBA")
        self.preview.show_texture(im,1,True,None,smooth=self.sampling.currentIndex()!=2)


class UpdateJob(QThread):
    def __init__(self,parent):
        super().__init__(parent)
        self.release=self.staged=self.error=None

    def run(self):
        try:
            self.release=win.latest()
            if self.release:self.staged=win.stage(Path(sys.executable).parent,self.release)
        except Exception as exc:self.error=str(exc)


class ListSearch(QThread):
    step=Signal(int)

    def __init__(self,archive,extra,deep):
        super().__init__()
        self.archive,self.extra,self.deep=archive,extra,deep
        self.error=None

    def advance(self,index):
        if self.isInterruptionRequested():raise InterruptedError()
        self.step.emit(index)

    def run(self):
        try:self.result=self.archive.discover(self.extra,self.deep,self.advance)
        except Exception as exc:self.error=exc


def zoom_controls(layout,scale,label):
    layout.addWidget(QLabel("Масштаб"))
    for text,factor in [("−",.8),("100%",0),("+",1.25)]:
        button=QPushButton(text)
        button.setMinimumWidth(42)
        button.setToolTip({"−":"Уменьшить просмотр","+":"Увеличить просмотр","100%":"Вписать в окно"}[text])
        button.clicked.connect(lambda checked=False,f=factor:scale(f))
        layout.addWidget(button)
    layout.addWidget(label)


class MapWindow(QDialog):
    def __init__(self,parent,path):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.path=path
        self.setWindowTitle("BLP Laboratory  •  "+path.name)
        self.resize(1060,700)
        self.setMinimumSize(900,540)
        self.archive=Archive(path)
        self.destroyed.connect(self.archive.close)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(16,16,16,16)
        title=QLabel(path.name)
        title.setObjectName("brand")
        title.setToolTip(str(path))
        layout.addWidget(title)
        row=QHBoxLayout()
        for text,action in [
            ("Поиск listfile",lambda:self.scan(True)),("Подключить список…",self.external),
            ("Сохранить listfile…",self.save_list),("Экспорт",self.export),
            ("Импорт",self.replace),("Проверка 1.26a",self.game_preview)]:
            button=QPushButton(text)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        self.report=QLabel()
        self.report.setWordWrap(True)
        self.report.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.report)
        self.query=QLineEdit()
        self.query.setPlaceholderText("Поиск по пути или имени текстуры")
        self.query.textChanged.connect(self.filter)
        self.query.setStyleSheet("background:#101b35;border:1px solid #536a90;border-radius:8px;padding:9px")
        layout.addWidget(self.query)
        split=QSplitter(Qt.Horizontal)
        self.items=QListWidget()
        self.items.setIconSize(QSize(50,50))
        self.items.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.items.currentRowChanged.connect(self.preview)
        split.addWidget(self.items)
        self.canvas=Preview("Нет встроенных текстур")
        self.canvas.setObjectName("preview")
        self.canvas.setAlignment(Qt.AlignCenter)
        self.canvas.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        split.addWidget(self.canvas)
        split.setSizes([380,620])
        layout.addWidget(split,1)
        self.map_zoom=1
        self.map_percent=QLabel("100%")
        controls=QHBoxLayout()
        zoom_controls(controls,self.scale_map,self.map_percent)
        controls.addStretch()
        layout.addLayout(controls)
        self.note=QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.thumbnail)
        self.extra=None
        self.names=[]
        self.entries=[]
        self.busy=False
        self.scan()

    def render(self):
        if hasattr(self,"items") and not getattr(self,"busy",True):
            self.preview(self.items.currentRow())

    def scan(self,deep=False):
        if self.busy:return
        self.timer.stop()
        self.busy=True
        progress=QProgressDialog("Проверка встроенного и личного словарей…","Отмена",0,13,self)
        progress.setWindowTitle("Поиск имён в карте")
        progress.setWindowModality(Qt.ApplicationModal)
        progress.setMinimumWidth(420)
        progress.setMinimumDuration(350)
        progress.setValue(0)
        job=ListSearch(self.archive,self.extra,deep)
        loop=QEventLoop()
        def step(i):
            progress.setValue(i)
            if i==12:progress.setLabelText("Проверка ссылок в скриптах и моделях…")
            elif i:progress.setLabelText(f"Поиск по папкам карты  •  {i} / 11")
        job.step.connect(step,Qt.QueuedConnection)
        progress.canceled.connect(job.requestInterruption)
        job.finished.connect(loop.quit,Qt.QueuedConnection)
        job.start()
        loop.exec()
        job.wait()
        progress.close()
        progress.deleteLater()
        self.busy=False
        if job.error is not None:
            self.report.setText("Поиск отменён" if isinstance(job.error,InterruptedError) else str(job.error))
            if self.entries:self.timer.start(15)
            return
        old={n.lower() for n in self.names}
        self.names,textures=job.result
        arc=self.archive
        count=len({n.lower() for n in self.names}-old) if old else arc.recovered
        label="Расширенный поиск" if deep else "Поиск при открытии"
        self.report.setText(f"{label}   •   Проверено путей {arc.checked:,}   •   Восстановлено {count}   •   В личный словарь +{arc.learned}   •   Без имени {arc.unknown}".replace(","," "))
        if arc.warning:self.report.setText(self.report.text()+"  •  Ошибка словаря "+arc.warning)
        self.report.setToolTip("При открытии проверяются прямые пути. Поиск listfile также проверяет 11 папок и числовые имена.")
        self.items.clear()
        self.canvas.setText("Нет встроенных текстур")
        self.entries=sorted(textures,key=bytes.lower)
        self.extensions=textures
        for n in self.entries:
            label=display(n)
            item=QListWidgetItem(label)
            item.setToolTip(label)
            self.items.addItem(item)
        self.index=0
        self.filter()
        self.timer.start(15)

    def filter(self):
        count=0
        first=-1
        for i,n in enumerate(self.entries):
            match=self.query.text().casefold() in display(n).casefold()
            self.items.item(i).setHidden(not match)
            if match:
                count+=1
                if first<0:first=i
        self.items.clearSelection()
        self.items.setCurrentRow(first)
        if first<0:self.canvas.setText("Текстуры не найдены")
        self.note.setText(f"Текстуры   {count} / {len(self.entries)}     •     Listfile   {len(self.names)} имён     •     Импорт сохраняет новую копию карты")

    def external(self):
        f,_=QFileDialog.getOpenFileName(self,"Подключить listfile","","Списки (*.txt *.lst *.listfile);;Все файлы (*)")
        if f:
            self.extra=Path(f)
            self.scan(True)

    def save_list(self):
        f,_=QFileDialog.getSaveFileName(self,"Сохранить listfile",str(self.path.with_suffix(".listfile.txt")),"TXT (*.txt)")
        if f:
            try:
                if Path(f).resolve()==self.path.resolve():raise ValueError("Выберите отдельный файл")
                Path(f).write_bytes(b"\r\n".join(self.names)+b"\r\n")
                self.note.setText(f"Сохранено имён: {len(self.names)} • {f}")
            except Exception as exc:QMessageBox.warning(self,"Listfile",str(exc))

    def game_preview(self):
        i=self.items.currentRow()
        if i<0:return
        lookup={display(n).casefold():n for n in self.entries}
        def read(name):
            return self.archive.read(lookup.get(name.casefold(),name.encode()))
        dialog=GamePreview(self,display(self.entries[i]),read)
        dialog.exec()
        dialog.deleteLater()

    def image(self,i):
        data=self.archive.read(self.entries[i])
        if data[:4]==b"BLP1":return decode_blp(data)[0]
        if data[:4] in (b"BLP2",b"DDS "):return decode(data)[0]
        with Image.open(BytesIO(data)) as src:return src.convert("RGBA")

    def thumbnail(self):
        if self.index>=len(self.entries):
            self.timer.stop()
            return
        i=self.index
        self.index+=1
        try:
            im=self.image(i)
            im.thumbnail((50,50))
            self.items.item(i).setIcon(QIcon(qpix(im)))
        except Exception as exc:
            self.items.item(i).setToolTip(str(exc))

    def scale_map(self,factor):
        self.map_zoom=max(.1,min(8,self.map_zoom*factor)) if factor else 1
        self.map_percent.setText(f"{round(100*self.map_zoom)}%")
        self.preview(self.items.currentRow())

    def preview(self,i):
        if i<0 or self.busy:return
        try:self.canvas.show_texture(self.image(i),self.map_zoom,True,None)
        except Exception as exc:self.canvas.setText("Предпросмотр недоступен\n"+str(exc))

    def export(self):
        chosen=[self.entries[self.items.row(it)] for it in self.items.selectedItems() if not it.isHidden()]
        if not chosen:
            QMessageBox.information(self,"Экспорт","Выберите текстуры. Ctrl+A выделяет все.")
            return
        folder=QFileDialog.getExistingDirectory(self,"Экспорт выбранных текстур")
        if not folder:return
        saved=0
        errors=[]
        for n in chosen:
            try:
                base=re.sub(r'[^\w.-]', '_',display(n).split(chr(92))[-1])[:150]
                stem=Path(base).stem.strip('.') or 'texture'
                ext=self.extensions[n].decode()
                data=self.archive.read(n)
                for k in range(1,10001):
                    dest=Path(folder)/(stem+('' if k==1 else f'_{k}')+ext)
                    if dest.is_reserved():continue
                    try:
                        with dest.open('xb') as out:out.write(data)
                        saved+=1
                        break
                    except FileExistsError:continue
                else:raise ValueError("Имя файла недоступно")
            except Exception as exc:errors.append(str(exc))
        self.note.setText(f"Экспортировано {saved} из {len(chosen)} • "+(errors[0] if errors else folder))

    def replace(self):
        i=self.items.currentRow()
        current=self.entries[i] if i>=0 else None
        f,_=QFileDialog.getOpenFileName(self,"Выберите текстуру","","Текстуры (*.blp *.dds *.tga *.png *.bmp *.jpg *.jpeg)")
        if not f:return
        src=Path(f)
        default=display(current) if current and not PSEUDO.fullmatch(current) else "war3mapImported\\"+src.name
        path,ok=QInputDialog.getText(self,"Импорт текстуры","Путь внутри MPQ. Существующая текстура будет заменена в копии.",text=default)
        if not ok:return
        try:
            path=path.strip().replace("/","\\")
            name=current if path==default and current and not PSEUDO.fullmatch(current) else path.encode()
            if any(part in ('','.','..') for part in path.split(chr(92))) or ':' in path or len(name)>=260:
                raise ValueError("Недопустимый путь MPQ")
            if src.suffix.lower() not in EXT or not path.lower().endswith(src.suffix.lower()):
                raise ValueError("Формат файла и расширение в карте должны совпадать")
            self.parent().read_image(src)
            dest,_=QFileDialog.getSaveFileName(self,"Новая копия карты",str(self.path.with_name(self.path.stem+"_edited"+self.path.suffix)),"Карта (*"+self.path.suffix+")")
            if not dest:return
            target=Path(dest)
            if target.suffix.lower()!=self.path.suffix.lower():raise ValueError("Сохраните расширение исходной карты")
            import_copy(self.path,target,src,name)
            self.note.setText("Копия сохранена и проверена • "+str(target))
            self.parent().open_map(target)
        except Exception as exc:QMessageBox.warning(self,"Импорт",str(exc))

class Window(QMainWindow):
 def __init__(self):
  super().__init__(); self.setWindowTitle("BLP Laboratory — Glass Edition"); self.resize(1500,940); self.setMinimumSize(1100,700); self.setAcceptDrops(True)
  ico=RES/"assets"/"BLP-Laboratory.ico"
  if ico.exists(): self.setWindowIcon(QIcon(str(ico)))
  self.path=None; self.im=None; self.original=None; self.meta={}; self.alpha_mode=False; self.zoom=1
  self.edits={}
  self.levels={}
  self.level=0
  self.settings=QSettings("BLP Laboratory","Glass")
  native=supports_acrylic()
  if native:self.setAttribute(Qt.WA_TranslucentBackground)
  self.build()
  if native:self.centralWidget().acrylic=enable_acrylic(self)
  self.theme_changed(self.theme.currentText())
  self.tabs.currentChanged.connect(lambda _:fade_in(self.tabs.currentWidget()))
  QShortcut(QKeySequence("F11"),self,activated=self.full_view)
  QShortcut(QKeySequence("Ctrl+W"),self,activated=lambda:self.close_document(self.docs.currentIndex()))
  QShortcut(QKeySequence("Ctrl+Tab"),self,activated=lambda:self.docs.setCurrentIndex((self.docs.currentIndex()+1)%max(1,self.docs.count())))
 def panel(self,name):
  f=QFrame(); f.setObjectName("panel"); l=QVBoxLayout(f); l.setContentsMargins(14,14,14,14); t=QLabel(name); t.setObjectName("section"); l.addWidget(t); return f
 def build(self):
  root=GlassBackdrop(); self.setCentralWidget(root); v=QVBoxLayout(root); v.setContentsMargins(18,16,18,14); v.setSpacing(12)
  head=QFrame(); head.setObjectName("glass"); h=QHBoxLayout(head); h.setContentsMargins(18,12,18,12)
  mark=QLabel("◈"); mark.setPixmap(self.windowIcon().pixmap(46,46)); h.addWidget(mark); brand=QLabel("BLP LABORATORY"); brand.setObjectName("brand"); h.addWidget(brand); sub=QLabel("WARCRAFT III"); sub.setObjectName("muted"); h.addWidget(sub); h.addStretch(); badge=QLabel("GLASS UI  2.0"); badge.setObjectName("badge"); h.addWidget(badge); v.addWidget(head)
  for name,action,options in [
   ("Импорт",self.open_file,[("Файл…",self.open_file),("Папка…",self.open_folder),("Карта Warcraft III…",self.open_map)]),
   ("Экспорт",self.convert,[("Текущая текстура…",self.convert),("Экспорт PNG…",self.export_png),("Пакетная конвертация…",self.batch)])]:
   button=QToolButton()
   button.setText(name)
   button.setIcon(glyph("import" if name=="Импорт" else "export"))
   button.setIconSize(QSize(18,18))
   button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
   button.setPopupMode(QToolButton.MenuButtonPopup)
   menu=QMenu(button)
   for label,callback in options:
    icons={"Папка…":"folder","Карта Warcraft III…":"map","Пакетная конвертация…":"stack"}
    menu.addAction(glyph(icons.get(label,"image")),label,callback)
   button.setMenu(menu)
   button.clicked.connect(action)
   button.setToolTip("Открыть файл" if name=="Импорт" else "Сохранить в выбранном формате")
   h.addWidget(button)
  self.checker=QCheckBox("Шахматный фон")
  self.checker.toggled.connect(self.render)
  self.view=QComboBox()
  self.view.addItems(["2D • Текстура","3D • Куб","3D • Сфера"])
  for i,key in enumerate(("image","cube","sphere")):self.view.setItemIcon(i,glyph(key))
  self.view.currentIndexChanged.connect(self.switch_view)
  split=QSplitter(Qt.Horizontal); split.setHandleWidth(12); v.addWidget(split,1)
  left=self.panel("БИБЛИОТЕКА"); ll=left.layout(); self.files=QListWidget(); self.files.setIconSize(QSize(48,48)); self.files.itemClicked.connect(lambda it:self.load(Path(it.data(Qt.UserRole)))); ll.addWidget(self.files); left.setMinimumWidth(210); left.setMaximumWidth(540); split.addWidget(left)
  self.map_button=QPushButton(glyph("map"),"Открыть карту")
  self.map_button.setToolTip("Карты Warcraft III (*.w3x, *.w3m)")
  self.map_button.clicked.connect(lambda:self.open_map())
  ll.insertWidget(1,self.map_button)
  self.clear_button=QPushButton("Очистить библиотеку")
  self.clear_button.setToolTip("Закрыть вкладки и очистить список. Файлы останутся на диске.")
  self.clear_button.clicked.connect(self.clear_library)
  ll.addWidget(self.clear_button)
  self.split=split
  split.setChildrenCollapsible(False)
  split.setStretchFactor(1,1)
  row=QHBoxLayout()
  self.search=QLineEdit()
  self.search.setObjectName("search")
  self.search.setPlaceholderText("Поиск  •  Ctrl+F")
  self.search.setClearButtonEnabled(True)
  self.search.textChanged.connect(self.filter_files)
  row.addWidget(self.search,1)
  self.grid=QPushButton("Сетка")
  self.grid.setCheckable(True)
  self.grid.setToolTip("Сетка миниатюр или список")
  row.addWidget(self.grid)
  ll.insertLayout(2,row)
  self.counter=QLabel()
  self.counter.setObjectName("muted")
  ll.insertWidget(3,self.counter)
  self.files.setContextMenuPolicy(Qt.CustomContextMenu)
  self.files.customContextMenuRequested.connect(self.library_menu)
  self.files.itemActivated.connect(lambda item:self.load(Path(item.data(Qt.UserRole))))
  self.grid.setChecked(self.settings.value("grid",False,type=bool))
  self.set_grid(self.grid.isChecked())
  self.grid.toggled.connect(self.set_grid)
  QShortcut(QKeySequence("Ctrl+F"),self,activated=self.focus_search)
  self.search.returnPressed.connect(self.open_match)
  self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
  self.files.setTextElideMode(Qt.ElideMiddle)
  center=self.panel("ПРОСМОТР"); cl=center.layout(); self.preview=Preview("Перетащите BLP / DDS / PNG сюда"); self.preview.setObjectName("preview"); self.preview.setAlignment(Qt.AlignCenter); self.preview.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored); cl.addWidget(self.preview,1)
  controls=QHBoxLayout()
  controls.addWidget(cl.takeAt(0).widget())
  controls.addStretch()
  controls.addWidget(self.checker)
  controls.addWidget(self.view)
  cl.insertLayout(0,controls)
  self.docs=QTabBar()
  self.docs.setObjectName("documents")
  self.docs.setTabsClosable(True)
  self.docs.setMovable(True)
  self.docs.setExpanding(False)
  self.docs.setElideMode(Qt.ElideMiddle)
  self.docs.setUsesScrollButtons(True)
  self.docs.setDrawBase(False)
  self.docs.hide()
  self.docs.currentChanged.connect(self.activate_document)
  self.docs.tabCloseRequested.connect(self.close_document)
  cl.insertWidget(1,self.docs)
  compare=QHBoxLayout()
  self.compare=QCheckBox("Сравнить")
  self.divider=QSlider(Qt.Horizontal)
  self.divider.setValue(50)
  self.divider.setMaximum(100)
  self.divider.setEnabled(False)
  self.compare.toggled.connect(self.divider.setEnabled)
  self.compare.toggled.connect(self.render)
  self.divider.valueChanged.connect(self.render)
  for widget in (self.compare,QLabel("До"),self.divider,QLabel("После")):compare.addWidget(widget)
  self.comparison=QWidget()
  compare.setContentsMargins(0,0,0,0)
  self.comparison.setLayout(compare)
  cl.addWidget(self.comparison)
  tools=QHBoxLayout()
  self.zoomlabel=QLabel("100%")
  zoom_controls(tools,lambda f:self.setzoom(f,not f),self.zoomlabel)
  tools.addStretch()
  cl.addLayout(tools)
  tools=QHBoxLayout()
  tools.addWidget(QLabel("MIPMAP")); self.mip=QComboBox(); self.mip.addItem("0"); self.mip.currentIndexChanged.connect(self.change_mip); tools.addWidget(self.mip); tools.addStretch()
  a=QPushButton(glyph("alpha"),"Показать Alpha"); a.clicked.connect(self.toggle_alpha); tools.addWidget(a); cl.addLayout(tools); split.addWidget(center)
  right=self.panel("ИНСПЕКТОР"); rl=right.layout(); self.tabs=QTabWidget(); rl.addWidget(self.tabs,1)
  info=QWidget(); il=QVBoxLayout(info); self.info=QLabel("Откройте текстуру"); self.info.setWordWrap(True); il.addWidget(self.info); check=QPushButton("Проверить целостность"); check.clicked.connect(self.validate); il.addWidget(check)
  game=QPushButton("Warcraft III 1.26a")
  game.setProperty("kind","primary")
  game.clicked.connect(self.game_preview)
  il.addWidget(game)
  il.addStretch()
  details=QScrollArea()
  details.setFrameShape(QFrame.NoFrame)
  details.setWidgetResizable(True)
  details.setWidget(info)
  self.tabs.addTab(details,"Свойства")
  self.tabs.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Ignored)
  self.job=self.before_ai=None
  at=QWidget()
  al=QVBoxLayout(at)
  self.uv=QPushButton("Убрать фон по цвету • UV")
  self.uv.setProperty("kind","primary")
  self.uv.setToolTip("Для развёрток с однотонным фоном. Выберите цвет пипеткой.")
  self.uv.clicked.connect(self.remove_color)
  self.uv.setEnabled(False)
  al.addWidget(self.uv)
  airow=QHBoxLayout()
  self.ai=QPushButton("Удалить фон ИИ")
  self.ai.setToolTip("Для одиночного объекта")

  self.ai.setEnabled(False)
  self.ai.clicked.connect(self.remove_background)
  self.undo_ai=QPushButton("Отмена")
  self.undo_ai.setEnabled(False)
  self.undo_ai.clicked.connect(self.undo_cutout)
  airow.addWidget(self.ai)
  airow.addWidget(self.undo_ai)
  al.addLayout(airow)
  self.slider=QSlider(Qt.Horizontal); self.slider.setRange(0,100); self.slider.setValue(100); self.slider.valueChanged.connect(self.change_alpha); al.addWidget(self.slider); self.alabel=QLabel("100%"); al.addWidget(self.alabel); self.invert=QCheckBox("Инвертировать")
  self.invert.toggled.connect(self.change_alpha)
  al.addWidget(self.invert)
  for label,fn in [("Загрузить маску",self.import_mask),("Сбросить Alpha",self.reset_alpha)]:
   button=QPushButton(label)
   button.clicked.connect(fn)
   al.addWidget(button)
  al.addStretch()
  scroll=QScrollArea()
  scroll.setFrameShape(QFrame.NoFrame)
  scroll.setWidgetResizable(True)
  scroll.setWidget(at)
  self.tabs.addTab(scroll,"Alpha")
  an=QWidget(); anl=QVBoxLayout(an); self.analysis=QLabel("Цветовой анализ появится после открытия"); self.analysis.setWordWrap(True); anl.addWidget(self.analysis); anl.addStretch(); self.tabs.addTab(an,"Анализ")
  conv=QFrame(); conv.setObjectName("glass"); conv.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed); cv=QVBoxLayout(conv); cv.setSpacing(4); cv.addWidget(QLabel("КОНВЕРТАЦИЯ")); self.format=QComboBox(); self.format.addItems(["PNG","BLP1","BLP2","DDS"]); cv.addWidget(QLabel("Формат вывода")); cv.addWidget(self.format); self.codec=QComboBox()
  self.codec.addItems(["DXT5","DXT3","DXT1"])
  self.codec.setToolTip("DXT5 • 8 бит Alpha / DXT3 • 4 бита / DXT1 • 1 бит")
  cv.addWidget(self.codec)
  self.blp_codec=QComboBox()
  self.blp_codec.addItems(["Палитра","JPEG"])
  self.blp_codec.setToolTip("Палитра • до 256 цветов, точная Alpha. JPEG • качество 95, с потерями.")
  self.blp_codec.currentIndexChanged.connect(self.invalidate)
  cv.addWidget(self.blp_codec)
  self.steps=0
  self.output_size=QLabel()
  cv.addWidget(self.output_size)
  sizes=QHBoxLayout()
  for text,step in [("÷2",-1),("Исходный",0),("×2",1)]:
   btn=QPushButton(text)
   btn.setToolTip("Изменить размеры сохраняемой текстуры")
   btn.clicked.connect(lambda checked=False,d=step:self.scale_output(d))
   sizes.addWidget(btn)
  cv.addLayout(sizes)
  self.mips=QCheckBox("Создавать mipmap"); self.mips.setChecked(True); cv.addWidget(self.mips); self.keepalpha=QCheckBox("Сохранять Alpha"); self.keepalpha.setChecked(True); cv.addWidget(self.keepalpha); go=QPushButton("КОНВЕРТИРОВАТЬ"); go.setProperty("kind","primary"); go.clicked.connect(self.convert); cv.addWidget(go); rl.addWidget(conv); split.addWidget(right); right.setMinimumWidth(265); right.setMaximumWidth(500); split.setSizes([230,930,310])
  for box in (self.format,self.codec):box.currentIndexChanged.connect(self.invalidate)
  for check in (self.keepalpha,self.mips):check.toggled.connect(self.invalidate)
  self.invalidate()
  self.status=QLabel("ГОТОВО  •  ПЕРЕТАЩИТЕ ТЕКСТУРУ В ОКНО"); self.status.setObjectName("status"); footer=QHBoxLayout()
  self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
  footer.addWidget(self.status,1)
  self.update_job=None
  self.update_btn=QPushButton("Обновить")
  self.update_btn.setToolTip("BLP Laboratory "+win.VERSION+" • Проверить GitHub Releases")
  self.update_btn.clicked.connect(self.check_update)
  footer.addWidget(self.update_btn)
  self.theme=QComboBox()
  self.theme.setAccessibleName("Тема оформления")
  self.theme.setToolTip("Тема оформления")
  for name in THEMES:self.theme.addItem(glyph("palette"),name)
  self.theme.setCurrentText(self.settings.value("theme","Аврора",type=str))
  self.theme.currentTextChanged.connect(self.theme_changed)
  footer.addWidget(self.theme)
  footer.addSpacing(12)
  self.glass_label=QLabel()
  self.glass=QSlider(Qt.Horizontal)
  self.glass.setRange(0,90)
  self.glass.setFixedWidth(130)
  self.glass.setValue(self.settings.value("glass",55,type=int))
  self.glass.valueChanged.connect(self.glass_changed)
  footer.addWidget(self.glass_label)
  footer.addWidget(self.glass)
  full=QPushButton("На весь экран   F11")
  full.setIcon(glyph("expand"))
  full.clicked.connect(self.full_view)
  footer.addWidget(full)
  state=self.settings.value("panels040")
  if state:split.restoreState(state)
  for i in (1,2):
   split.handle(i).setToolTip("Потяните за границу. Двойной щелчок сбросит ширину панелей")
   split.handle(i).mouseDoubleClickEvent=lambda e:split.setSizes([250,920,310])
  self.checker.setChecked(self.settings.value("checker",False,type=bool))
  self.preview.mouseDoubleClickEvent=lambda e:self.full_view()
  self.preview.setToolTip("Двойной щелчок — на весь экран")
  self.filter_files()
  v.addLayout(footer)
 def theme_changed(self,name):
  self.settings.setValue("theme",name)
  self.centralWidget().set_theme(name)
  self.glass_changed(self.glass.value())

 def glass_changed(self,value):
  self.glass_label.setText(f"Прозрачность панелей   {value}%")
  # Only change panel fills. Text, controls and texture pixels remain opaque.
  def tint(match):
   return match[1]+str(round(int(match[2])*(100-value)/45))+")"
  fill,separator,rest=STYLE.partition(" border:")
  css=(re.sub(r"(rgba\(\d+,\d+,\d+,)(\d+)\)",tint,fill)+separator+rest)
  colors=THEMES[self.theme.currentText()]
  accent=QColor(colors[-2])
  for old in ("#78eaff","#69daef","#84eaff","#a9fbff","#76dcff","#bcf7ff"):
   css=css.replace(old,accent.name())
  for old in ("88,209,255","92,205,255","127,221,255","117,181,255"):
   css=css.replace(old,f"{accent.red()},{accent.green()},{accent.blue()}")
  if self.theme.currentText()!="Аврора":
   r,g,b,_=QColor(colors[0]).getRgb()
   for old in ("4,12,35","4,10,30","13,25,53","14,24,55"):
    css=css.replace(old,f"{r},{g},{b}")
  css=css.replace("#b9baff",colors[-1]).replace("ICON_ROOT",(RES/"assets"/"icons").as_posix())
  self.setStyleSheet(css)
  self.settings.setValue("glass",value)

 def focus_search(self):
  self.search.setFocus()
  self.search.selectAll()

 def set_grid(self,on):
  self.files.setViewMode(QListView.IconMode if on else QListView.ListMode)
  self.files.setMovement(QListView.Static)
  self.files.setResizeMode(QListView.Adjust)
  self.files.setWrapping(on)
  self.files.setGridSize(QSize(82,105) if on else QSize())
  self.files.setIconSize(QSize(64,64) if on else QSize(48,48))
  self.grid.setText("Список" if on else "Сетка")
  self.filter_files()

 def filter_files(self,*args):
  query=self.search.text().strip().casefold()
  total=self.files.count()
  count=0
  for i in range(total):
   item=self.files.item(i)
   match=query in item.text().casefold()
   item.setHidden(not match)
   count+=int(match)
  self.counter.setText(f"Найдено  {count} / {total}" if query else f"Текстур  {total}")

 def open_match(self):
  for i in range(self.files.count()):
   item=self.files.item(i)
   if not item.isHidden():
    self.load(Path(item.data(Qt.UserRole)))
    return

 def remove_item(self,item):
  if self.job is not None:return
  path=Path(item.data(Qt.UserRole))
  for i in range(self.docs.count()):
   if self.docs.tabData(i)==path:
    self.close_document(i)
    if any(self.docs.tabData(j)==path for j in range(self.docs.count())):return
    break
  self.files.takeItem(self.files.row(item))
  self.filter_files()

 def library_menu(self,pos):
  item=self.files.itemAt(pos)
  if not item or self.job is not None:return
  path=Path(item.data(Qt.UserRole))
  menu=QMenu(self)
  open_file=menu.addAction("Открыть текстуру")
  full=menu.addAction("На весь экран")
  export=menu.addAction("Экспорт PNG…")
  copy=menu.addAction("Скопировать путь")
  menu.addSeparator()
  remove=menu.addAction("Убрать из библиотеки")
  action=menu.exec(self.files.viewport().mapToGlobal(pos))
  menu.deleteLater()
  if action==remove:self.remove_item(item)
  elif action==copy:QApplication.clipboard().setText(str(path))
  elif action in (open_file,full,export):
   if self.path!=path:self.load(path)
   if self.path!=path:return
   if action==full:self.full_view()
   elif action==export:self.export_png()

 def full_view(self):
  if self.im is None or self.job is not None:return
  dialog=QDialog(self)
  dialog.setWindowTitle(self.path.name)
  dialog.setStyleSheet("QDialog {background:#080e20}")
  box=QVBoxLayout(dialog)
  screen=Preview()
  screen.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
  screen.setAlignment(Qt.AlignCenter)
  screen.mode=self.preview.mode
  screen.angle=self.preview.angle
  dialog.preview=screen
  old_zoom=self.zoom
  def refresh():
   self.render(canvas=screen)
   hint.setText(f"{self.path.name}    •    {round(self.zoom*100)}%    •    Колесо — масштаб    •    0 — вписать    •    Esc / F11 — вернуться")
  def scale(factor):
   self.zoom=max(.1,min(8,self.zoom*factor)) if factor else 1
   refresh()
  screen.wheelEvent=lambda e:scale(1.25 if e.angleDelta().y()>0 else .8)
  screen.mouseDoubleClickEvent=lambda e:dialog.accept()
  QShortcut(QKeySequence("0"),dialog,activated=lambda:scale(0))
  dialog.render=refresh
  box.addWidget(screen,1)
  hint=QLabel(self.path.name+"    •    Esc / F11 — вернуться")
  hint.setAlignment(Qt.AlignCenter)
  box.addWidget(hint)
  controls=QHBoxLayout()
  controls.addStretch()
  zoom_controls(controls,scale,QLabel())
  controls.addStretch()
  box.addLayout(controls)
  QShortcut(QKeySequence("F11"),dialog,activated=dialog.accept)
  dialog.setModal(True)
  dialog.showFullScreen()
  dialog.exec()
  self.zoom=old_zoom
  self.preview.angle=screen.angle
  self.render()
  dialog.deleteLater()
  dialog.deleteLater()
  self.render()

 def activate_document(self,index):
  if index>=0:self.load(self.docs.tabData(index))

 def clear_library(self):
  if self.job is not None or not self.files.count():return
  changed=any(s[0] is not None or s[1]!=100 or s[2] for s in self.edits.values())
  if self.path:
   changed=changed or self.mask is not None or self.slider.value()!=100 or self.invert.isChecked()
  if changed and QMessageBox.question(self,"Очистить библиотеку","Закрыть все вкладки и сбросить правки Alpha? Файлы останутся на диске.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
  self.edits.clear()
  self.levels.clear()
  with QSignalBlocker(self.docs):
   while self.docs.count():self.docs.removeTab(self.docs.count()-1)
  self.docs.hide()
  self.files.clear()
  self.search.clear()
  self.filter_files()
  self.path=self.im=self.original=self.payload=self.result=None
  self.meta={}
  self.alpha_mode=False
  self.compare.setChecked(False)
  self.reset_alpha()
  self.invalidate()
  self.zoom=1
  self.zoomlabel.setText("100%")
  with QSignalBlocker(self.mip):self.mip.clear()
  self.preview.setText("Перетащите текстуру или карту W3X / W3M")
  self.info.setText("Откройте текстуру")
  self.analysis.clear()
  self.status.setText("Библиотека очищена. Файлы на диске сохранены.")

 def close_document(self,index):
  if index<0 or self.job is not None:return
  path=self.docs.tabData(index)
  edited=any(key[0]==path and (s[0] is not None or s[1]!=100 or s[2]) for key,s in self.edits.items())
  if self.path==path:
   edited=edited or self.mask is not None or self.slider.value()!=100 or self.invert.isChecked()
  if edited and QMessageBox.question(self,"Закрыть вкладку",f"Закрыть {path.name}? Правки Alpha в этой вкладке будут сброшены.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
  self.edits={k:s for k,s in self.edits.items() if k[0]!=path}
  self.levels.pop(path,None)
  active=path==self.path
  if active:
   self.path=self.im=self.original=self.result=self.payload=None
  with QSignalBlocker(self.docs):
   self.docs.removeTab(index)
  if active:
   self.preview.setText("Выберите текстуру в библиотеке")
   self.info.setText("Откройте текстуру")
   self.analysis.clear()
   self.files.clearSelection()
   self.reset_alpha()
   self.invalidate()
   with QSignalBlocker(self.mip):self.mip.clear()
   self.status.setText("ГОТОВО")
   self.activate_document(self.docs.currentIndex())
  self.docs.setVisible(self.docs.count()>0)

 def show_document(self,path):
  with QSignalBlocker(self.docs):
   i=next((i for i in range(self.docs.count()) if self.docs.tabData(i)==path),-1)
   if i<0:
    i=self.docs.addTab(path.name.replace("&","&&"))
    self.docs.setTabData(i,path)
    self.docs.setTabToolTip(i,str(path))
   self.docs.setCurrentIndex(i)
   self.docs.show()
  for i in range(self.files.count()):
   if self.files.item(i).data(Qt.UserRole)==str(path):
    self.files.setCurrentRow(i)
    break


 def switch_view(self,index):
  self.preview.mode=index
  self.preview.setCursor(Qt.OpenHandCursor if index else Qt.ArrowCursor)
  self.preview.setToolTip("Вращение мышью по горизонтали" if index else "")
  if index:self.compare.setChecked(False)
  self.comparison.setVisible(not index and self.im is not None and self.format.currentText()!="PNG")
  self.compare.setEnabled(not index and self.im is not None and self.format.currentText()!="PNG")
  self.render()

 def batch(self):
  paths=[Path(self.files.item(i).data(Qt.UserRole)) for i in range(self.files.count())]
  if not paths:
   QMessageBox.information(self,"Пакетная конвертация","Добавьте файлы или папку в библиотеку.")
   return
  fmt=self.format.currentText()
  folder=QFileDialog.getExistingDirectory(self,f"Исходники из библиотеки ({len(paths)}) → {fmt} • Папка назначения")
  if not folder:return
  progress=QProgressDialog("Подготовка…","Отменить",0,len(paths),self)
  progress.setWindowModality(Qt.WindowModal)
  progress.setMinimumDuration(0)
  progress.setAutoReset(False)
  errors=[]
  saved=0
  jobs=batch_convert(paths,Path(folder),self.read_image,fmt,self.output_codec(),self.mips.isChecked(),self.keepalpha.isChecked(),self.steps)
  for i,path in enumerate(paths):
   progress.setLabelText(f"{i+1} / {len(paths)}  •  {path.name}")
   progress.setValue(i)
   QApplication.processEvents()
   if progress.wasCanceled():break
   _,target,error=next(jobs)
   if target:saved+=1
   else:errors.append(f"{path.name} — {error}")
  progress.close()
  summary=f"Сохранено {saved} из {len(paths)}  •  Ошибок {len(errors)}"
  self.status.setText(summary)
  box=QMessageBox(self)
  box.setWindowTitle("Пакетная конвертация")
  box.setText(summary)
  box.setInformativeText(folder)
  if errors:box.setDetailedText("\n".join(errors))
  box.exec()

 def open_map(self,path=None):
  if not path:
   f,_=QFileDialog.getOpenFileName(self,"Карта Warcraft III","","Карты (*.w3x *.w3m)")
   if not f:return
   path=Path(f)
  try:
   dialog=MapWindow(self,path)
   dialog.show()
  except Exception as exc:QMessageBox.warning(self,"Карта",str(exc))

 def open_file(self):
  f,_=QFileDialog.getOpenFileName(self,"Открыть","","Текстуры и карты (*.blp *.dds *.png *.jpg *.jpeg *.tga *.bmp *.w3x *.w3m)")
  if f:self.add(Path(f))
 def open_folder(self):
  f=QFileDialog.getExistingDirectory(self,"Выбрать папку")
  if f:
   for p in sorted(Path(f).rglob("*")):
    if p.is_file() and p.suffix.lower() in EXT:self.add(p)
 def add(self,p):
  p=Path(p)
  if p.suffix.lower() in (".w3x",".w3m"):return self.open_map(p)
  if p.is_dir():
   for x in p.rglob("*"):
    if x.is_file() and x.suffix.lower() in EXT:self.add(x)
  elif p.suffix.lower() in EXT:
   if not any(self.files.item(i).data(Qt.UserRole)==str(p) for i in range(self.files.count())):
    it=QListWidgetItem(p.name); it.setToolTip(str(p)); it.setData(Qt.UserRole,str(p)); self.files.addItem(it); self.files.setCurrentItem(it)
    if self.search.text():self.filter_files()
    else:self.counter.setText(f"Текстур  {self.files.count()}")
   self.load(p)
 def drop_paths(self,e):
  for url in e.mimeData().urls():
   if not url.isLocalFile() or not url.toLocalFile():continue
   path=Path(url.toLocalFile())
   if path.is_dir() or path.suffix.lower() in (*EXT,".w3x",".w3m"):yield path
 def dragEnterEvent(self,e):
  if any(self.drop_paths(e)):e.acceptProposedAction()
 def dropEvent(self,e):
  paths=list(self.drop_paths(e))
  if paths:
   e.acceptProposedAction()
   self.search.clear()
   for path in paths:self.add(path)
 def read_image(self,p,level=0):
  if p.suffix.lower() in (".blp",".dds"):
   data=p.read_bytes()
   if data[:4]==b"BLP1":return decode_blp(data,level)
   return decode(data,level)
  with Image.open(p) as src:
   im=src.convert("RGBA")
   return im,dict(format=src.format,width=im.width,height=im.height,mips=1,alpha=8)

 def load(self,p,level=None):
  if self.job is not None:return
  if level is None:level=self.levels.get(p,0)
  try:
   im,meta=self.read_image(p,level)
   if self.path is not None:
    self.edits[self.path,self.level]=(self.mask,self.slider.value(),self.invert.isChecked(),self.before_ai,self.zoom,self.alpha_mode)
   self.path=p
   self.levels[p]=self.level=level
   self.show_document(p)
   self.steps=0
   self.im,self.meta=im,meta
   self.original=im.copy()
   self.mask,value,invert,self.before_ai,self.zoom,self.alpha_mode=self.edits.pop((p,level),(None,100,False,None,1,False))
   self.zoomlabel.setText(f"{int(self.zoom*100)}%")
   self.uv.setEnabled(True)
   self.ai.setEnabled(True)
   self.undo_ai.setEnabled(self.before_ai is not None)
   self.restore_controls(value,invert)
   self.change_alpha()
   self.mip.blockSignals(True)
   self.mip.clear()
   self.mip.addItems([str(i) for i in range(meta["mips"])])
   self.mip.setCurrentIndex(level)
   self.mip.blockSignals(False)
   item=self.files.currentItem()
   if item and item.data(Qt.UserRole)==str(p) and item.icon().isNull():
    thumb=im.copy()
    thumb.thumbnail((96,96))
    item.setIcon(QIcon(qpix(thumb)))
   self.update_info()
   self.status.setText("ОТКРЫТО  •  "+p.name)
  except Exception as e:QMessageBox.critical(self,"Ошибка",str(e))

 def change_mip(self,i):
  if self.path and i>=0:self.load(self.path,i)

 def remove_background(self):
  if self.im is None or self.job is not None:return
  self.job=CutoutJob(self.im,self)
  self.job.finished.connect(self.apply_cutout)
  self.ai.setText("Выделяю объект…")
  self.centralWidget().setEnabled(False)
  self.setAcceptDrops(False)
  self.status.setText("ИИ  •  УДАЛЕНИЕ ФОНА НА ЭТОМ КОМПЬЮТЕРЕ")
  self.job.start()

 def apply_cutout(self):
  job,self.job=self.job,None
  job.deleteLater()
  self.centralWidget().setEnabled(True)
  self.setAcceptDrops(True)
  self.ai.setText("Удалить фон ИИ")
  if job.image is not self.im:return
  if job.error:
   self.status.setText("ФОН НЕ ИЗМЕНЁН")
   QMessageBox.warning(self,"Удаление фона",job.error)
   return
  if excessive_removal(self.im,job.mask):
   self.status.setText("ИИ выделил меньше 20% исходной непрозрачности")
   prompt=QMessageBox(self)
   prompt.setWindowTitle("Проверить выделение")
   prompt.setText("ИИ убирает больше 80% непрозрачности. Для UV-развёрток лучше выбрать фон по цвету.")
   picker=prompt.addButton("Пипетка UV",QMessageBox.ActionRole)
   proceed=prompt.addButton("Применить ИИ",QMessageBox.AcceptRole)
   prompt.addButton("Отмена",QMessageBox.RejectRole)
   prompt.setDefaultButton(picker)
   prompt.exec()
   if prompt.clickedButton()==picker:self.remove_color()
   if prompt.clickedButton()!=proceed:return
  self.apply_mask(job.mask)

 def remove_color(self):
  if self.im is None or self.job is not None:return
  dialog=UVDialog(self,self.im)
  if dialog.exec()==QDialog.Accepted:self.apply_mask(dialog.mask)
  dialog.deleteLater()

 def apply_mask(self,mask):
  self.before_ai=(self.mask,self.slider.value(),self.invert.isChecked())
  self.mask=mask
  self.restore_controls(100,False)
  self.undo_ai.setEnabled(True)
  self.alpha_mode=False
  self.compare.setChecked(False)
  self.keepalpha.setChecked(True)
  self.checker.setChecked(True)
  self.change_alpha()
  self.status.setText("ФОН УДАЛЁН  •  ПРОВЕРЬТЕ КРАЯ И ЭКСПОРТИРУЙТЕ PNG С ПРОЗРАЧНОСТЬЮ")

 def undo_cutout(self):
  if self.before_ai is None:return
  self.mask,value,invert=self.before_ai
  self.before_ai=None
  self.undo_ai.setEnabled(False)
  self.restore_controls(value,invert)
  self.change_alpha()
  self.status.setText("УДАЛЕНИЕ ФОНА ОТМЕНЕНО")

 def check_update(self):
  if self.update_job or self.job:return
  if not getattr(sys,"frozen",False) or sys.platform!="win32":
   QMessageBox.information(self,"Обновление","Обновление доступно в EXE для Windows.")
   return
  self.update_btn.setText("Проверка…")
  self.update_btn.setEnabled(False)
  self.status.setText("Проверка версии и загрузка обновления…")
  self.update_job=UpdateJob(self)
  self.update_job.finished.connect(self.finish_update)
  self.update_job.start()

 def finish_update(self):
  job=self.update_job
  job.deleteLater()
  self.update_job=None
  self.update_btn.setEnabled(True)
  self.update_btn.setText("Обновить")
  if job.error:
   self.status.setText("Обновление не установлено")
   QMessageBox.warning(self,"Обновление",job.error)
   return
  if not job.release:
   self.status.setText("Установлена последняя версия "+win.VERSION)
   QMessageBox.information(self,"Обновление",self.status.text())
   return
  self.status.setText("Загружено "+job.release[0])
  try:
   if self.job:
    QMessageBox.information(self,"Обновление","Повторите обновление после обработки изображения.")
    return
   msg=f"Установить {job.release[0]} и перезапустить программу? Несохранённые правки будут потеряны. Резервная копия EXE останется рядом с программой."
   if QMessageBox.question(self,"Обновление",msg,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
    self.status.setText("Обновление отменено")
    return
   win.launch_swap(Path(sys.executable),job.staged,job.release[3],os.getpid())
   job.staged=None
   self.close()
   QApplication.quit()
  except OSError as exc:QMessageBox.warning(self,"Обновление",str(exc))
  finally:
   if job.staged:shutil.rmtree(job.staged.parent,ignore_errors=True)

 def closeEvent(self,event):
  if self.update_job:
   self.status.setText("Дождитесь окончания проверки обновления")
   event.ignore()
   return
  if self.job is not None:
   event.ignore()
   return
  self.settings.setValue("panels040",self.split.saveState())
  self.settings.setValue("grid",self.grid.isChecked())
  self.settings.setValue("checker",self.checker.isChecked())
  super().closeEvent(event)

 def reset_alpha(self):
  self.before_ai=None
  self.undo_ai.setEnabled(False)
  self.uv.setEnabled(self.original is not None)
  self.ai.setEnabled(self.original is not None)
  self.mask=None
  self.restore_controls(100,False)
  self.change_alpha()

 def restore_controls(self,value,invert):
  for widget in (self.slider,self.invert):
   widget.blockSignals(True)
  self.slider.setValue(value)
  self.invert.setChecked(invert)
  for widget in (self.slider,self.invert):
   widget.blockSignals(False)

 def import_mask(self):
  if self.original is None:return
  f,_=QFileDialog.getOpenFileName(self,"Маска яркости","","Images (*.png *.bmp *.jpg *.tga)")
  if not f:return
  try:
   with Image.open(f) as src:
    if src.size!=self.original.size:raise ValueError("Размер маски должен совпадать с текстурой")
    self.mask=src.convert("L")
   self.change_alpha()
  except Exception as e:QMessageBox.warning(self,"Alpha",str(e))

 def change_alpha(self,*args):
  v=self.slider.value()
  self.alabel.setText(f"Непрозрачность   {v}%")
  if self.original is None:return
  self.im=self.original.copy()
  mask=self.mask if self.mask is not None else self.original.getchannel("A")
  invert=self.invert.isChecked()
  self.im.putalpha(mask.point(lambda a:round((255-a if invert else a)*v/100)))
  self.invalidate()

 def output_codec(self):
  return (self.blp_codec if self.format.currentText()=="BLP1" else self.codec).currentText()

 def scale_output(self,step):
  if self.im is None:return
  steps=self.steps+step if step else 0
  if step<0 and max(self.im.size)*2**self.steps<2:return
  w,h=(max(1,int(side*2**steps)) for side in self.im.size)
  if step>0 and (max(w,h)>16384 or w*h>67108864):
   self.status.setText("Достигнут предел размера экспорта")
   return
  self.steps=steps
  self.invalidate()

 def encoded(self):
  if self.payload is None:
   self.payload=encode(resize_output(self.im,self.steps),self.format.currentText(),self.output_codec(),self.mips.isChecked(),self.keepalpha.isChecked())
  return self.payload

 def invalidate(self,*args):
  self.payload=self.result=None
  compressed=self.format.currentText()!="PNG"
  self.comparison.setVisible(compressed and self.im is not None and not self.preview.mode)
  blp=self.format.currentText()=="BLP1"
  self.codec.setVisible(compressed and not blp)
  self.blp_codec.setVisible(blp)
  if self.im is not None:
   w,h=(max(1,int(side*2**self.steps)) for side in self.im.size)
   self.output_size.setText(f"На выходе   {w} × {h} пикс.")
  else:self.output_size.setText("Размер текстуры при экспорте")
  self.mips.setVisible(compressed)
  self.codec.setEnabled(compressed)
  self.mips.setEnabled(compressed)
  self.compare.setEnabled(not self.preview.mode and compressed and self.im is not None)
  if not compressed:self.compare.setChecked(False)
  self.render()

 def render(self,*args,canvas=None):
  if self.im is None:return
  im=self.im
  if self.compare.isChecked():
   try:
    if self.result is None:
     self.result=decode(self.encoded())[0]
     if self.result.size!=im.size:self.result=self.result.resize(im.size,Image.Resampling.LANCZOS)
    split=round(im.width*self.divider.value()/100)
    im=im.copy()
    im.paste(self.result.crop((split,0,im.width,im.height)),(split,0))
   except Exception as e:
    self.compare.setChecked(False)
    QMessageBox.warning(self,"Сравнение",str(e))
    return
  if self.alpha_mode:im=im.getchannel("A").convert("RGBA")
  (canvas or self.preview).show_texture(im,self.zoom,self.checker.isChecked(),self.divider.value() if self.compare.isChecked() else None)

 def game_preview(self):
  if not self.path:
   self.status.setText("Сначала откройте текстуру")
   return
  source=self.path
  def read(name):
   target=source.with_name(name)
   if not target.is_file():
    target=next((x for x in source.parent.iterdir() if x.name.casefold()==name.casefold()),target)
   return target.read_bytes()
  dialog=GamePreview(self,source.name,read)
  dialog.exec()
  dialog.deleteLater()

 def validate(self):
  if not self.path:return
  try:
   for i in range(self.meta.get("expected",self.meta["mips"])):self.read_image(self.path,i)
   QMessageBox.information(self,"Проверка","Все доступные уровни прочитаны")
  except Exception as e:QMessageBox.critical(self,"Ошибка проверки",str(e))

 def convert(self):
  if self.im is None:return
  fmt=self.format.currentText()
  ext={"PNG":"png","BLP1":"blp","DDS":"dds","BLP2":"blp"}[fmt]
  f,_=QFileDialog.getSaveFileName(self,"Конвертация",self.path.stem+"_out."+ext,f"{fmt} (*.{ext})")
  if not f:return
  try:
   Path(f).write_bytes(self.encoded())
   self.status.setText("СОХРАНЕНО  •  "+f)
  except Exception as e:QMessageBox.critical(self,"Ошибка",str(e))
 def update_info(self):
  self.info.setText(f"<b>{self.path.name}</b><br><br>Формат: {self.meta['format']}<br>Размер: {self.im.width} × {self.im.height}<br>Alpha: {self.meta['alpha']} бит<br>Mipmap: {self.meta['mips']}<br>Файл: {self.path.stat().st_size/1024:.1f} KB")
  colors=len(self.im.convert("RGB").getcolors(maxcolors=1000000) or []); self.analysis.setText(f"РАЗМЕРЫ  {self.im.width} × {self.im.height}\n\nУНИКАЛЬНЫЕ ЦВЕТА  {colors:,}\n\nALPHA  {'ЕСТЬ' if self.meta['alpha'] else 'НЕТ'}")
 def setzoom(self,f,reset=False):self.zoom=1 if reset else max(.1,min(8,self.zoom*f)); self.zoomlabel.setText(f"{int(self.zoom*100)}%"); self.render()
 def toggle_alpha(self):self.alpha_mode=not self.alpha_mode; self.render()
 def export_png(self):
  if self.im is None:return
  f,_=QFileDialog.getSaveFileName(self,"Экспорт PNG",self.path.stem+".png","PNG (*.png)")
  if not f:return
  try:
   Path(f).write_bytes(encode(resize_output(self.im,self.steps),"PNG",None,False,self.keepalpha.isChecked()))
   self.status.setText("PNG ЭКСПОРТИРОВАН")
  except OSError as exc:QMessageBox.warning(self,"Экспорт PNG",str(exc))
STYLE="""
QWidget {color:#ebf4ff; background:transparent; font-size:13px}
QFrame#glass,QFrame#panel {
 background:qlineargradient(x1:0,y1:0,x2:0.65,y2:1,
   stop:0 rgba(230,250,255,76),stop:0.17 rgba(185,221,255,34),
   stop:0.46 rgba(120,158,221,17),stop:0.86 rgba(14,24,55,62),stop:1 rgba(180,198,255,30));
 border:1px solid rgba(195,222,255,75);border-top-color:rgba(232,250,255,172);
 border-left-color:rgba(218,245,255,112);border-radius:19px}
#brand {font-size:21px;font-weight:700;letter-spacing:1px}
#muted,#status {color:#d1eafa;font-size:11px;letter-spacing:1px;padding:4px 10px}
#badge {background:rgba(163,137,255,36);color:#e4dcff;border:1px solid #8277bb;border-radius:13px;padding:6px 14px;font-size:11px}
#section {color:#e0faff;font-weight:700;letter-spacing:1px;font-size:12px;padding:5px 0 10px}
#preview,QListWidget,QTabWidget::pane {background:rgba(4,12,35,117);border:1px solid rgba(185,221,255,60);border-radius:11px}
QListWidget::item {padding:10px 6px}
QListWidget::item:selected,QTabBar::tab:selected {background:rgba(88,209,255,52);color:#bcf7ff;border-radius:7px}
QTabBar::tab {border:none;padding:8px;color:#e3edff}
QTabBar::tab:!selected {background:transparent}
QTabBar#documents::tab {padding:8px 15px 8px 12px;margin-right:4px;background:rgba(13,25,53,95);border-radius:8px;color:#c0d4f1}
QTabBar#documents::tab:selected {background:rgba(92,205,255,48);color:white;border-bottom:2px solid #78eaff}
QTabBar#documents::tab:hover {background:rgba(117,181,255,58)}
QSlider::groove:horizontal {height:5px;border-radius:2px;background:#22365a}
QSlider::sub-page:horizontal {background:#69daef;border-radius:2px}
QSlider::handle:horizontal {width:13px;margin:-4px 0;border-radius:6px;background:#c4f6ff}
QToolButton {background:rgba(127,221,255,42);border:1px solid rgba(187,231,255,110);
 border-radius:9px;padding:9px 30px 9px 16px;font-weight:bold}
QToolButton:hover {background:rgba(127,221,255,75)}
QToolButton::menu-button {width:23px;border-left:1px solid rgba(187,231,255,90)}
QMenu {background:#162544;border:1px solid #536a90;padding:5px}
QMenu::item {padding:8px 18px}
QMenu::item:selected {background:#305478}
QPushButton,QComboBox,QSpinBox {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(220,244,255,55),stop:1 rgba(160,198,255,16));
 border:1px solid rgba(198,227,255,75);border-top-color:rgba(225,247,255,145);border-radius:9px;padding:8px 12px}
QPushButton[kind="primary"] {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #a9fbff,stop:0.5 #76dcff,stop:1 #b9baff);color:#0a2141;font-weight:bold}
QPushButton[kind="violet"] {background:rgba(172,134,255,70)}
QPushButton:hover,QComboBox:hover,QSpinBox:hover {border-color:#84eaff}
QPushButton:pressed {background:#5277ac;color:white}
QComboBox QAbstractItemView,QMessageBox,QDialog,QToolTip {background:#192a49;color:white}
QSplitter::handle {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0.39 transparent,stop:0.4 rgba(195,229,255,95),stop:0.6 rgba(195,229,255,95),stop:0.61 transparent);margin:38px 0}
QSplitter::handle:hover {background:rgba(88,209,255,85);margin:24px 0;border-radius:5px}
QLineEdit#search {background:rgba(4,12,35,135);border:1px solid rgba(185,221,255,82);border-radius:9px;padding:8px}
QLineEdit#search:focus {border-color:#78eaff}
QListWidget::item:selected {border-left:3px solid #78eaff;background:rgba(88,209,255,54)}
#preview {background:rgba(4,10,30,175)}
QListWidget::item:hover {background:rgba(170,233,255,24)}
QPushButton:focus {border-color:#b9f4ff}
QCheckBox {spacing:8px;padding:3px}
QCheckBox::indicator {width:14px;height:14px;border:1px solid rgba(212,236,255,140);border-radius:4px;background:rgba(15,24,40,80)}
QCheckBox::indicator:checked {image:url("ICON_ROOT/check.svg");background:rgba(88,209,255,65);border-color:#78eaff}
QTabBar#documents::close-button {image:url("ICON_ROOT/close.svg");width:12px;height:12px;right:5px}
QTabBar#documents::close-button:hover {background:rgba(255,255,255,45);border-radius:6px}
QComboBox {padding-right:26px}
QComboBox::drop-down {width:23px;border:none}
QComboBox::down-arrow,QToolButton::menu-arrow {image:url("ICON_ROOT/down.svg");width:14px;height:14px}
QToolButton::menu-arrow {subcontrol-position:center right;right:5px}
QComboBox QAbstractItemView {selection-background-color:#305478;padding:4px}
"""
def main():
 app=QApplication(sys.argv[:1])
 app.setStyle("Fusion")
 w=Window()
 w.setWindowTitle("BLP Laboratory "+win.VERSION+" — Glass Edition")
 w.show()
 if sys.platform=="win32" and getattr(sys,"frozen",False):
  try:win.register(Path(sys.executable))
  except OSError as exc:w.status.setText("Открыть с помощью • "+str(exc))
 for arg in sys.argv[1:]:
  path=Path(arg)
  if path.is_file() and path.suffix.lower() in (*EXT,".w3x",".w3m"):w.add(path)
 sys.exit(app.exec())
if __name__=="__main__":main()
