"""Windows v0.8. All controls around the LCD are host controls."""
import sys,time,json,zlib
from viewer import Q,C,Qt,button,application
from viewer7 import CameraWindow as BaseWindow,run
from v6.chooser import Chooser as BaseChooser,Notice
from v8.firmware import Boot,choose,prior_body
from v8.photos import Photos
from v8.browser import Browser
from body_store import directory

class Chooser(BaseChooser):
    version='0.8'
    def bind(self,b):
        return Boot(**vars(b))
    def body_status(self,b):
        slot=directory(b.user)/'body.bin'
        old=prior_body(slot)
        first=super().body_status(b)
        if old:first='首次启动将复制同一固件的 v0.'+old.parent.name[1]+' 设置，保留旧存档。'
        return first+(' 卡 1 已保存。' if slot.with_name('slot1.r5sd').is_file() else ' 将使用新卡。')

DENIED={1:'存储卡未就绪',2:'上一张照片仍在写入',3:'请先释放快门，再重新按下',
        4:'原厂系统当前禁止拍摄',5:'未识别该固件的静态影像参数'}
REASONS={'unsupported HEIF or recording combination':'请选择 JPEG、RAW 或 RAW＋JPEG',
    'ARW needs a still scene':'拍摄 ARW 需要选择标板或本地图片',
    'camera is not in still mode':'请返回静态照片取景页',
    'original input no longer matches the preview':'原图还未载入，请等待取景画面稳定'}

def report(shot,status,base):
    if status or not base:
        error=shot.get('error','')
        msg='存储卡空间不足' if status==12 else REASONS.get(error,error or f'存储错误 {status}')
        return '未确认写入    ·    '+msg
    fmt=shot['model']['format']
    label={0:'ARW',1:'ARW + JPEG',3:'JPEG'}[fmt]
    size=' × '.join(str(shot[k]) for k in ('width','height'))
    if fmt in (0,1):
        label+='    ·    未压缩 14 位'
        if fmt==1 and list(shot['scene']['arw_size'])!=[shot['width'],shot['height']]:
            size='JPEG '+size
    if shot['scene'].get('upsampled'):size+='    ·    原图已放大'
    if shot.get('initial_quality',0)>shot.get('quality',0):size+='    ·    已调整压缩率'
    return f'已写卡    {base}    ·    {label}    ·    {size}'

class CameraWindow(BaseWindow):
    version='0.8'
    picker=Chooser
    def __init__(self,firmware,*,body=None):
        super().__init__(firmware,body=body)
        self.card=button('存储卡 1',self.browse,'secondary','查看已写入的照片，导出 JPEG 和 ARW 原文件')
        self.layout().itemAt(self.layout().count()-1).layout().insertWidget(2,self.card)
        self.save_button.setText('截取屏幕    F12')
        self.save_button.setToolTip('保存 LCD 调试截图。拍照请在取景时按 J。')
        self.depth_buttons[1].setToolTip('取景时拍一张。存储格式与 JPEG 尺寸由机内菜单控制。\n本版 ARW 统一使用 14 位未压缩格式。')
        self.feed.setToolTip('标板或本地图片可全尺寸拍摄。视频与摄像头仅拍取景分辨率 JPEG。')

    def saved_body(self,slot):
        return slot.is_file() or bool(prior_body(slot))

    def launch(self,*,factory=False,retry=False):
        self.writing=0
        self.acked=0
        self.shots={}
        self.bases={}
        self.receipts={}
        self.last_card=''
        self.storage_checked=0.
        super().launch(factory=factory,retry=retry)

    @property
    def card_file(self):
        return directory(self.instance)/'slot1.r5sd'

    def browse(self):
        self.release_inputs()
        path=self.card_file
        if not path.is_file():
            Notice(self,'存储卡 1','当前没有已保存的照片。请在取景时按 J 拍照，等待写入完成。').exec_()
            return
        try:
            reader=Browser(self,Photos(path))
            reader.exec_()
            reader.deleteLater()
        except (OSError,ValueError,zlib.error) as err:
            Notice(self,'无法读取存储卡','本次未改动卡文件。请检查空间、存档和读取权限。\n'+str(err)[:120]).exec_()

    def events(self,name):
        for line in self.vm.read_lines(name+'.jsonl'):
            try:
                obj=json.loads(line)
                if isinstance(obj,dict):yield obj
            except ValueError:pass

    def read_card(self):
        # The host never triggers still capture. Wait for the guest to
        # complete Fsys, media indexing, snapshot verification and ACK.
        for evt in self.events('shutter'):
            if 'blocked' in evt:
                self.notify(DENIED.get(evt['blocked'],'暂时无法拍摄'),3)
            elif 'seq' in evt and evt['seq']>self.acked:
                self.writing=evt['seq']
        # Storage, capture and card are independent append-only streams.
        # A successful receipt requires both records for the same shutter.
        for ack in self.events('storage'):
            if ack['seq']>self.acked:
                self.receipts[ack['seq']]=ack['status']
        for shot in self.events('capture'):
            if shot['seq']>self.acked:self.shots[shot['seq']]=shot
        for item in self.events('card'):
            if item.get('reason')==2 and item['seq']>self.acked:
                self.bases[item['seq']]=item['verified'].split('/')[-1]
        for seq in sorted(self.receipts):
            status=self.receipts[seq]
            if not status and (seq not in self.shots or seq not in self.bases):break
            del self.receipts[seq]
            self.acked=seq
            if self.writing<=seq:self.writing=0
            self.last_card=report(self.shots.pop(seq,{}),status,self.bases.pop(seq,''))
            self.notify(self.last_card,8 if status else 5)

    def update_tool(self):
        super().update_tool()
        a=self.vm
        if not a:return
        now=time.monotonic()
        if a.running and now>=self.storage_checked:
            self.read_card()
            self.storage_checked=now+.15
        self.card.setEnabled(not (self.pending_boot or self.pending_close or (a.running and a.off_at)))
        self.card.setText('写入中…' if self.writing and a.running else '存储卡 1')
        self.card.setToolTip(self.last_card+'\n查看上次写入完成的文件，导出 JPEG 和 ARW 原件。')
        if a.fault or a.save_error or self.sleeping or self.wake_body or self.sleep_error:return
        if a.drain_sd and a.running:
            self.guide_title.setText('正在保存照片')
            self.info.setText('等待最后一次拍摄和存储卡同步完成，随后自动关机。')
            self.note.setText('正在同步存储卡 1，请保留当前窗口。')
        elif not a.running and a.committed and not a.power_warning:
            self.note.setText('机身设置与存储卡 1 已同步    ·    关机后仍可导出原文件')
        elif a.ready and not a.off_at and not a.paused and not self.guide:
            if a.screen in ('scr7102_0001','scr7102_0002','scr7102_0003'):
                self.guide_title.setText('原厂回放')
                self.info.setText('按 ← → 翻页，按 ↑ 切换显示。按 P 返回取景。')
                if now>=self.until:self.note.setText('原厂回放    ·    右下角「存储卡 1」可导出照片')
            elif a.screen=='scr0132_0001' and self.shown:
                self.guide_title.setText('照片拍摄')
                self.info.setText('H 半按，J 拍照，P 回放。JPEG 尺寸在机内设置。ARW 统一为 14 位未压缩。')
            if self.writing:self.note.setText('正在写入存储卡 1    ·    请等待完成后再拍下一张')
            elif now<self.until:self.note.setText(self.message)

def main():
    return run(CameraWindow,Chooser,choose)

if __name__=='__main__':sys.exit(main())
