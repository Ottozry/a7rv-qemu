"""Check the local evidence viewer in an off-the-record, offscreen Qt view."""
import os,sys,json,time
from pathlib import Path
os.environ['PATH']=sys.prefix+';'+str(Path(sys.prefix)/'Library/bin')+';'+os.environ['PATH']
os.environ['QT_QPA_PLATFORM']='windows'
os.environ['QTWEBENGINE_CHROMIUM_FLAGS']='--disable-gpu'
from PyQt5.QtCore import Qt,QUrl
from PyQt5.QtWidgets import QApplication
from PyQt5.QtWebEngineWidgets import QWebEngineView,QWebEnginePage,QWebEngineProfile,QWebEngineSettings
from PyQt5.QtTest import QTest

here=Path(__file__).resolve().parent/'proof/v7'
app=QApplication([])
v=QWebEngineView()
v.setAttribute(Qt.WA_DontShowOnScreen,True)
profile=QWebEngineProfile(app)
page=QWebEnginePage(profile,v)
v.setPage(page)
v.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls,False)
v.resize(1360,860)
v.show()
status=[]
v.loadFinished.connect(status.append)
v.load(QUrl.fromLocalFile(str(here/'index.html')))

def wait(f,tm=10):
    end=time.monotonic()+tm
    while time.monotonic()<end:
        QTest.qWait(40)
        if f():return
    raise TimeoutError()
def js(s):
    result=[]
    v.page().runJavaScript(s,result.append)
    wait(lambda:result)
    return result[0]
def grab(name):
    QTest.qWait(430)
    if '--capture' in sys.argv:
        path=here/'layout'
        path.mkdir(exist_ok=True)
        assert v.grab().save(str(path/(name+'.png')))
try:
    wait(lambda:status)
    assert status[0]
    print('engine',profile.httpUserAgent())
    for w,h in ((1360,860),(998,620),(760,1024),(390,845),(320,740)):
        v.resize(w,h)
        QTest.qWait(230)
        dims=js('[document.documentElement.clientWidth,document.documentElement.scrollWidth,document.images.length,Array.from(document.images).filter(x=>!x.naturalWidth).length]')
        print(w,dims)
        assert dims[0]==dims[1] and dims[2]>=9 and dims[3]==0,dims
        if w in (1360,390):grab(str(w))
    v.resize(1360,860)
    QTest.qWait(200)
    for selector,target in [('data-picture','actual'),('data-step','upper'),('data-power','sleep')]:
        for i in range(3 if target!='sleep' else 4):
            code=f"""(()=>{{const b=document.querySelectorAll('[{selector}]')[{i}]; b.click()
            const el=document.getElementById('{target}')
            return [el.getAttribute('src'), b.getAttribute('{selector}'), b.getAttribute('aria-pressed')]}})()"""
            src,key,active=js(code)
            assert active=='true' and src==key+('.png' if selector=='data-step' else ''),(src,key,active)
            wait(lambda:js('Array.from(document.images).every(x=>x.complete && x.naturalWidth>0)'))
    js("document.querySelector('[data-step=iris]').click();document.getElementById('exposure').scrollIntoView()")
    grab('meter')
    js("document.querySelectorAll('details').forEach(x=>x.open=true);document.getElementById('power').scrollIntoView()")
    grab('wake')
    assert js('document.documentElement.scrollWidth<=document.documentElement.clientWidth')
    js("let v=document.querySelector('video'); v.load()")
    wait(lambda:js("document.querySelector('video').readyState>0 || document.querySelector('video').error!==null"))
    status=js("let player=document.querySelector('video'); [player.videoWidth,player.videoHeight,player.duration]")
    assert status==[640,480,7],status
    print('PASS 5 widths, 10 controls, all images, WebM',status)
finally:
    v.close()
    v.deleteLater()
    QTest.qWait(150)
