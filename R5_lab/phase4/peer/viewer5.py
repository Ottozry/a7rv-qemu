"""Windows body controls, separate from the original v0.4 desktop."""
import sys,time
from viewer import Console, application, button, label, row, Q, C, Qt, BOOT, CLEAR
from touch_panel import bind_touch
from body_store import directory

class Wheel(Q.QFrame):
    def __init__(self,caption,pair,turn):
        super().__init__()
        self.turn=turn
        self.partial=0
        layout=Q.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(5)
        top=row(layout)
        top.addWidget(label(caption,'section'))
        top.addStretch()
        top.addWidget(label(' / '.join(pair),'mono'))
        line=row(layout,4)
        self.buttons=[]
        for name,step in [('−',-1),('+',1)]:
            b=button(name,lambda step=step:turn(step),'secondary',caption+'　按住连续拨动')
            b.setAutoRepeat(True)
            b.setAutoRepeatDelay(450)
            b.setAutoRepeatInterval(145)
            line.addWidget(b)
            self.buttons.append(b)
        self.setToolTip('将鼠标悬停在这里滚动，或使用 '+pair[0]+' / '+pair[1])
    def wheelEvent(self,e):
        if not self.isEnabled():return
        self.partial+=e.angleDelta().y()
        count=int(self.partial/120)
        self.partial-=count*120
        for _ in range(abs(count)):self.turn(1 if count>0 else -1)
        e.accept()

