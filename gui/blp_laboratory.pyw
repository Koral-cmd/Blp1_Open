import sys,struct,tempfile,subprocess
from pathlib import Path
from io import BytesIO
from PIL import Image
from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QImage,QPixmap,QIcon
from PySide6.QtWidgets import *
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
RES=Path(getattr(sys,"_MEIPASS",ROOT))
EXT={".blp",".dds",".png",".jpg",".jpeg",".tga",".bmp"}
def u32(d,o): return struct.unpack_from("<I",d,o)[0]
def decode_blp(p,mip=0):
 d=Path(p).read_bytes()
 if len(d)<1180 or d[:4]!=b"BLP1": raise ValueError("Повреждённый BLP1")
 comp,ab,w,h,_,hm=[u32(d,x) for x in (4,8,12,16,20,24)]
 offs=[u32(d,28+4*i) for i in range(16)]; sizes=[u32(d,92+4*i) for i in range(16)]; count=1
 if hm:
  while count<16 and offs[count] and sizes[count]: count+=1
 if mip>=count: raise ValueError("Mipmap отсутствует")
 off,size=offs[mip],sizes[mip]; mw,mh=max(1,w>>mip),max(1,h>>mip)
 if comp==0:
  hs=u32(d,156); im=Image.open(BytesIO(d[160:160+hs]+d[off:off+size])).convert("RGBA")
  if not ab: im.putalpha(255)
 else:
  if comp!=1: raise ValueError("Неизвестное сжатие BLP1")
  pal=d[156:1180]; n=mw*mh; ab=ab if ab in (1,4,8) else 0
  na=n if ab==8 else ((n+1)//2 if ab==4 else ((n+7)//8 if ab==1 else 0))
  idx=d[off:off+n]; a=d[off+n:off+n+na]; px=bytearray(n*4)
  for i,k in enumerate(idx):
   q=k*4; px[i*4:i*4+4]=bytes((pal[q+2],pal[q+1],pal[q],255))
   if ab==8:px[i*4+3]=a[i]
   elif ab==4:px[i*4+3]=((a[i>>1]>>((i&1)*4))&15)*17
   elif ab==1:px[i*4+3]=255 if ((a[i>>3]>>(i&7))&1) else 0
  im=Image.frombytes("RGBA",(mw,mh),bytes(px))
 return im,{"format":"BLP1","width":w,"height":h,"mips":count,"alpha":ab}
def qpix(im):
 im=im.convert("RGBA"); return QPixmap.fromImage(QImage(im.tobytes(),im.width,im.height,im.width*4,QImage.Format_RGBA8888).copy())
class Window(QMainWindow):
 def __init__(self):
  super().__init__(); self.setWindowTitle("BLP Laboratory — Glass Edition"); self.resize(1500,940); self.setMinimumSize(1100,700); self.setAcceptDrops(True)
  ico=RES/"assets"/"BLP-Laboratory.ico"
  if ico.exists(): self.setWindowIcon(QIcon(str(ico)))
  self.path=None; self.im=None; self.original=None; self.meta={}; self.alpha_mode=False; self.zoom=1
  self.build(); self.setStyleSheet(STYLE)
 def panel(self,name):
  f=QFrame(); f.setObjectName("panel"); l=QVBoxLayout(f); l.setContentsMargins(14,14,14,14); t=QLabel(name); t.setObjectName("section"); l.addWidget(t); return f
 def build(self):
  root=QWidget(); self.setCentralWidget(root); v=QVBoxLayout(root); v.setContentsMargins(18,16,18,14); v.setSpacing(12)
  head=QFrame(); head.setObjectName("glass"); h=QHBoxLayout(head); h.setContentsMargins(18,12,18,12)
  mark=QLabel("◈"); mark.setPixmap(self.windowIcon().pixmap(46,46)); h.addWidget(mark); brand=QLabel("BLP LABORATORY"); brand.setObjectName("brand"); h.addWidget(brand); sub=QLabel("WARCRAFT III  /  TEXTURE WORKSPACE"); sub.setObjectName("muted"); h.addWidget(sub); h.addStretch(); badge=QLabel("GLASS EDITION"); badge.setObjectName("badge"); h.addWidget(badge); v.addWidget(head)
  bar=QFrame(); bar.setObjectName("glass"); row=QHBoxLayout(bar)
  for text,fn,kind in [("＋ Открыть",self.open_file,"primary"),("▤ Папка",self.open_folder,"cyan"),("⇩ Экспорт PNG",self.export_png,"violet")]:
   b=QPushButton(text); b.setProperty("kind",kind); b.clicked.connect(fn); row.addWidget(b)
  row.addStretch(); v.addWidget(bar)
  split=QSplitter(Qt.Horizontal); split.setHandleWidth(12); v.addWidget(split,1)
  left=self.panel("БИБЛИОТЕКА ФАЙЛОВ"); ll=left.layout(); self.files=QListWidget(); self.files.itemClicked.connect(lambda it:self.load(Path(it.data(Qt.UserRole)))); ll.addWidget(self.files); left.setMinimumWidth(210); left.setMaximumWidth(290); split.addWidget(left)
  center=self.panel("ПРЕДПРОСМОТР ТЕКСТУРЫ"); cl=center.layout(); self.preview=QLabel("Перетащите BLP / DDS / PNG сюда"); self.preview.setObjectName("preview"); self.preview.setAlignment(Qt.AlignCenter); self.preview.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored); cl.addWidget(self.preview,1)
  tools=QHBoxLayout(); self.zoomlabel=QLabel("100%"); tools.addWidget(self.zoomlabel)
  for text,fn in [("−",lambda:self.setzoom(.8)),("100%",lambda:self.setzoom(1,True)),("+",lambda:self.setzoom(1.25))]:
   b=QPushButton(text); b.clicked.connect(fn); tools.addWidget(b)
  tools.addWidget(QLabel("MIPMAP")); self.mip=QComboBox(); self.mip.addItem("0"); self.mip.currentIndexChanged.connect(self.change_mip); tools.addWidget(self.mip); tools.addStretch()
  a=QPushButton("Показать Alpha"); a.clicked.connect(self.toggle_alpha); tools.addWidget(a); cl.addLayout(tools); split.addWidget(center)
  right=self.panel("ИНСПЕКТОР"); rl=right.layout(); self.tabs=QTabWidget(); rl.addWidget(self.tabs)
  info=QWidget(); il=QVBoxLayout(info); self.info=QLabel("Откройте текстуру"); self.info.setWordWrap(True); il.addWidget(self.info); check=QPushButton("Проверить целостность"); check.clicked.connect(self.validate); il.addWidget(check); il.addStretch(); self.tabs.addTab(info,"Свойства")
  at=QWidget(); al=QVBoxLayout(at); al.addWidget(QLabel("КАНАЛ ПРОЗРАЧНОСТИ")); self.slider=QSlider(Qt.Horizontal); self.slider.setRange(0,100); self.slider.setValue(100); self.slider.valueChanged.connect(self.change_alpha); al.addWidget(self.slider); self.alabel=QLabel("100%"); al.addWidget(self.alabel); al.addStretch(); self.tabs.addTab(at,"Alpha")
  an=QWidget(); anl=QVBoxLayout(an); self.analysis=QLabel("Цветовой анализ появится после открытия"); self.analysis.setWordWrap(True); anl.addWidget(self.analysis); anl.addStretch(); self.tabs.addTab(an,"Анализ")
  conv=QFrame(); conv.setObjectName("glass"); cv=QVBoxLayout(conv); cv.addWidget(QLabel("КОНВЕРТАЦИЯ")); self.format=QComboBox(); self.format.addItems(["PNG","BLP1","BLP2","DDS"]); cv.addWidget(QLabel("Формат вывода")); cv.addWidget(self.format); self.quality=QSpinBox(); self.quality.setRange(1,100); self.quality.setValue(90); cv.addWidget(QLabel("Качество JPEG")); cv.addWidget(self.quality); self.mips=QCheckBox("Создавать mipmap"); self.mips.setChecked(True); cv.addWidget(self.mips); self.keepalpha=QCheckBox("Сохранять Alpha"); self.keepalpha.setChecked(True); cv.addWidget(self.keepalpha); go=QPushButton("КОНВЕРТИРОВАТЬ"); go.setProperty("kind","primary"); go.clicked.connect(self.convert); cv.addWidget(go); rl.addWidget(conv); split.addWidget(right); right.setMinimumWidth(265); right.setMaximumWidth(350); split.setSizes([230,930,310])
  self.status=QLabel("ГОТОВО  •  ПЕРЕТАЩИТЕ ТЕКСТУРУ В ОКНО"); self.status.setObjectName("status"); v.addWidget(self.status)
 def open_file(self):
  f,_=QFileDialog.getOpenFileName(self,"Открыть","","Textures (*.blp *.dds *.png *.jpg *.jpeg *.tga *.bmp)")
  if f:self.add(Path(f))
 def open_folder(self):
  f=QFileDialog.getExistingDirectory(self,"Выбрать папку")
  if f:
   for p in sorted(Path(f).rglob("*")):
    if p.is_file() and p.suffix.lower() in EXT:self.add(p)
 def add(self,p):
  p=Path(p)
  if p.is_dir():
   for x in p.rglob("*"):
    if x.is_file() and x.suffix.lower() in EXT:self.add(x)
  elif p.suffix.lower() in EXT:
   if not any(self.files.item(i).data(Qt.UserRole)==str(p) for i in range(self.files.count())):
    it=QListWidgetItem("◈  "+p.name); it.setData(Qt.UserRole,str(p)); self.files.addItem(it); self.files.setCurrentItem(it)
   self.load(p)
 def dragEnterEvent(self,e):
  if e.mimeData().hasUrls():e.acceptProposedAction()
 def dropEvent(self,e):
  for u in e.mimeData().urls():self.add(Path(u.toLocalFile()))
 def load(self,p):
  try:
   self.path=p
   if p.suffix.lower()==".blp" and p.read_bytes()[:4]==b"BLP1":self.im,self.meta=decode_blp(p)
   elif p.suffix.lower() in (".blp",".dds"):
    exe=next((x for x in (RES/"blp1_open.exe",RES/"blp1_open",ROOT/"blp1_open.exe") if x.exists()),None)
    if not exe:raise RuntimeError("Не найден Rust Core blp1_open.exe")
    with tempfile.TemporaryDirectory() as td:
     out=Path(td)/"preview.png"; cmd="dds-to-png" if p.suffix.lower()==".dds" else "to-png"; z=subprocess.run([str(exe),cmd,str(p),str(out)],capture_output=True,text=True)
     if z.returncode:raise RuntimeError(z.stderr or z.stdout)
     self.im=Image.open(out).convert("RGBA").copy()
    self.meta={"format":p.suffix.upper(),"width":self.im.width,"height":self.im.height,"mips":1,"alpha":8}
   else:self.im=Image.open(p).convert("RGBA"); self.meta={"format":p.suffix.upper(),"width":self.im.width,"height":self.im.height,"mips":1,"alpha":8}
   self.original=self.im.copy(); self.slider.setValue(100); self.mip.blockSignals(True); self.mip.clear(); self.mip.addItems([str(i) for i in range(self.meta["mips"])]); self.mip.blockSignals(False); self.update_info(); self.render(); self.status.setText("ОТКРЫТО  •  "+p.name)
  except Exception as e:QMessageBox.critical(self,"Ошибка",str(e))
 def update_info(self):
  self.info.setText(f"<b>{self.path.name}</b><br><br>Формат: {self.meta['format']}<br>Размер: {self.im.width} × {self.im.height}<br>Alpha: {self.meta['alpha']} бит<br>Mipmap: {self.meta['mips']}<br>Файл: {self.path.stat().st_size/1024:.1f} KB")
  colors=len(self.im.convert("RGB").getcolors(maxcolors=1000000) or []); self.analysis.setText(f"РАЗМЕРЫ  {self.im.width} × {self.im.height}\n\nУНИКАЛЬНЫЕ ЦВЕТА  {colors:,}\n\nALPHA  {'ЕСТЬ' if self.meta['alpha'] else 'НЕТ'}")
 def render(self):
  if self.im is None:return
  im=self.im.getchannel("A").convert("RGBA") if self.alpha_mode else self.im
  self.preview.setPixmap(qpix(im).scaled((self.preview.size()-QSize(24,24))*self.zoom,Qt.KeepAspectRatio,Qt.SmoothTransformation))
 def resizeEvent(self,e):super().resizeEvent(e); self.render()
 def setzoom(self,f,reset=False):self.zoom=1 if reset else max(.1,min(8,self.zoom*f)); self.zoomlabel.setText(f"{int(self.zoom*100)}%"); self.render()
 def toggle_alpha(self):self.alpha_mode=not self.alpha_mode; self.render()
 def change_alpha(self,v):
  self.alabel.setText(f"{v}%")
  if self.original:self.im=self.original.copy(); self.im.putalpha(self.im.getchannel("A").point(lambda a:int(a*v/100))); self.render()
 def change_mip(self,i):
  if self.path and self.path.suffix.lower()==".blp" and self.path.read_bytes()[:4]==b"BLP1":
   try:self.im,self.meta=decode_blp(self.path,i); self.original=self.im.copy(); self.update_info(); self.render()
   except Exception as e:QMessageBox.warning(self,"Mipmap",str(e))
 def validate(self):
  if not self.path:return
  try:
   if self.path.suffix.lower()==".blp":decode_blp(self.path); msg="BLP1 header and mipmap are readable."
   else:Image.open(self.path).verify(); msg="Image is readable."
   QMessageBox.information(self,"Проверка",msg)
  except Exception as e:QMessageBox.critical(self,"Ошибка проверки",str(e))
 def export_png(self):
  if self.im is None:return
  f,_=QFileDialog.getSaveFileName(self,"Экспорт PNG",self.path.stem+".png","PNG (*.png)")
  if f:self.im.save(f); self.status.setText("PNG ЭКСПОРТИРОВАН")
 def convert(self):
  if self.format.currentText()=="PNG":self.export_png()
  else:QMessageBox.information(self,"Конвертация","Экспорт BLP1/BLP2/DDS будет подключён следующим проходом. Сейчас доступен PNG.")
 def change_mip(self,i): 
  if self.path and self.path.suffix.lower()==".blp" and self.path.read_bytes()[:4]==b"BLP1":
   try:self.im,self.meta=decode_blp(self.path,i); self.original=self.im.copy(); self.update_info(); self.render()
   except Exception as e:QMessageBox.warning(self,"Mipmap",str(e))
