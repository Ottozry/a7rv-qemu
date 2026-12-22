"""Check the self-contained evidence page in an invisible Windows web view."""
import os
os.environ['QTWEBENGINE_CHROMIUM_FLAGS']='--disable-gpu --disable-background-networking'
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView,QWebEnginePage,QWebEngineSettings
from PyQt5.QtWebEngineCore import QWebEngineUrlRequestInterceptor
from PyQt5.QtCore import QUrl,QTimer,Qt
from viewer import application
import sys
D=Path(__file__).resolve().parent
class LocalOnly(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self,info):
        if info.requestUrl().scheme()not in ('data','file','about'):info.block(True)

def run():
    app=application()
    screen=QWebEngineView()
    screen.setAttribute(Qt.WA_DontShowOnScreen,True)
    screen.resize(1260,850)
    blocker=LocalOnly()
    profile=screen.page().profile()
    profile.setUrlRequestInterceptor(blocker)
    screen.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls,False)
    screen.show()
    code=1
    def ready(ok):
        if not ok:
            print('page load failed')
            app.quit()
            return
        QTimer.singleShot(710,check)
    def check():
        screen.grab().save(str(D/'out/gallery-preview.png'))
        screen.page().runJavaScript("""
        (()=>{
        const img=el('photo');
        let readings=[available.length,selected+1,img.naturalWidth,img.naturalHeight];
        el('next').click();
        readings.push(selected+1);
        el('pages').click();readings.push(available.length,selected+1);
        el('cn').click();readings.push(available.length,selected+1);
        el('find').value='蓝牙';filter();readings.push(available.length,selected+1);
        el('tests').click();readings.push(available.length,selected+1);
        el('prev').click();readings.push(selected+1);
        el('dials').click();readings.push(available.length,selected+1);
        el('groups').value='S&Q';filter();readings.push(available.length,selected+1);
        el('find').value='光圈';filter();readings.push(available.length,selected+1);
        el('imager').click();readings.push(available.length,selected+1);
        el('groups').value='8K 设置';filter();readings.push(available.length,selected+1);
        el('groups').value='画幅记忆';filter();readings.push(available.length,selected+1);
        el('pages').click();readings.push(available.length,selected+1);
        readings.push(document.body.scrollWidth,window.innerWidth);
        return readings;
        })()
        """,result)
    def result(readings):
        print('Qt WebEngine',readings,flush=True)
        nonlocal code
        if readings and readings[:-2]==[57,3,640,480,4,57,4,57,4,1,39,51,1,51,15,1,5,11,1,13,41,1,9,27,5,37,57,3] and 0<readings[-2]<=readings[-1]:code=0
        app.quit()
    screen.loadFinished.connect(ready)
    screen.load(QUrl.fromLocalFile(str(D/'proof/index.html')))
    QTimer.singleShot(16000,app.quit)
    app.exec_()
    screen.close()
    return code
if __name__=='__main__':sys.exit(run())
