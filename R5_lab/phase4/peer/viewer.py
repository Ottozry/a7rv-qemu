"""Windows desktop for the stock camera running inside offline QEMU."""
from __future__ import annotations
import os
import sys
import time
from pathlib import Path
from PyQt5 import QtCore as C, QtGui as G, QtWidgets as Q
from camera import Camera,Guide,LABELS,HERE,BOOT,CLEAR,W,H,rgba,ROTARY,SYSTEMS,test_profile
from crop_slot import CropSlot,LABELS as CROP_LABELS
from peer_profiles import RECALL,OS
import session_store as logs

Qt=C.Qt
STYLE="""
QWidget {background:#13161a; color:#e8ebef; font-family:"Microsoft YaHei UI","Segoe UI",sans-serif; font-size:13px}
QLabel {background:transparent}
QLabel#brand {font-family:"Segoe UI";font-size:25px;font-weight:600}
QLabel#sub {color:#9fa8b3; font-size:12px}
QLabel#state {color:#9be4b9; font-size:13px;font-weight:600}
QLabel#section {color:#cad1d8; font-size:13px;font-weight:600}
QFrame#controls {background:#1b1f24; border:1px solid #2a3037; border-radius:14px}
QLabel#mono {color:#a8b2bf; font:12px "Consolas"}
QCheckBox#memory {color:#c2cad4; spacing:6px; font-size:12px}
QCheckBox#memory:checked {color:#ffbe90}
QCheckBox#memory:disabled {color:#858d98}
QFrame#rule {background:#34393f;border:none}
QPushButton {background:#292f36;border:1px solid #3b434b;border-radius:7px;min-height:33px;padding:0 10px}
QPushButton:hover {background:#363e47;border:1px solid #77818b}
QPushButton:pressed,QPushButton[hit="true"] {background:#91411d; border:1px solid #ff9c5a}
QPushButton:disabled {background:#21262b;color:#747d86;border-color:#2d343a}
QPushButton#go {background:#ef7939;color:#1c1008;border-color:#ff975c;font-weight:600}
QPushButton#go:hover {background:#ff985b}
QPushButton#go:pressed {background:#d9662a}
QPushButton#go:disabled {background:#2c2926;border-color:#493b32;color:#957461}
QPushButton#go,QPushButton#locale {padding:0 4px}
QPushButton#secondary {background:transparent;border:1px solid #363d45;color:#ced6df;min-height:30px}
QPushButton#secondary:hover {background:#282d34}
QPushButton#secondary:disabled {color:#646d77}
QPushButton#dial {min-height:27px;padding:0 3px;border-radius:5px}
QPushButton#dial[active="true"] {color:#ffbc8b;background:#432e22;border-color:#b86637;font-weight:600}
QPushButton#dial:disabled {color:#747d86;background:#21262b;border-color:#2d343a}
QPushButton#arrow {font-family:"Segoe UI Symbol"; font-size:18px;border-radius:9px}
QPushButton#enter {font-weight:600;border:1px solid #c47849;background:#353331;border-radius:14px}
QPushButton#enter:hover {background:#4b392e}
QPushButton#enter:pressed,QPushButton#enter[hit="true"] {background:#91411d}
QToolTip {background:#262c33;color:white;border:1px solid #626972; padding:5px}
"""

def label(s,style='',wrap=False):
    w=Q.QLabel(s)
    w.setObjectName(style)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.PlainText)
    return w

def button(s,slot,style='',tip=''):
    b=Q.QPushButton(s)
    b.setObjectName(style)
    b.setFocusPolicy(Qt.NoFocus)
    b.setCursor(Qt.PointingHandCursor)
    if tip:b.setToolTip(tip)
    b.clicked.connect(lambda checked=False:slot())
    return b

def row(layout,spacing=8):
    line=Q.QHBoxLayout()
    line.setSpacing(spacing)
    layout.addLayout(line)
    return line

