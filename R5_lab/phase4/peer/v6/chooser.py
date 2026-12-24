"""Qt boot selector. Only the selected digest is used to bind the body."""
from pathlib import Path
from viewer import C,Q,Qt,STYLE,label,row,button
from body_store import directory
from v6.firmware import choose,TITLES,KERNEL
from v6.library import candidates,install
from stock import digest

class Notice(Q.QDialog):
    """A text-only confirmation, identical on Windows and the headless Qt platform."""
    def __init__(self,parent,title,description,positive=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(480)
        v=Q.QVBoxLayout(self)
        v.setContentsMargins(24,24,24,24)
        v.setSpacing(16)
        v.addWidget(label(title,'section'))
        v.addWidget(label(description,'sub',True))
        buttons=row(v)
        buttons.addStretch()
        if positive:
            cancel=button('取消',self.reject,'secondary')
            cancel.setDefault(True)
            buttons.addWidget(cancel)
        self.yes=button(positive or '知道了',self.accept,'go')
        self.yes.setMinimumWidth(105)
        buttons.addWidget(self.yes)

class Import(Q.QDialog):
    def __init__(self,parent,path,template):
        super().__init__(parent)
        self.setWindowTitle('导入本地固件')
        self.setMinimumWidth(525)
        l=Q.QVBoxLayout(self)
        l.setContentsMargins(24,24,24,24)
        l.setSpacing(14)
        l.addWidget(label('导入到本地镜像库','section'))
        l.addWidget(label(path.name,'sub',True))
        self.title=Q.QLineEdit(path.stem[:42])
        self.title.setPlaceholderText('给这次实验命名')
        self.title.setMaxLength(42)
        l.addWidget(self.title)
        self.template=Q.QComboBox()
        if path.suffix.lower()=='.so':
            l.addWidget(label('应用资源模板','section'))
            for k,v in TITLES.items():
                try:choose(k)
                except (ValueError,KeyError,OSError):continue
                self.template.addItem(v,k)
            self.template.setCurrentIndex(max(0,self.template.findData(template)))
            l.addWidget(self.template)
        l.addWidget(label('只导入自己信任的 A7R V 实验构建。将使用 4.00 内核和独立机身。每个不同的镜像约占 492 MiB，不写回源文件。','sub',True))
        foot=row(l)
        foot.addStretch()
        foot.addWidget(button('取消',self.reject,'secondary'))
        yes=button('确认导入',self.accept,'go')
        yes.setMinimumWidth(110)
        foot.addWidget(yes)

class Check(C.QThread):
    def __init__(self,parent,boot,request=None):
        super().__init__(parent)
        self.boot=boot
        self.request=request
        self.error=None
    def run(self):
        try:
            if self.request:self.boot=install(*self.request)
            else:
                self.boot=choose(self.boot.key)
                if digest(self.boot.path)!=self.boot.sha:raise ValueError('启动文件已变化，请重新导入或检查原镜像')
        except Exception as exc:self.error=str(exc) or '读取失败'

class Chooser(Q.QDialog):
    version='0.6'
    def bind(self,b):
        return b
    def body_status(self,b):
        return ('已找到独立存档，启动时读取上次设置。' if (directory(b.user)/'body.bin').is_file()
                else '首次启动此版本需要设置语言和日期。')
    def __init__(self,parent=None,selected='stock'):
        super().__init__(parent)
        self.setWindowTitle('α7R V   /   启动固件')
        self.setStyleSheet(STYLE+"""
        QListWidget {background:#181c21; border:1px solid #30363d; border-radius:10px; padding:6px; outline:0}
        QListWidget::item {border-radius:6px;padding:12px 10px;border:1px solid transparent}
        QListWidget::item:hover {background:#252b32}
        QListWidget::item:selected {background:#3d291f;color:#ffc197;border:1px solid #a65c31}
        QLineEdit,QComboBox {padding:9px 12px;border:1px solid #454b54;border-radius:6px;background:#20262d}
        """)
        self.resize(754,448)
        self.boot=None
        self.job=None
        v=Q.QVBoxLayout(self)
        v.setContentsMargins(26,22,26,22)
        v.setSpacing(16)
        h=row(v)
        h.addWidget(label('α7R V','brand'))
        h.addSpacing(5)
        h.addWidget(label('选择启动固件','section'))
        h.addStretch()
        h.addWidget(label('ARM64    /    v'+self.version,'mono'))
        self.list=Q.QListWidget()
        self.list.setMinimumWidth(295)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.currentRowChanged.connect(self.sync)
        self.list.itemDoubleClicked.connect(lambda item:self.start())
        col=row(v,16)
        col.addWidget(self.list,5)
        box=Q.QFrame()
        box.setObjectName('controls')
        col.addWidget(box,6)
        pane=Q.QVBoxLayout(box)
        pane.setContentsMargins(19,18,19,18)
        pane.setSpacing(9)
        self.badge=label('','state')
        self.info=label('','sub',True)
        self.info.setMinimumHeight(42)
        self.hashes=label('','mono')
        self.hashes.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.slot=label('','sub',True)
        pane.addWidget(self.badge)
        pane.addWidget(self.info)
        pane.addStretch()
        pane.addWidget(label('启动摘要    SHA-256','section'))
        pane.addWidget(self.hashes)
        pane.addStretch()
        pane.addWidget(self.slot)
        self.hint=label('只启动兼容的离线虚拟机镜像。可导入 .cpio、nflasha15 分区或 appFw.so。','sub',True)
        v.addWidget(self.hint)
        actions=row(v,10)
        self.add=button('导入本地镜像…',self.import_file,'secondary')
        actions.addWidget(self.add)
        actions.addStretch()
        self.cancel=button('取消',self.reject,'secondary')
        self.go=button('启动相机',self.start,'go')
        self.go.setDefault(True)
        self.go.setMinimumWidth(132)
        actions.addWidget(self.cancel)
        actions.addWidget(self.go)
        self.reload(selected)
    def reload(self,wanted):
        self.list.clear()
        self.items=[self.bind(b) for b in candidates()]
        idx=0
        for j,b in enumerate(self.items):
            entry=Q.QListWidgetItem(b.title)
            entry.setToolTip(b.title+'\n'+b.sha)
            self.list.addItem(entry)
            if b.key==wanted:idx=j
        if self.items:self.list.setCurrentRow(idx)
        else:
            self.hint.setText('没有找到可用镜像，请检查 build/v5.cpio 和对应清单。')
            self.go.setEnabled(False)
    def sync(self,j):
        if j<0:return
        b=self.items[j]
        official=b.key=='stock'
        self.badge.setText('原厂应用    /    4.00' if official else
                           '本地导入    /    实验镜像' if b.key not in TITLES else '社区应用    /    实验镜像')
        self.badge.setStyleSheet('color:'+('#9be4b9' if official else '#ffb378'))
        self.info.setText('ILCE-7RM5 的 4.00 内核和应用，搭配虚拟镜头与传感器。' if official else
                         '使用 4.00 内核与导入的应用分区。仅在兼容此板卡时可启动。' if b.key not in TITLES else
                         '使用 4.00 内核与 Hearts-Ace 4.83 社区应用。应用可能改变原厂菜单和行为。')
        self.hashes.setText('Kernel     '+KERNEL[:18]+'\nAppFw      '+b.ap[:18]+'\nImage      '+b.sha[:18])
        self.hashes.setToolTip('Kernel  '+KERNEL+'\nAppFw  '+b.ap+'\nImage  '+b.sha)
        self.slot.setText(self.body_status(b)+'\n不同镜像的机身设置彼此独立。')
    def import_file(self):
        file,_=Q.QFileDialog.getOpenFileName(self,'选择本地构建','','虚拟机固件 (*.cpio *.img *.ext2 nflasha15 *.so);;所有文件 (*)')
        if not file:return
        index=self.list.currentRow()
        form=Import(self,Path(file),self.items[index].key if index>=0 else 'stock')
        if form.exec_()==Q.QDialog.Accepted:
            self.run_job((file,form.title.text(),form.template.currentData() or 'stock'))
    def start(self):
        if self.list.currentRow()>=0 and not self.job:self.run_job()
    def run_job(self,request=None):
        if self.job:return
        for w in (self.list,self.add,self.go,self.cancel):w.setEnabled(False)
        self.hint.setText('正在生成实验副本并回读应用，请稍候…' if request else '正在核对启动镜像完整性…')
        self.job=Check(self,None if request else self.items[self.list.currentRow()],request)
        self.job.finished.connect(self.job_finished)
        self.job.start()
    def job_finished(self):
        job=self.job
        self.job=None
        for w in (self.list,self.add,self.go,self.cancel):w.setEnabled(True)
        self.go.setEnabled(bool(self.items))
        if job.error:
            self.hint.setText('未启动，请检查文件或改选另一镜像。')
            Notice(self,'镜像检查未通过',job.error[:450]).exec_()
        elif job.request:
            self.reload(job.boot.key)
            self.hint.setText('镜像已通过结构校验，选中后可启动。相同内容沿用原有机身。')
        else:
            self.boot=self.bind(job.boot)
            self.accept()
        job.deleteLater()
    def reject(self):
        if not self.job:super().reject()
    def closeEvent(self,e):
        if self.job:e.ignore()
        else:super().closeEvent(e)

