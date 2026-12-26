"""Windows front end for the A7R V RAM board with CP-produced LCD output."""
import argparse,datetime,sys,time,zlib
from pathlib import Path
from viewer import application,label,button,Q,C,G,Qt,logs
from viewer5 import BodyWindow
from v6.chooser import Chooser,Notice
from v6.firmware import choose
from v6.source import Source,KINDS
from v6.longview import LongView

class CameraWindow(BodyWindow):
    version='0.6'
    picker=Chooser
    app_only_label='仅看原厂图层'
    exposure_label='显示协处理器曝光数值'
    def keep_running(self,a,active):
        return active and a.power_save in (0,1,2,3)
    def __init__(self,firmware,*,body=None):
        self.firmware=firmware
        self.body_for=body or (lambda b:b.user)
        self.source=None
        self.shown=None
        self.mismatch=0.
        self.pending_boot=None
        self.restarting=False
        self.delivered=0
        self.native_crc=0
        self.number_layer=True
        super().__init__(self.body_for(firmware))
        self.timer.setInterval(22)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.setMinimumWidth(998)
        self.set_badge()
    def make_layout(self):
        super().make_layout()
        header=self.layout().itemAt(0).layout()
        header.setSpacing(10)
        header.itemAt(1).widget().setText('v'+self.version)
        header.itemAt(2).widget().hide()
        self.select_fw=button('',self.switch,'secondary')
        self.feed=button('取景源  ▼',self.feed_menu,'secondary')
        self.feed.setToolTip('选择提供给虚拟 CMOS 的输入，或检查原厂透明图层')
        header.insertWidget(3,self.select_fw)
        header.insertWidget(4,self.feed)
        self.meter=label('','mono')
        header.insertWidget(5,self.meter)
        self.meter.setMinimumWidth(74)
        self.continuous=button('长时取景',self.long_view,'secondary','通过原厂简体中文菜单将自动关机开始时间设为关')
        header.insertWidget(6,self.continuous)
        self.save_button.setToolTip('保存完整 LCD。选择原厂图层时保留透明通道。')
        self.note.setSizePolicy(Q.QSizePolicy.Ignored,Q.QSizePolicy.Preferred)
    def set_badge(self):
        b=self.firmware
        self.setWindowTitle('α7R V   /   '+b.title+'      虚拟相机 v'+self.version)
        desc=G.QFontMetrics(self.select_fw.font()).elidedText(b.title,Qt.ElideRight,160)
        self.select_fw.setText('固件   '+desc+'  ▼')
        self.select_fw.setToolTip(b.title+'\n4.00 内核    '+b.sha[:20]+'\n切换时先关机并保存当前机身。')
    def switch(self):
        if self.pending_boot or (self.vm and self.vm.off_at and self.vm.running):return
        dialog=self.picker(self,self.firmware.key)
        if self.vm and self.vm.running:
            dialog.go.setText('保存并切换')
            dialog.hint.setText('切换前将关闭当前相机并保存设置。各版本使用独立机身。')
        if dialog.exec_()==Q.QDialog.Accepted:self.use(dialog.boot)
    def use(self,boot):
        if self.vm and self.vm.running:
            if boot.sha==self.firmware.sha:return
            self.pending_boot=boot
            self.reset()
            if not (self.vm.stopping or self.vm.off_at):self.pending_boot=None
            return
        self.firmware=boot
        self.instance=self.body_for(boot)
        boot.check_body(self.instance)
        self.set_badge()
        self.launch()
    def next_body(self):
        self.restarting=False
        boot=self.pending_boot
        self.pending_boot=None
        if not boot or self.pending_close or self.vm.running:return
        if self.vm.armed and (not self.vm.committed or self.vm.save_error or self.vm.power_warning):
            self.notify('上次关机没有完整保存，请检查机身后再选择固件。',15)
            return
        self.use(boot)
    def finish_source(self):
        if self.source:
            self.source.close()
            self.source=None
        self.shown=None
    def launch(self,*,factory=False,retry=False):
        self.finish_source()
        self.delivered=self.native_crc=0
        self.mismatch=0.
        super().launch(factory=factory)
        self.vm.allow_adc_retry=not retry and not factory
        if self.vm.preview and self.vm.running:
            self.source=Source(self.vm.preview)
            self.vm.preview.configure(options=int(self.number_layer))
    def reset(self):
        super().reset()
        if self.vm.stopping or self.vm.off_at:self.finish_source()
    def confirm_factory(self):
        if self.vm.running:return
        if Notice(self,'恢复出厂环境','将单独保留当前版本的旧机身存档，再从首次设置启动。其他版本的机身保持不变。',
                  '重新设置').exec_()==Q.QDialog.Accepted:self.launch(factory=True)
    def closeEvent(self,e):
        self.pending_boot=None
        self.finish_source()
        super().closeEvent(e)
    def pause(self):
        if self.source and self.source.kind==3:
            self.source.select(0)
            self.notify('电脑摄像头已关闭，继续时使用标板。',5)
        super().pause()
    def cancel(self):
        if isinstance(self.guide,LongView):self.guide.cancel()
        super().cancel()
    def long_view(self):
        a=self.vm
        if not a or not a.ready or self.guide:return
        if Notice(self,'长时取景',
            '通过原厂简体中文菜单，把这台虚拟机身的“自动关机开始时间”设为“关”？\n'
            '预计需要 15 秒。完成后半按快门回到取景，关机时会保留此设置。可随时按 Esc 停止自动操作。',
            '关闭自动关机').exec_()==Q.QDialog.Accepted:
            if a.ready and not a.off_at:
                a.resume()
                self.guide=LongView(a)
                self.notify('正在核对原厂电源设置，按 Esc 可停止',4)
    def feed_menu(self):
        if not self.source:return
        menu=Q.QMenu(self)
        menu.setStyleSheet('QMenu {background:#1e232a; border:1px solid #444c56; padding:6px}'
            'QMenu::item {padding:8px 24px 8px 28px} QMenu::item:selected {background:#453024;color:#ffba85}'
            'QMenu::separator {height:1px;background:#414955;margin:6px 5px}')
        labels=['动态标板','打开本地图片…','循环播放本地视频…','启用电脑摄像头…',self.app_only_label]
        actions={}
        for n,title in enumerate(labels):
            if n==4:menu.addSeparator()
            action=menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(n==self.source.kind)
            actions[action]=n
        mp=menu.addAction(self.exposure_label)
        mp.setCheckable(True)
        mp.setChecked(self.number_layer)
        mp.setEnabled(self.source.kind!=4)
        selected=menu.exec_(self.feed.mapToGlobal(C.QPoint(0,self.feed.height()+3)))
        if not selected or not self.source:return
        if selected is mp:
            self.number_layer=mp.isChecked()
            self.vm.preview.configure(options=int(self.number_layer))
            return
        kind=actions[selected]
        path=None
        if kind in (1,2):
            formats='本地图片 (*.jpg *.jpeg *.png *.bmp *.webp)' if kind==1 else '本地视频 (*.mp4 *.mov *.m4v *.avi *.mkv *.webm)'
            path,_=Q.QFileDialog.getOpenFileName(self,labels[kind],'',formats)
            if not path:return
        if kind==3 and Notice(self,'电脑摄像头',
                '允许本次在取景页使用默认电脑摄像头吗？\n仅传送画面，不采集声音。按 F12 会保存当前画面。暂停、离开取景或关机时关闭摄像头。',
                '允许本次使用').exec_()!=Q.QDialog.Accepted:return
        if kind==3 and not self.vm.preview.flags[5]:
            self.notify('请先半按快门回到取景页，再启用摄像头。',5)
            return
        if self.source:
            try:self.source.select(kind,path,allow_camera=kind==3)
            except (ValueError,OSError) as exc:self.notify(str(exc),6)
    def capture(self):
        f=self.shown
        if not f:return super().capture()
        if not self.vm.ready:return
        try:
            from PIL import Image
            path=logs.SHOTS/self.vm.name if self.log_mode else self.vm.folder/'captures'
            path.mkdir(parents=True,exist_ok=True)
            file=path/(datetime.datetime.now().strftime('%H%M%S_%f')+'_lcd_'+str(f.n)+'.png')
            Image.frombytes('RGB',(640,480),f.rgb).save(file)
            self.notify('已保存取景画面    '+file.name,6)
        except (ValueError,OSError) as exc:self.notify(str(exc),5)
    def refresh(self):
        if self.vm:self.vm.guiding=bool(self.guide)
        super().refresh()
        a=self.vm
        if not a or not a.retry_adc or self.pending_boot or self.pending_close or self.closing:return
        if a.running:
            self.note.setText('按键采样未就绪，等待虚拟机退出后重试一次')
            return
        # An unarmed boot never accepted an input or requested a save.
        # Relaunch after the process (and the body lock) has fully exited.
        a.retry_adc=False
        if a.armed or a.off_at or a.fault or a.committed or (a.folder/'committed').exists():return
        mode=getattr(self.guide,'mode',None)
        self.launch(retry=True)
        if mode and not self.has_body:self.navigate(mode)
        self.notify('按键采样未就绪，正在重新开机（仅重试一次）',12)
    def show_frame(self,raw):
        a=self.vm
        if raw is not None:self.native_crc=zlib.crc32(raw)
        if not self.source or not a.ready or a.off_at:
            if not a.running or a.fault or a.shutting:self.finish_source()
            return super().show_frame(raw)
        s=self.source
        stream=a.preview
        gate=stream.flags[5]
        now=time.monotonic()
        s.paused=a.paused
        if stream.closed and not stream.error:stream.error='显示流已关闭，当前仅显示原厂图层'
        if s.error or (s.kind in (2,3) and gate and now-s.last>6 and not a.paused):
            self.notify((s.error or '输入超时')[:60]+'，已切回标板。',8)
            s.select(0)
        if s.kind==3 and (a.paused or not gate):
            s.select(0)
            self.notify('已关闭电脑摄像头。',4)
        active=bool(gate and s.kind!=4)
        ongoing=self.keep_running(a,active)
        if a.allow_pause==ongoing:a.guard(not ongoing)
        if a.paused and self.shown and self.shown.epoch==s.epoch:return
        f=stream.latest if active else None
        # A stopped virtual board no longer sends fresh frames. Its last
        # complete LCD is still valid for the same source, page and OSD.
        if f and (f.epoch!=s.epoch or f.kind!=s.kind or f.words[15]!=gate or
                  (now-f.at>.35 and not a.paused)):
            f=None
        if f and f.words[25]!=self.native_crc:
            if not self.mismatch:self.mismatch=now
            if now-self.mismatch>.16:f=None
        else:self.mismatch=0.
        # Keep the last complete panel while the native playback OSD and
        # photo DMA catch up. Never replace a photo with an empty UI layer.
        if (not f and gate==4 and self.shown and self.shown.words[15]==4
                and not stream.error and now-self.shown.at<.8):
            return
        if f is not None:
            if self.shown is not f:
                self.display.picture=G.QImage(f.rgb,640,480,1920,G.QImage.Format_RGB888).copy()
                self.display.update()
                self.shown=f
                self.delivered+=1
        else:
            if self.shown:raw=a.frame
            self.shown=None
            super().show_frame(raw)
    def update_tool(self):
        super().update_tool()
        a=self.vm
        s=self.source
        live=bool(s and a.ready and not a.off_at)
        self.feed.setEnabled(live and not a.paused)
        self.continuous.setVisible(bool(a.running and not a.off_at))
        self.continuous.setText('长时取景已开' if not a.power_save else '长时取景')
        self.continuous.setEnabled(bool(live and a.power_save and not self.guide and
              a.screen in ('scr0132_0001','scr7001_1002','scr7001_1003')))
        if isinstance(self.guide,LongView):
            self.guide_title.setText('正在设置长时取景')
            self.info.setText('正在通过原厂菜单查找电源选项。画面不匹配时会停止，按 Esc 可取消。')
        self.select_fw.setEnabled(not self.pending_boot and not (a.running and (a.stopping or a.off_at)))
        self.feed.setText((KINDS[s.kind] if s else '取景源')+'  ▼')
        f=self.shown
        fps=a.preview.fps if a.preview else 0.
        self.meter.setText('%.1f fps'%fps if f and not a.paused else 'PAUSE' if a.paused else '')
        if f:
            self.meter.setToolTip('640 × 480    LCD '+str(f.n)+'    OSD '+str(f.serial)+
                            '\nCP 回执 '+str(f.words[17])+'    应用读取 '+str(f.words[19]))
        else:self.meter.setToolTip('')
        if live and not a.paused and not self.guide and time.monotonic()>=self.until:
            if a.preview.error:self.note.setText(a.preview.error)
            elif f:
                av,tv,iso,_=f.exposure
                end='空闲 36 秒暂停' if a.allow_pause else '空格暂停'
                ratio=('3∶2','4∶3','16∶9','1∶1','1.618∶1','2.39∶1','5∶4','1.85∶1')[f.aspect]
                self.note.setText('虚拟 CMOS  %s%s   ·   1/%d   F%.1f   ISO %d   ·   %s'%(ratio,'   APS-C' if f.words[12] else '',tv,av/100,iso,end))
                self.guide_title.setText('实时取景')
                self.info.setText('按 → 调 ISO。M 档下前拨轮调光圈，左后拨轮调快门。F12 截取画面。')
            elif a.preview.flags[5] and s.kind!=4:self.note.setText('正在等待协处理器画面    ·    当前显示原厂图层')
            else:self.note.setText('原厂图层    ·    半按 H 回到取景    ·    空闲 36 秒后暂停')
        if not a.running and self.pending_boot and not self.restarting:
            self.restarting=True
            C.QTimer.singleShot(0,self.next_body)

def main(window_type=CameraWindow,chooser_type=Chooser,resolve=choose):
    parser=argparse.ArgumentParser()
    parser.add_argument('--profile',help='stock, ha483, ha483fix or local-<sha256>')
    parser.add_argument('--menu-cn',action='store_true')
    parser.add_argument('--list',action='store_true')
    args=parser.parse_args()
    if args.list:
        from v6.library import candidates
        for b in candidates():print(b.key,b.title,b.sha)
        return 0
    app=application()
    app.setQuitOnLastWindowClosed(False)
    if args.profile:boot=resolve(args.profile)
    else:
        picker=chooser_type()
        if picker.exec_()!=Q.QDialog.Accepted:return 0
        boot=picker.boot
    window=window_type(boot)
    app.setQuitOnLastWindowClosed(True)
    window.desktop_logs()
    window.show()
    window.launch()
    if args.menu_cn and not window.has_body:window.navigate('cn')
    return app.exec_()
if __name__=='__main__':sys.exit(main())