class Display(Q.QWidget):
    """Show only the decoded raw image. No recreated Sony UI elements."""
    def __init__(self):
        super().__init__()
        self.picture=G.QImage()
        self.loading=None
        self.setMinimumSize(420,315)
        self.setSizePolicy(Q.QSizePolicy.Expanding,Q.QSizePolicy.Expanding)
    def put(self,raw):
        if raw:
            pixels=rgba(raw)
            self.picture=G.QImage(pixels,W,H,W*4,G.QImage.Format_RGBA8888).copy()
        else:self.picture=G.QImage()
        self.update()
    def boot_card(self,p):
        # This status view is confined to cold boot. It is never saved
        # as an LCD screenshot or drawn on top of a firmware screen.
        n,elapsed,notice=self.loading
        w=min(390,self.width()-60)
        p.translate((self.width()-w)//2,(self.height()-284)//2)
        def write(x,y,s,c,size,bold=False):
            f=G.QFont('Microsoft YaHei UI')
            f.setPixelSize(size)
            f.setBold(bold)
            p.setFont(f);p.setPen(G.QColor(c));p.drawText(x,y,s)
        write(0,23,'未能完成启动' if notice else '原厂系统正在启动','#f1f3f5',21,True)
        write(w-66,23,str(elapsed)+' s','#a9b3bf',16)
        stages=('四核 ARM64 内核','原厂 Linux 用户空间',getattr(self,'driver_stage','驱动与协处理器模型'),'屏幕交换服务','相机首帧')
        p.setRenderHint(G.QPainter.Antialiasing)
        for i,name in enumerate(stages):
            col='#9ed8b3' if i<n else '#ff934e' if i==n else '#39414b'
            p.setPen(Qt.NoPen);p.setBrush(G.QColor(col))
            p.drawRoundedRect(i*(w//5),48,w//5-4,4,2,2)
            y=86+i*32
            p.drawEllipse(2,y-9,7,7)
            write(20,y,name,'#e4e9ef' if i<=n else '#788491',14)
            write(w-55,y,'已就绪' if i<n else ('等待中' if i==n else ''),col,13)
        msg='还未取得首帧，可以点右上角重新开机。' if elapsed>85 else '启动时可以在右侧选择菜单语言。'
        write(0,264,('可打开本次目录检查启动记录。' if notice else msg),'#94a1b1',13)
    def paintEvent(self,ev):
        p=G.QPainter(self)
        p.fillRect(self.rect(),G.QColor('#090b0d'))
        if self.loading is not None:
            self.boot_card(p)
            p.end()
            return
        dims=C.QSize(W,H).scaled(self.size(),Qt.KeepAspectRatio)
        box=C.QRect(C.QPoint(),dims)
        box.moveCenter(self.rect().center())
        p.fillRect(box,Qt.black)
        if not self.picture.isNull():
            p.setRenderHint(G.QPainter.SmoothPixmapTransform,dims.width()!=W)
            p.drawImage(box,self.picture)
        p.end()

class Console(Q.QWidget):
    keys={Qt.Key_Up:'u',Qt.Key_Left:'l',Qt.Key_Down:'d',Qt.Key_Right:'r',
          Qt.Key_Return:'e',Qt.Key_Enter:'e',Qt.Key_M:'m',Qt.Key_Escape:'m',
          Qt.Key_Backspace:'m',Qt.Key_Delete:'x',Qt.Key_P:'p',Qt.Key_F:'f'}
    def __init__(self,profile='screen',*,slot=None):
        super().__init__()
        if slot is not None and profile not in RECALL:raise ValueError('memory needs the LIRO board')
        self.slot=slot
        self.remember=None
        self.slot_warning=''
        self.profile=profile
        self.dial_caps={}
        self.setWindowTitle('α7R V   ·   离线虚拟相机')
        self.setStyleSheet(STYLE)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(862,584)
        desktop=Q.QApplication.primaryScreen().availableGeometry()
        self.resize(min(desktop.width()-30,1054), min(desktop.height()-50,688))
        self.vm=None
        self.log_mode=None  # Enabled only by interactive launchers, never test harnesses.
        self.finished_log=None
        self.closing=False
        self.reboot=False
        self.guide=None
        self.keycaps={}
        self.guide_buttons={}
        self.message=''
        self.until=0.
        self.make_layout()
        self.timer=C.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(47)

    def make_layout(self):
        v=Q.QVBoxLayout(self)
        v.setContentsMargins(20,15,20,12)
        v.setSpacing(12)
        h=row(v,15)
        h.addWidget(label('α7R V','brand'))
        h.addWidget(label('ILCE-7RM5    /    4.00','mono'))
        if self.profile=='v5':h.addWidget(label('虚拟机   v0.5','sub'))
        elif self.profile in OS:h.addWidget(label('Linux    /    LIRO    /    PCIe','mono'))
        elif self.profile=='body':h.addWidget(label('LIRO    /    PCIe','mono'))
        elif self.profile in SYSTEMS:h.addWidget(label('PCIe    /    2 MHz','mono'))
        h.addStretch()
        if self.slot:
            self.remember=Q.QCheckBox('记住画幅')
            self.remember.setObjectName('memory')
            self.remember.setChecked(self.slot.value is not None)
            self.remember.setToolTip('勾选后只保留 APS-C S35 拍摄的开、自动或关。取消勾选后，下次启动使用原厂默认画幅。')
            self.remember.setFocusPolicy(Qt.NoFocus)
            self.remember.clicked.connect(self.store_crop)
            h.addWidget(self.remember)
        self.state=label('','state')
        h.addWidget(self.state)
        self.pause_button=button('暂停',self.pause,'secondary','空格键暂停或继续虚拟机')
        h.addWidget(self.pause_button)
        self.restart=button('重新开机',self.reset,'secondary','重置内存中的所有设置，重新启动原厂系统')
        h.addWidget(self.restart)
        mid=row(v,16)
        self.body_row=mid
        self.display=Display()
        mid.addWidget(self.display,1)
        ctrl=Q.QFrame()
        ctrl.setObjectName('controls')
        ctrl.setFixedWidth(258)
        mid.addWidget(ctrl)
        tool=Q.QVBoxLayout(ctrl)
        self.tools=tool
        self.compact=None
        tool.setContentsMargins(15,13,15,13)
        tool.setSpacing(8)
        title=row(tool)
        title.addWidget(label('虚拟按键','section'))
        title.addStretch()
        title.addWidget(label('方向键 · Enter','sub'))
        tool.addStretch(1)
        pad=Q.QGridLayout()
        self.pad=pad
        pad.setSpacing(5)
        for k,txt,i,j in [('u','▲',0,1),('l','◀',1,0),('e','确认',1,1),('r','▶',1,2),('d','▼',2,1)]:
            b=self.key_button(k,txt,'enter' if k=='e' else 'arrow')
            b.setFixedSize(61,45)
            pad.addWidget(b,i,j,Qt.AlignCenter)
        tool.addLayout(pad)
        tool.addStretch(1)
        grid=Q.QGridLayout()
        self.grid=grid
        grid.setSpacing(7)
        for i,(k,txt) in enumerate([('m','MENU    Esc'),('f','Fn    F'),('p','回放    P'),('x','帮助    Del')]):
            grid.addWidget(self.key_button(k,txt),i//2,i%2)
        tool.addLayout(grid)
        if self.profile!='screen':
            tool.addStretch(1)
            bar=row(tool)
            bar.addWidget(label('模式拨盘','section'))
            bar.addStretch()
            bar.addWidget(label('F1 – F3   ·   1 – 5','sub'))
            for options in ([('i','照片','F1'),('v','视频','F2'),('q','S&&Q','F3')],
                            [('1','AUTO','1'),('2','P','2'),('4','A','3'),('3','S','4'),('5','M','5')]):
                line=row(tool,4)
                for ch,title,shortcut in options:
                    b=button(title,lambda ch=ch:self.stroke(ch),'dial',title.replace('&&','&')+'　'+shortcut)
                    self.dial_caps[ch]=b
                    line.addWidget(b,2 if ch=='1' else 1)
        tool.addStretch(1)
        sep=Q.QFrame()
        sep.setObjectName('rule')
        sep.setFixedHeight(1)
        tool.addWidget(sep)
        self.guide_title=label('首次设置','section')
        tool.addWidget(self.guide_title)
        self.info=label('','sub',True)
        self.info.setMinimumHeight(54)
        tool.addWidget(self.info)
        guide=row(tool,5)
        for lang,txt in [('cn','简体中文'),('zh','繁體中文'),('en','English')]:
            b=button(txt,lambda mode=lang:self.navigate(mode),'go' if lang=='cn' else 'locale',
                     '按原厂提示完成本次设置并打开菜单')
            self.guide_buttons[lang]=b
            guide.addWidget(b)
        self.cancel_button=button('取消自动按键',self.cancel)
        tool.addWidget(self.cancel_button)
        self.cancel_button.hide()
        self.save_button=button('保存画面     F12',self.capture,'secondary','按原始分辨率保存完整 PNG 画面')
        tool.addWidget(self.save_button)
        foot=row(v)
        self.note=label('','sub')
        foot.addWidget(self.note,1)
        self.meta=label('','mono')
        foot.addWidget(self.meta)
        self.open_button=button('本次目录',self.open_folder,'secondary')
        self.storage=button('存储管理',self.manage_storage,'secondary')
        foot.addWidget(self.storage)
        self.storage.hide()
        foot.addWidget(self.open_button)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if not hasattr(self,'info'):return
        compact=event.size().height()<650 and self.profile!='screen'
        if compact==self.compact:return
        self.compact=compact
        v=8 if compact else 13
        self.tools.setContentsMargins(15,v,15,v)
        self.tools.setSpacing(4 if compact else 8)
        self.pad.setSpacing(3 if compact else 5)
        self.grid.setSpacing(4 if compact else 7)
        self.info.setMinimumHeight(46 if compact else 54)
        for k in 'ulerdmpfx':
            self.keycaps[k].setStyleSheet('min-height:27px' if compact else '')
        for b in [*self.guide_buttons.values(),self.cancel_button,self.save_button]:
            b.setStyleSheet('min-height:27px' if compact else '')

    def key_button(self,ch,caption,style=''):
        b=button(caption,lambda:self.stroke(ch),style,'删除 / 相机内指南' if ch=='x' else LABELS[ch])
        self.keycaps[ch]=b
        return b

    def launch(self,*,instance='main',factory=False):
        self.finish_log()
        self.display.put(b'')
        crop=self.slot.value if self.slot else None
        self.vm=Camera(RECALL[self.profile] if crop is not None else self.profile,crop=crop,instance=instance,
                       factory=factory,firmware=getattr(self,'firmware',None))
        if getattr(self,'wake_body',None):self.vm.wake_body=self.wake_body
        self.slot_warning=self.slot.error if self.slot else ''
        self.guide=None
        self.message=''
        self.until=0.
        try:
            self.vm.start()
        except (OSError,ValueError) as exc:
            self.vm.fault='启动失败，请检查 WSL 和实验文件'
            self.notify(str(exc),15)
        self.refresh()

    def store_crop(self):
        a=self.vm
        if not self.slot or not a or self.slot_warning:return
        enabled=self.remember.isChecked()
        if enabled and a.crop is None:return
        try:
            self.slot.store(a.crop if enabled else None)
        except (OSError,ValueError):
            self.slot_warning='画幅设置未能保存，请检查是否有其他窗口或文件变动'
            self.remember.setChecked(self.slot.value is not None)
            return
        self.notify('已记住本次画幅，下次启动生效' if enabled else '下次将使用默认画幅')

    def refresh_crop(self):
        a=self.vm
        if a.requested_crop is not None and a.armed and not a.recalled:
            self.slot_warning='未核实画幅恢复，已保留原存档'
        enabled=self.remember.isChecked()
        self.remember.setEnabled(bool(a.ready and a.crop is not None and not self.slot_warning))
        if enabled and a.crop is not None and a.ready and self.slot.value!=a.crop:
            self.store_crop()
        text='记住画幅'
        if self.slot.value is not None:text+=' · '+CROP_LABELS[self.slot.value]
        if self.remember.text()!=text:self.remember.setText(text)
        self.restart.setToolTip('重新启动，保留画幅，其他设置恢复默认' if self.slot.value is not None else
                                '重置内存中的所有设置，重新启动原厂系统')

    def notify(self,message,duration=3.):
        self.message=message
        self.until=time.monotonic()+duration

    def navigate(self,mode):
        if not self.vm or self.vm.stopping:return
        if self.vm.code not in ('',CLEAR,BOOT):return
        if self.vm.paused:self.vm.resume()
        self.guide=Guide(mode,complete=self.profile=='v5')
        self.notify('将用虚拟按键完成本次首次设置')

    def cancel(self):
        if self.guide:
            self.guide=None
            self.notify('已停止自动按键，可以手动操作')

    def stroke(self,ch,auto=False):
        if not self.vm:return
        if ch in ROTARY and (not self.vm.dial_ready or self.guide):return
        if not auto:self.cancel()
        try:
            if not self.vm.key(ch):
                if auto:self.cancel()
                self.notify('请等待当前操作完成',1.5)
                return
        except OSError as e:
            self.cancel()
            self.notify(str(e),6)
            return
        b=self.keycaps.get(ch)
        if b:
            b.setProperty('hit',True)
            b.style().unpolish(b)
            b.style().polish(b)
            def release():
                b.setProperty('hit',False)
                b.style().unpolish(b)
                b.style().polish(b)
            C.QTimer.singleShot(145,release)

    def pause(self):
        if self.vm and self.vm.ready:
            self.cancel()
            if self.vm.paused:self.vm.resume()
            else:self.vm.pause()

    def reset(self):
        if not self.vm or self.vm.running:
            if self.vm:
                self.reboot=True
                self.cancel()
                self.vm.stop()
            return
        self.launch()

    def open_folder(self):
        if self.vm and self.vm.folder.exists():os.startfile(str(self.vm.folder))

    def desktop_logs(self):
        self.log_mode=logs.mode()
        self.storage.show()

    def finish_log(self):
        a=self.vm
        if not self.log_mode or not a or a is self.finished_log or a.running:return
        self.finished_log=a
        try:logs.finish(a,self.log_mode)
        except (OSError,ValueError) as exc:self.notify('日志整理未完成 '+str(exc),8)

    def manage_storage(self):
        from storage_dialog import manage
        try:manage(self)
        except (OSError,ValueError) as exc:Q.QMessageBox.warning(self,'存储管理',str(exc))

    def capture(self):
        if not self.vm or not self.vm.ready:return
        try:
            if self.log_mode:
                path=self.vm.save(logs.SHOTS/self.vm.name)
                self.notify('已保存至独立截图目录，可从存储管理打开',6)
            else:
                path=self.vm.save()
                self.notify('已保存原始画面    captures / '+path.name,6)
        except (ValueError,OSError) as e:self.notify(str(e),6)

    def keyPressEvent(self,event):
        if event.isAutoRepeat():return
        k=event.key()
        if k==Qt.Key_F12 or event.matches(G.QKeySequence.Save):self.capture()
        elif event.modifiers()&(Qt.ControlModifier|Qt.AltModifier):return super().keyPressEvent(event)
        elif k==Qt.Key_Space:self.pause()
        elif k==Qt.Key_Escape and self.guide:self.cancel()
        elif k in self.keys:self.stroke(self.keys[k])
        elif self.profile!='screen' and Qt.Key_F1<=k<=Qt.Key_F3:self.stroke('ivq'[k-Qt.Key_F1])
        elif self.profile!='screen' and Qt.Key_1<=k<=Qt.Key_5:self.stroke('12435'[k-Qt.Key_1])
        else:return super().keyPressEvent(event)
        event.accept()

    def show_frame(self,raw):
        if raw is not None:self.display.put(raw)

    def refresh(self):
        a=self.vm
        if not a:return
        try:
            raw=a.poll()
            self.finish_log()
            self.show_frame(raw)
            if self.slot:self.refresh_crop()
            if not a.running and self.closing:
                self.close()
                return
            if not a.running and self.reboot:
                self.reboot=False
                self.launch()
                return
            if self.guide and a.ready and not a.paused:
                try:
                    k=self.guide.advance(a.code,time.monotonic())
                    if k:self.stroke(k,True)
                    if self.guide and self.guide.landed(a.code,time.monotonic()):
                        completion=getattr(self.guide,'completion','已进入原厂菜单，可用方向键浏览')
                        self.guide=None
                        self.notify(completion)
                except TimeoutError as e:
                    self.guide=None
                    self.notify(str(e),10)
        except (OSError,RuntimeError,ValueError) as e:
            a.fault='读取会话时出现问题'
            self.notify(str(e),4)
        self.update_tool()

    def update_tool(self):
        a=self.vm
        now=time.monotonic()
        pending=bool(self.guide)
        live=a.running and not a.stopping
        if a.fault:
            status='异常'
            note=a.fault
        elif a.stopping or not live:
            status=a.status
            note='内存中的设置将在关机后清除'
        elif a.shutting:
            status='相机已休眠'
            note='来宾系统已关闭显示，请重新开机'
        elif a.paused:
            status='已暂停'
            note='按空格继续，或直接按相机按键恢复'
        elif a.ready:
            status='运行中'
            note='仅使用虚拟设备    ·    设置保留至关机    ·    空闲 36 秒自动暂停'
            if self.vm.record_closed:
                note='虚拟 PCIe 读回已核对    ·    设置保留至关机    ·    空闲 36 秒自动暂停'
        else:
            status=a.status+'    '+str(int(now-a.started))+' s'
            note='已隔离网络与物理设备，正在等待原厂应用输出'
        self.state.setText('●  '+status)
        self.state.setStyleSheet('color:'+('#f39a71' if a.fault or a.shutting else '#9be4b9' if a.ready and not a.paused else '#c0cbd7'))
        self.pause_button.setEnabled(a.ready)
        self.pause_button.setText('继续' if a.paused else '暂停')
        self.restart.setEnabled(not (self.reboot or self.closing))
        self.open_button.setEnabled(a.folder.exists())
        for b in self.keycaps.values():b.setEnabled(a.ready)
        for code,b in self.dial_caps.items():
            active=code in a.detents
            if b.property('active')!=active:
                b.setProperty('active',active)
                b.style().unpolish(b)
                b.style().polish(b)
            b.setEnabled(a.ready and a.dial_ready and not pending)
        self.save_button.setEnabled(a.ready)
        if self.slot and self.slot.value is not None and not a.fault:
            if a.stopping:note='保留画幅，其他设置将在关机后清除'
            elif a.ready and not a.paused:
                note='已保存 APS-C S35 拍摄选项    ·    其他设置保留至关机'
        if self.slot_warning and not a.fault:note=self.slot_warning
        self.note.setText(self.message if now<self.until else note)
        self.meta.setText('640 × 480   ·   '+(a.screen or 'LCD') if a.code else 'QEMU  /  ARM64')
        can_navigate=live and not a.fault and not a.shutting and a.code in ('',CLEAR,BOOT)
        loading=None
        if not a.armed and not self.closing:
            loading=(a.progress,int(now-a.started) if a.started else 0,a.fault)
        if loading!=self.display.loading:
            self.display.loading=loading
            self.display.update()
        for b in self.guide_buttons.values():b.setVisible(can_navigate and not pending)
        self.cancel_button.setVisible(pending)
        if pending and self.guide.finished:
            title='正在打开菜单'
            detail='正在等待主菜单绘制完成。'
        elif pending:
            title='导航到菜单    %d / %d'%(self.guide.index,len(self.guide.steps))
            detail='正在核对相机画面并逐步按键。按 Esc 停止导航，随时可以手动操作。'
        elif can_navigate:
            title='首次设置'
            detail='点击下方语言将确认隐私提示，选择机身设置，跳过日期并打开菜单。也可手动操作。'
        elif a.fault:
            title='启动记录'
            detail='打开本次目录查看 launcher.log 和 guest.log。修复问题后可以重新开机。'
        elif a.shutting:
            title='原厂省电'
            detail='普通按键无法唤醒相机时，请重新开机。'
        elif a.code in ('f016230512caa1d8','2601b5527dcf8d3e','2db6a119a0c6c8c3'):
            title='在机身上设置'
            detail='按 Del 选择在相机上设置。虚拟机没有蓝牙射频或可配对的手机。'
        else:
            title='操作提示'
            detail='Esc 返回或打开菜单，F 打开 Fn。首次设置时可按 Del 选择机身设置。空格暂停或继续。'
        self.guide_title.setText(title)
        self.info.setText(detail)

    def closeEvent(self,event):
        if self.vm and self.vm.running:
            self.closing=True
            self.reboot=False
            self.guide=None
            self.vm.stop()
            event.ignore()
            return
        self.finish_log()
        self.timer.stop()
        event.accept()

def application():
    Q.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling,True)
    Q.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps,True)
    app=Q.QApplication([sys.argv[0]])
    if app.platformName()=='offscreen' and os.name=='nt':
        # The offscreen Qt platform has no system font database on Windows.
        fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
        for face in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','segoeuib.ttf','seguisym.ttf','consola.ttf'):
            G.QFontDatabase.addApplicationFont(str(fonts/face))
        app.setFont(G.QFont('Microsoft YaHei UI',10))
    app.setApplicationName('A7R V')
    app.setStyle('Fusion')
    return app

def main():
    app=application()
    profile='screen' if '--basic' in sys.argv else test_profile(sys.argv,'full')
    win=Console(profile,slot=CropSlot() if profile in RECALL else None)
    win.desktop_logs()
    win.show()
    win.launch()
    if '--menu-cn' in sys.argv:win.navigate('cn')
    return app.exec_()
if __name__=='__main__':sys.exit(main())