class BodyWindow(Console):
    pairs=('QW','AS','ZX','CV')
    def __init__(self,instance='main'):
        self.instance=instance
        self.pressed=set()
        self.last_depth=0
        self.pending_close=False
        self.powered_down=False
        super().__init__('v5')
        self.setWindowTitle('α7R V   /   4.00      虚拟相机 v0.5')
        desktop=Q.QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(988,602)
        self.resize(min(1210,desktop.width()-24),min(728,desktop.height()-45))
        self.touch=bind_touch(self.display,self.touch_event)
    def make_layout(self):
        super().make_layout()
        self.restart.setText('关机   OFF')
        self.restart.setToolTip('保存相机设置，完成后可以重新开机')
        self.restart.setMinimumWidth(105)
        self.restart.setObjectName('go')
        self.restore=button('恢复出厂环境',self.confirm_factory,'secondary','关机后可用。上次机身存档将单独保留。')
        self.layout().itemAt(0).layout().insertWidget(self.layout().itemAt(0).layout().count()-2,self.restore)
        self.restore.hide()
        panel=Q.QFrame()
        panel.setObjectName('controls')
        panel.setFixedWidth(166)
        self.body_row.insertWidget(0,panel)
        tool=Q.QVBoxLayout(panel)
        tool.setContentsMargins(14,14,14,14)
        tool.setSpacing(7)
        tool.addWidget(label('机身拨轮','section'))
        tool.addWidget(label('悬停滚动或按 − / +','sub'))
        self.wheels=[]
        for i,title in enumerate(('前拨轮','左后拨轮','右后拨轮','控制拨轮')):
            tool.addStretch()
            w=Wheel(title,self.pairs[i],lambda step,i=i:self.turn(i,step))
            self.wheels.append(w)
            tool.addWidget(w)
        tool.addStretch()
        rule=Q.QFrame()
        rule.setObjectName('rule')
        rule.setFixedHeight(1)
        tool.addWidget(rule)
        tool.addWidget(label('快门','section'))
        self.depth_buttons=[]
        for level,caption in enumerate(('半按    H','全按    J'),1):
            b=button(caption,lambda:None,'secondary','按住保持，松开释放')
            b.pressed.connect(lambda n=level:self.contact(n,True))
            b.released.connect(lambda n=level:self.contact(n,False))
            self.depth_buttons.append(b)
            tool.addWidget(b)
        tool.addWidget(label('按住 H 可同时拨轮','sub'))
    def launch(self,*,factory=False):
        self.pressed.clear()
        self.last_depth=0
        self.touch.reset()
        self.powered_down=False
        self.pending_close=False
        self.has_body=not factory and self.saved_body(directory(self.instance)/'body.bin')
        super().launch(instance=self.instance,factory=factory)
    def saved_body(self,slot):
        return slot.exists()
    def send(self,*cmd):
        a=self.vm
        if not a or not a.ready or a.off_at:return False
        self.cancel()
        try:return a.event(*cmd)
        except OSError as exc:
            self.notify(str(exc),6)
            return False
    def touch_event(self,phase,x,y):
        return self.send(3,phase,x,y)
    def turn(self,i,step):
        if self.send(1,i,step):
            self.notify(('前拨轮','左后拨轮','右后拨轮','控制拨轮')[i]+('   +1' if step>0 else '   −1'),.65)
    def contact(self,level,down,source='mouse'):
        token=(level,source)
        if down:self.pressed.add(token)
        else:self.pressed.discard(token)
        depth=max((l for l,_ in self.pressed),default=0)
        if depth!=self.last_depth and self.send(2,depth):
            self.last_depth=depth
            for i,b in enumerate(self.depth_buttons,1):
                b.setProperty('hit',depth>=i)
                b.style().unpolish(b)
                b.style().polish(b)
    def release_inputs(self):
        self.touch.cancel()
        self.pressed.clear()
        self.contact(0,False)
    def changeEvent(self,event):
        if event.type()==C.QEvent.ActivationChange and not self.isActiveWindow() and hasattr(self,'touch'):
            self.release_inputs()
        super().changeEvent(event)
    def keyPressEvent(self,e):
        if not self.vm or self.vm.off_at:return
        if not e.modifiers() and self.vm.ready:
            ch=chr(e.key()) if 65<=e.key()<=90 else ''
            if ch in ('H','J'):
                if not e.isAutoRepeat():self.contact(1 if ch=='H' else 2,True,'key')
                return
            for i,pair in enumerate(self.pairs):
                if ch and ch in pair:
                    self.turn(i,-1 if ch==pair[0] else 1)
                    return
        super().keyPressEvent(e)
    def keyReleaseEvent(self,e):
        if e.key() in (Qt.Key_H,Qt.Key_J):
            if not e.isAutoRepeat():self.contact(1 if e.key()==Qt.Key_H else 2,False,'key')
            return
        super().keyReleaseEvent(e)
    def pause(self):
        self.release_inputs()
        super().pause()
    def confirm_factory(self):
        if self.vm.running:return
        result=Q.QMessageBox.question(self,'恢复出厂环境','将保存上次机身存档并启动全新的首设环境。继续吗？',
                                      Q.QMessageBox.Yes|Q.QMessageBox.No,Q.QMessageBox.No)
        if result==Q.QMessageBox.Yes:self.launch(factory=True)
    def reset(self):
        if not self.vm.running:
            self.launch()
            return
        if self.vm.off_at:return
        self.cancel()
        self.release_inputs()
        try:
            self.vm.power_off()
        except OSError as exc:
            self.pending_close=False
            self.notify('关机请求未完成，请检查本次目录后重试。'+str(exc),12)
            return
        self.message=''
        self.until=0.
        self.update_tool()
    def closeEvent(self,e):
        if self.vm and self.vm.running:
            self.pending_close=True
            self.reset()
            e.ignore()
            return
        super().closeEvent(e)
    def update_tool(self):
        super().update_tool()
        a=self.vm
        off=not a.running
        saving=bool(a.off_at and a.running)
        enabled=a.ready and not saving
        for obj in [*self.wheels,*self.depth_buttons]:obj.setEnabled(enabled)
        self.restore.setVisible(off)
        self.restart.setEnabled(not saving and not (a.running and a.stopping))
        self.restart.setText('开机   ON' if off else '保存中…' if saving else '关机   OFF')
        if self.has_body and not a.armed and not a.fault:
            for b in self.guide_buttons.values():b.hide()
            self.guide_title.setText('机身已装入')
            self.info.setText('正在冷启动并读取上次保存的相机设置。')
        elif not self.guide and not off and not a.fault and a.code in ('',CLEAR,BOOT):
            self.info.setText('快捷首设会确认隐私提示，使用机身默认地区和日期、年-月-日格式。也可手动设置。')
        if enabled and not self.guide and a.code not in ('',CLEAR,BOOT,
                'f016230512caa1d8','2601b5527dcf8d3e','2db6a119a0c6c8c3'):
            self.guide_title.setText('屏幕操作')
            self.info.setText('在屏幕上点按或拖动。Esc 返回菜单，空格暂停。按住 H 再按 J 可从半按切到全按。')
        if enabled and not a.paused and time.monotonic()>=self.until:
            self.note.setText('关机或关闭窗口时保存设置    ·    空闲 36 秒自动暂停')
        if enabled and a.screen in ('scr0203_0006','scr0203_0004'):
            self.guide_title.setText('切换视频制式')
            self.info.setText('选中确定后按 Enter，等待约 30 秒，再点 OFF。保存完成后点 ON 复核制式。')
            if not a.paused:self.note.setText('建议先完成一次正常开关机。切换制式时可按 OFF 等待同步。')
        if saving or off or a.stopping:
            for obj in [self.pause_button,self.save_button,*self.keycaps.values(),*self.dial_caps.values()]:obj.setEnabled(False)
            for obj in self.guide_buttons.values():obj.hide()
            self.display.loading=None
            if off:
                if not self.powered_down:
                    self.powered_down=True
                    self.display.put(b'')
                    self.touch.reset()
                self.state.setText('●  已关机' if not a.fault else '●  已停止')
                self.note.setText(a.save_error or a.fault or a.power_warning or ('原厂设置已保存并校验' if a.committed else '未写入新设置'))
                self.guide_title.setText('机身已关闭')
                self.info.setText('点击 ON 从头启动。恢复出厂环境会另外保留上次存档。')
                if self.pending_close:
                    self.pending_close=False
                    warning=a.save_error or a.power_warning
                    if a.armed and not a.committed:
                        warning=warning or a.fault or '本次未确认保存，重新开机后请复核设置。'
                    if warning:Q.QMessageBox.warning(self,'关机提示',warning)
                    else:C.QTimer.singleShot(0,self.close)
            else:
                self.state.setText('正在关机')
                self.guide_title.setText('同步相机设置')
                self.info.setText('等待原厂系统写入设置并校验存档。')
                if a.wait_switch and not a.shutting:self.info.setText('等待视频制式转换完成，最多约一分钟。')
                self.note.setText('关机后可以重新开机，或恢复出厂环境。')

if __name__=='__main__':
    app=application()
    window=BodyWindow()
    window.desktop_logs()
    window.show()
    window.launch()
    if '--menu-cn' in sys.argv and not window.has_body:window.navigate('cn')
    sys.exit(app.exec_())
