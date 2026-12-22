"""Storage controls for the two interactive desktop launchers."""
import os
from PyQt5 import QtWidgets as Q
import session_store as store

def manage(win):
    box=Q.QDialog(win)
    box.setWindowTitle('存储管理')
    box.setMinimumWidth(470)
    ui=Q.QVBoxLayout(box)
    ui.setContentsMargins(22,20,22,20)
    ui.setSpacing(12)
    info=Q.QLabel()
    ui.addWidget(info)
    def refresh():
        actions,_=store.plan(True)
        reclaim=sum(row[3] for row in actions)
        total=store.size(store.ROOT)
        shots=store.size(store.SHOTS)
        info.setText(f'会话共 {total/1e6:.2f} MB　·　独立截图 {shots/1e6:.2f} MB\n'
                     f'可清理 {len(actions)} 个已结束会话，约 {reclaim/1e6:.2f} MB')
        clean.setEnabled(bool(actions))
    choices=Q.QButtonGroup(box)
    options={}
    for v,text in [('normal','普通　关机后清理缓存，仅留最近 5 次概要'),
                   ('debug','调试　保留完整日志，超过限额时清理旧记录'),
                   ('archive','验收　长期保留本次及后续会话，直至切换模式')]:
        btn=Q.QRadioButton(text)
        choices.addButton(btn)
        btn.setChecked(v==win.log_mode)
        options[v]=btn
        ui.addWidget(btn)
    note=Q.QLabel('保存模式后立即适用于当前运行和以后启动。普通与调试共用 500 MB。\n'
                  '旧版记录、验收、异常、运行中会话和截图受保护，不计入限额。')
    note.setWordWrap(True)
    ui.addWidget(note)
    line=Q.QHBoxLayout()
    ui.addLayout(line)
    def show_shots():
        try:
            store.SHOTS.mkdir(exist_ok=True)
            os.startfile(str(store.SHOTS))
        except OSError as e:Q.QMessageBox.warning(box,'截图目录',str(e))
    def clear():
        try:
            actions,_=store.plan(True)
            if not actions:return refresh()
            amount=sum(row[3] for row in actions)/1e6
            msg=f'将删除 {len(actions)} 个普通及调试会话的日志，共 {amount:.2f} MB。\n包含最近的普通记录及完整调试日志。此操作无法撤销。'
            if Q.QMessageBox.question(box,'清理日志',msg,Q.QMessageBox.Yes|Q.QMessageBox.No,Q.QMessageBox.No)!=Q.QMessageBox.Yes:return
            freed,skipped=store.apply(actions)
            refresh()
            Q.QMessageBox.information(box,'清理完成',f'释放 {freed/1e6:.2f} MB，跳过 {skipped} 个会话。')
        except (OSError,ValueError) as exc:Q.QMessageBox.warning(box,'清理失败',str(exc))
    def save():
        v=next(v for v,b in options.items() if b.isChecked())
        try:store.set_mode(v)
        except OSError as e:
            Q.QMessageBox.warning(box,'无法保存模式',str(e))
            return
        win.log_mode=v
        win.notify('日志模式已设为'+store.MODES[v],4)
        box.accept()
    for text,callback in [('打开截图',show_shots),('清理日志…',clear),('保存模式',save)]:
        b=Q.QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(callback)
        line.addWidget(b)
        if callback==clear:clean=b
    refresh()
    box.exec_()
    box.deleteLater()