STYLE="""
QWidget {color:#ebf4ff; background:transparent; font-size:13px}
QMainWindow {background:qlineargradient(x1:0,y1:0,x2:1,y2:0.65,stop:0 #105570,stop:0.34 #101e39,stop:0.65 #141b38,stop:1 #462f70)}
QFrame#glass,QFrame#panel {
 background:qlineargradient(x1:0,y1:0,x2:0.45,y2:1,stop:0 rgba(198,235,255,36),stop:1 rgba(12,21,49,115));
 border:1px solid rgba(198,228,255,52);border-top-color:rgba(224,248,255,105);border-radius:16px}
#brand {font-size:21px;font-weight:700;letter-spacing:1px}
#muted,#status {color:#b9daef;font-size:11px;letter-spacing:1px;padding:4px 10px}
#badge {background:rgba(163,137,255,36);color:#e4dcff;border:1px solid #8277bb;border-radius:13px;padding:6px 14px;font-size:11px}
#section {color:#abeaff;font-weight:700;letter-spacing:1px;font-size:12px;padding:5px 0 10px}
#preview,QListWidget,QTabWidget::pane {background:rgba(3,10,30,125);border:1px solid rgba(163,209,255,40);border-radius:11px}
QListWidget::item {padding:10px 6px}
QListWidget::item:selected,QTabBar::tab:selected {background:rgba(88,209,255,52);color:#bcf7ff;border-radius:7px}
QTabBar::tab {border:none;background:transparent;padding:8px;color:#c5d5ef}
QPushButton,QComboBox,QSpinBox {background:rgba(190,216,255,24);border:1px solid rgba(198,227,255,55);border-radius:9px;padding:8px 12px}
QPushButton[kind="primary"] {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #75e8ff,stop:1 #90b8ff);color:#0a2141;font-weight:bold}
QPushButton[kind="violet"] {background:rgba(172,134,255,70)}
QPushButton:hover,QComboBox:hover,QSpinBox:hover {border-color:#84eaff}
QPushButton:pressed {background:#5277ac;color:white}
QComboBox QAbstractItemView,QMessageBox,QDialog,QToolTip {background:#192a49;color:white}
QSplitter::handle {width:12px}
QCheckBox {spacing:8px;padding:3px}
"""
def main():
 app=QApplication(sys.argv); app.setStyle("Fusion"); w=Window(); w.show(); sys.exit(app.exec())
if __name__=="__main__":main()
