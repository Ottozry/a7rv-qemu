"""Read-only view of the most recently committed slot 1. Independent of playback."""
from pathlib import Path
from viewer import C,G,Q,Qt,label,button,row
from .photos import Photos

class Browser(Q.QDialog):
    def __init__(self,parent,card):
        super().__init__(parent)
        self.setWindowTitle('存储卡 1    /    导出原文件')
        self.setMinimumWidth(680)
        self.setMinimumHeight(484)
        layout=Q.QVBoxLayout(self)
        layout.setContentsMargins(22,20,22,18)
        layout.setSpacing(12)
        heading=row(layout)
        heading.addWidget(label('DCIM   /   100MSDCF','section'))
        heading.addStretch(1)
        heading.addWidget(label('%.1f MiB 已用   ·   1 GiB   ·   FAT32'%(card.used/2**20),'sub'))
        images=row(layout,14)
        self.files=Q.QListWidget()
        self.files.setFixedWidth(176)
        self.files.setSelectionMode(Q.QAbstractItemView.ExtendedSelection)
        images.addWidget(self.files)
        detail=Q.QVBoxLayout()
        images.addLayout(detail,1)
        self.preview=label('选择已保存的照片')
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(438,292)
        self.preview.setStyleSheet('background:#111417;border-radius:6px')
        detail.addWidget(self.preview,1)
        self.caption=label('','sub')
        detail.addWidget(self.caption)
        self.card=card
        self.keys=sorted(card.items,key=lambda k:(k[:-4],k.endswith('.JPG')),reverse=True)
        for key in self.keys:self.files.addItem(key.rsplit('/',1)[-1])
        self.files.currentRowChanged.connect(self.choose)
        self.files.itemSelectionChanged.connect(self.selection)
        self.status=label('读卡器只显示上次写入完成的文件。可按住 Ctrl 或 Shift 多选。','sub',True)
        layout.addWidget(self.status)
        actions=row(layout)
        actions.addWidget(button('全选',self.files.selectAll,'secondary'))
        actions.addStretch(1)
        actions.addWidget(button('关闭',self.reject,'secondary'))
        self.save=button('导出',self.export,'go')
        actions.addWidget(self.save)
        if self.keys:self.files.setCurrentRow(0)
        else:self.preview.setText('这张卡里还没有照片')
        self.selection()

    def selection(self):
        count=len(self.files.selectedItems())
        self.save.setEnabled(bool(count))
        self.save.setText(f'导出原文件（{count}）…' if count else '导出原文件…')

    def choose(self,index):
        if index<0:return
        key=self.keys[index]
        raw=key.endswith('.ARW')
        size=self.card.card.files[key][0]/2**20
        self.preview.clear()
        self.caption.setText(('ARW    ·    内嵌预览' if raw else 'JPEG')+f'    ·    {size:.2f} MiB')
        try:
            buf=C.QBuffer()
            data,active=self.card.preview(key)
            buf.setData(data)
            buf.open(C.QIODevice.ReadOnly)
            reader=G.QImageReader(buf,b'jpeg')
            dims=reader.size()
            if not dims.isValid() or dims.width()>9504 or dims.height()>6336:
                raise ValueError('JPEG size')
            w,h=active or (dims.width(),dims.height())
            self.caption.setText(self.caption.text()+f'    ·    {w} × {h}')
            reader.setScaledSize(dims.scaled(438,292,Qt.KeepAspectRatio))
            image=reader.read()
            if image.isNull():raise ValueError('JPEG preview')
            self.preview.setPixmap(G.QPixmap.fromImage(image))
        except (OSError,ValueError):
            self.preview.setText('此文件无法预览')

    def export(self):
        dest=Q.QFileDialog.getExistingDirectory(self,'将原文件保存到…',str(Path.home()/'Pictures'))
        if not dest:return
        items=[self.keys[self.files.row(it)] for it in self.files.selectedItems()]
        try:
            for key in items:self.card.export(key,dest)
            self.status.setText(f'已校验 {len(items)} 个原文件，同名的不同内容会自动编号。\n{dest}')
        except (OSError,ValueError) as err:
            self.status.setText('导出未完成，请检查剩余空间和目录权限。'+str(err)[:130])
