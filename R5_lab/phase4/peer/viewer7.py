"""Native CP exposure and recoverable camera sleep. The LCD stays firmware-only."""
import hashlib, sys, time
from dataclasses import dataclass
from viewer6 import (CameraWindow as BaseWindow,Chooser as BaseChooser,main as run,
                     application,C,Q,Qt)
from body_store import directory,decode
from v7.firmware import Boot,choose,prior_body

class Chooser(BaseChooser):
    version='0.7'
    def bind(self,b):
        return Boot(**vars(b))
    def body_status(self,b):
        if prior_body(directory(b.user)/'body.bin'):
            return '首次开机会复制同一镜像的 v0.6 设置，旧存档保留。'
        return super().body_status(b)

@dataclass
class Resume:
    dial:tuple
    kind:int
    file:object
    parent:str

class CameraWindow(BaseWindow):
    version='0.7'
    picker=Chooser
    app_only_label='仅看主处理器图层（AP）'
    exposure_label='显示原厂曝光数字（CP）'
    def __init__(self,firmware,*,body=None):
        self.sleeping=False
        self.wake_pending=False
        self.wake_body=None
        self.resume_state=None
        self.sleep_error=''
        super().__init__(firmware,body=body)
        self.display.driver_stage='原厂驱动与 ARM 协处理器'
        self.feed.setToolTip('选择取景源，或单独查看主处理器图层。\n快门、光圈、ISO 由原厂协处理器绘制。')
        self.save_button.setToolTip('保存合成的 LCD 画面。仅看主处理器图层时保留透明通道。')
        self.note.setToolTip('下方是电脑端调试读数，不属于相机 LCD。\n自动 ISO 时会显示实际感光度，LCD 按原厂逻辑显示 AUTO 或数值。')
        self.display.installEventFilter(self)
        self.quick=Q.QCheckBox('快速待机')
        self.quick.setObjectName('memory')
        self.quick.setFocusPolicy(Qt.NoFocus)
        self.quick.clicked.connect(self.arm_quick)
        self.quick.setToolTip('取景空闲 36 秒时暂停当前虚拟机，可快速继续。\n不改机内设置。长时取景和短于 36 秒的自动关机优先。')
        self.layout().itemAt(self.layout().count()-1).layout().insertWidget(1,self.quick)
    def arm_quick(self,checked):
        if checked and self.vm and self.vm.ready and not self.vm.paused:
            self.vm.resume()
    def light_sleep(self):
        a=self.vm
        return a and a.ready and a.paused and not a.off_at and not (a.folder/'pause').exists()
    def saved_body(self,slot):
        return slot.is_file() or bool(prior_body(slot))
    def keep_running(self,a,active):
        # Let the real idle timer expire in the finder. Keep the 36 s QMP
        # safety pause in setup and menus. Never synthesize keepalive keys.
        if self.quick.isChecked() and a.power_save in (1,2,3,4):return False
        return active or a.screen in ('scr0132_0001','scr0135_0001')
    def launch(self,*,factory=False,retry=False):
        if not retry and not self.wake_body:self.resume_state=None
        self.sleeping=self.wake_pending=False
        self.sleep_error=''
        self.display.setCursor(Qt.ArrowCursor)
        super().launch(factory=factory,retry=retry)
    def show_frame(self,raw):
        a=self.vm
        if (a.shutting and a.armed and a.running and not (a.off_at or a.stopping or
                a.fault or self.pending_boot or self.pending_close or self.closing or self.sleep_error)
                and a.shutdown_from not in ('scr0203_0006','scr0203_0004')):
            # Automatic guest power-off has already happened. No second OFF,
            # no writes to the old input stream except BK4 sync.
            s=self.source
            old=s.kind if s and s.kind!=3 else 0
            state=Resume(tuple(a.detents),old,s.path if s and old in (1,2) else None,a.name)
            self.cancel()
            self.pressed.clear()
            self.last_depth=0
            self.touch.reset()
            try:
                a.power_off()
                self.sleeping=True
                self.resume_state=state
                self.display.setCursor(Qt.PointingHandCursor)
                self.display.put(b'')
            except OSError:
                self.sleep_error='未能同步休眠设置，请检查本次目录。'
        super().show_frame(None if self.sleeping else raw)
    def wake(self):
        if self.sleeping and not (self.pending_close or self.pending_boot or self.closing):
            self.wake_pending=True
    def reset(self):
        if self.sleeping and not self.pending_close:
            self.wake()
            return
        self.wake_body=None
        self.resume_state=None
        super().reset()
    def pause(self):
        if self.sleeping:return self.wake()
        super().pause()
    def keyPressEvent(self,e):
        if self.sleeping:
            if not e.isAutoRepeat() and not e.modifiers() and e.key() in (Qt.Key_H,Qt.Key_J,Qt.Key_Space):
                self.wake()
            e.accept()
            return
        super().keyPressEvent(e)
    def contact(self,level,down,source='mouse'):
        if self.sleeping:
            if down:self.wake()
            return
        if down and level in (1,2) and self.light_sleep():
            self.vm.resume()
            return
        super().contact(level,down,source)
    def eventFilter(self,obj,event):
        if obj is self.display and event.type() in (C.QEvent.TouchBegin,C.QEvent.MouseButtonPress):
            if self.sleeping or self.light_sleep():
                if event.type()==C.QEvent.TouchBegin or event.button()==Qt.LeftButton:
                    if self.sleeping:self.wake()
                    else:self.vm.resume()
                event.accept()
                return True
        return super().eventFilter(obj,event)
    def closeEvent(self,e):
        self.wake_pending=self.sleeping=False
        self.wake_body=self.resume_state=None
        super().closeEvent(e)
    def _wake(self,a):
        if a.running or not self.sleeping or self.pending_close or self.closing:return
        if (not a.committed or a.save_error or a.power_warning or a.fault or a.proc.returncode!=0):
            self.sleep_error=a.save_error or a.power_warning or a.fault or '休眠存档未确认，已停止自动唤醒。'
        elif self.wake_pending:
            try:
                data=decode((directory(a.instance)/'body.bin').read_bytes())
                digest=hashlib.sha256(data).hexdigest()
                if (digest!=a.commit_digest or self.instance!=a.instance
                        or self.firmware!=a.firmware):raise ValueError('sleep identity')
            except (OSError,ValueError):
                self.sleep_error='当前机身与休眠时不同，已停止自动唤醒。请检查存档后再点 ON。'
            else:
                self.wake_body=digest
                self.launch()
                return
        if self.sleep_error:
            self.sleeping=self.wake_pending=False
            self.resume_state=None
            self.display.setCursor(Qt.ArrowCursor)
    def _restore(self,a):
        state=self.resume_state
        if not (self.wake_body and state and a.ready and a.dial_ready and not a.off_at):return
        # Re-apply only physical selector positions. No key, shutter, touch,
        # or power events are replayed. A webcam always needs fresh consent.
        self.wake_body=None
        self.resume_state=None
        try:
            for old,new in zip(a.detents,state.dial):
                if new!=old and not a.key(new):raise ValueError('请手动复核模式拨盘')
            if self.source and state.kind:self.source.select(state.kind,state.file)
            self.notify('相机已唤醒，已载入休眠前的机身设置。',4)
        except (OSError,ValueError) as e:self.notify('相机已唤醒，请复核模式和取景源。'+str(e),9)
    def refresh(self):
        super().refresh()
        a=self.vm
        if not a:return
        if self.sleeping:self._wake(a)
        elif self.wake_body:
            if a.fault or a.off_at or not a.running:
                self.wake_body=self.resume_state=None
            else:self._restore(a)
    def update_tool(self):
        super().update_tool()
        a=self.vm
        self.quick.setEnabled(bool(a.ready and not a.off_at and not a.paused and a.power_save in (1,2,3,4)))
        if self.sleep_error:
            self.note.setText(self.sleep_error)
            return
        if self.sleeping and not self.pending_close:
            self.pause_button.setEnabled(False)
            self.select_fw.setEnabled(not a.running and not self.wake_pending)
            self.restore.hide()
            self.restart.setEnabled(not self.wake_pending)
            self.restart.setText('唤醒中…' if self.wake_pending else '唤醒')
            self.restart.setToolTip('从同一固件和已保存的机身重新启动')
            for b in self.depth_buttons:b.setEnabled(not self.wake_pending)
            self.state.setText('●  休眠')
            self.state.setStyleSheet('color:#bed0e5')
            self.guide_title.setText('已请求唤醒' if self.wake_pending else '相机休眠')
            self.info.setText('保存完成后将从当前机身冷启动。唤醒操作不会触发拍照。' if self.wake_pending else
                              '按 H、空格、快门或轻触屏幕唤醒。将重新启动原厂系统，保留已保存的设置。')
            self.note.setText(('正在保存休眠前设置' if a.running else '休眠设置已保存')+
                              ('    ·    即将重新启动' if self.wake_pending else '    ·    按 H 或轻触屏幕唤醒'))
        elif self.light_sleep():
            self.state.setText('●  待机')
            self.pause_button.setText('唤醒')
            self.guide_title.setText('已暂停当前虚拟机')
            self.info.setText('按 H、空格或轻触屏幕即可继续。')
            self.note.setText('快速待机    ·    轻触屏幕唤醒    ·    保留当前会话')
        elif self.wake_body and not a.ready and not a.fault:
            self.guide_title.setText('正在唤醒相机')
            self.info.setText('正在冷启动同一固件，并读取休眠前的设置。')
            self.note.setText('正在唤醒    ·    '+a.status)
        else:
            self.restart.setToolTip('保存相机设置，完成后可以重新开机')
            if a.ready and self.shown and not a.paused and time.monotonic()>=self.until:
                self.note.setText(self.note.text().replace('虚拟 CMOS','主机读数  ·  虚拟 CMOS'))
                self.meter.setToolTip('原厂 ARM 曝光任务\n'+self.meter.toolTip())
            if a.ready and not self.shown and not a.paused and not a.allow_pause and not self.guide and time.monotonic()>=self.until:
                self.note.setText('主处理器图层    ·    按 H 返回取景    ·    按空格暂停')
def main():
    return run(CameraWindow,Chooser,choose)
if __name__=='__main__':sys.exit(main())

