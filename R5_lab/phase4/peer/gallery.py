"""Self-contained local review gallery of verified PNGs. No virtual controls."""
from pathlib import Path
import base64,hashlib,json
from PIL import Image
from camera import rgba

D=Path(__file__).resolve().parent
OUT=D/'proof'
examples="""
启动|language|语言选择|首次绘制的原厂语言列表。
启动|standby|拍摄待机|黑色区域对应透明的取景背景。没有传感器画面和存储卡。
启动|home|繁中主菜单|首次设置后按下 MENU。
启动|home-en|英文主菜单|另一次冷启动选择了英文。
启动|version|机身 4.00|在设置的版本页读取。镜头信息为仿真值。
照片|ratio-32|3∶2 · 26M|进入长宽比选项前的初始画面。
照片|ratio-choice|选中 16∶9|移动选框后等待确认。
照片|ratio-169|16∶9 · 22M|按下确认，菜单中的像素数也发生变化。
照片|ratio-checked|重新进入长宽比|检查 16∶9 仍被选中。
照片|ratio-back|恢复 3∶2|完整显存与第一张 3∶2 画面逐字节一致。
照片|jpeg|JPEG 尺寸|部分选项在当前模式下不可选。
视频|video-60|60p|原始录制设置。此处只验证页面的显示和修改。
视频|video-120|120p|原厂菜单联动更新了记录码率。
视频|video-checked|重新进入帧率选项|检查 120p 仍为已选项。
视频|video-back|恢复 60p|完整显存与初始 60p 画面逐字节一致。
按键|fn|Fn 快捷菜单|在待机页面按 F。
按键|burst|连续拍摄 Hi+|在 Fn 中选择过片模式。
按键|burst-return|返回待机|检查状态栏的连拍选项。
按键|help|相机内指南|帮助键与机身删除键共用。
按键|no-card|无卡回放|在待机时按 P，原厂程序显示插槽 1 无卡提示。
自定义|my-menu|我的选单 · 57 页|按 MENU 进入收藏设置。
自定义|add|新增项目|原厂可收藏项目列表。这里的页码属于独立的选择页。
自定义|added|添加完成|将 S&Q 条目保存在本次开机的第一个收藏页中。
自定义|my-sq|我的选单 · 58 页|原厂应用动态新增了一页。
自定义|sq-60|S&Q · 2 倍慢动作|录制 60p，采样 120fps。
自定义|sq-30|S&Q · 4 倍慢动作|改为 30p，采样仍为 120fps。
自定义|sq-exit|退出到待机|本轮经过拍摄待机后再按 MENU。
自定义|sq-checked|重进 S&Q|重新打开后的显存与 30p 设置画面一致。
自定义|sq-back|恢复 60p|恢复 60p 后再次进入，与最初的 S&Q 画面一致。
自定义|my-menu-back|恢复 57 页|移除本次新增的收藏，原始菜单页和总页数都已恢复。
省电|sleep|默认 1 分钟|第 53 页的省电开始时间。
省电|sleep-off|本次开机关闭省电|在原厂菜单中选择关闭。
省电|sleep-checked|重进省电设置|等待超过一分钟，检查选项。桌面版默认还提供空闲自动暂停。
"""
def build(report):
    def image(label,record=None):
        path=OUT/(label+'.png')
        if record:
            raw=(D/record['source']).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=record['sha256']:raise ValueError(label+' pixels')
            with Image.open(path) as im:
                if im.size!=(640,480) or im.mode!='RGBA' or im.tobytes()!=rgba(raw):
                    raise ValueError(label+' encoded PNG')
        return 'data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode()
    pages=[]
    groups={'我的選單':'我的菜单','主':'主页','拍攝':'拍摄','曝光/顏色':'曝光/颜色','對焦':'对焦',
            '播放':'播放','網路':'网络','設定':'设置'}
    full=report.get('full',{})
    base='full-' if full else ''
    area='area/'
    current=None
    source='离线显存记录'
    for tag in ('bus','vol','os'):
        if not (OUT/(tag+'.json')).is_file():continue
        current=json.loads((OUT/(tag+'.json')).read_bytes())
        full=dict(cn=current['cn']['frames'],zh=current['zh']['frames'],
                  rotary=current['rotary'],area=current['area'])
        base=tag+'-'
        area=base+'area/'
        source={'bus':'v0.4 · 原厂 PCIe 驱动','vol':'原厂分区 · PCIe 显示','os':'原厂启动 · PCIe 显示'}[tag]
        break
    for p in full.get('zh',report['pages']):
        n=p['page']
        pages.append(dict(title=p['title'],group=groups[p['group']],terms=p['terms']+' '+p['group'],
                          note=f"{p['group']}　/　{p['title']}　·　第 {n} 页，画面来自同一次冷启动。",
                          origin=f"第 {p['keys']} 次按键后　·　显存帧 {p['scanout']}",
                          sha=p['sha256'],image=image(base+f'pages/{n:02}',p)))
    tests=[]
    for line in examples.strip().splitlines():
        group,tag,title,note=line.split('|')
        ref=report['captures'][tag]
        origin=ref['source'].split('/')
        tests.append(dict(title=title,group=group,note=note,terms=note,origin=origin[1]+' / '+origin[-1][:3],
                          sha=ref['sha256'],image=image(tag)))
    rotary=full.get('rotary',report['rotary'])
    def dial_row(tag,group,title,note):
        record=rotary['screens'][tag]
        return dict(title=title,group=group,note=note,terms=note,
                    origin=f"第 {record['keys']} 次操作后　·　显存帧 {record['scanout']}",
                    sha=record['sha256'],image=image((base+'dials/' if 'rotary' in full else 'dials/')+tag,record))
    tests.extend([
        dial_row('home-v','拨盘','视频 · 主菜单','从照片 M 切到视频 M，再按 MENU。原厂页面显示 60p、XAVC S HD 和 50M。'),
        dial_row('home-q','拨盘','S&Q · 主菜单','在 S&Q 自动模式按 MENU。记录帧率为 60p，采样为 120fps，慢动作倍率为 2 倍。'),
        dial_row('photo-menu','拨盘','切回照片 · 第 3 页','完成全部 15 种拨盘组合后，返回照片 AUTO，重新打开拍摄设置。')
    ])
    dials=[]
    for pair in rotary['positions']:
        group={'i':'照片','v':'视频','q':'S&Q'}[pair[0]]
        value,meaning={'1':('AUTO','自动'),'2':('P','程序自动'),'4':('A','光圈优先'),
                       '3':('S','快门优先'),'5':('M','手动曝光')}[pair[1]]
        key='ivq'.index(pair[0])+1
        num='12435'.index(pair[1])+1
        dials.append(dial_row(pair,group,group+' · '+value,
                     f"{meaning}。在虚拟机用 F{key} 和数字 {num} 选择。请看画面左上方的原厂模式图标，取景区域没有传感器信号。"))
    cn=[]
    for p in full.get('cn',report.get('cn_pages',[])):
        n=p['page']
        cn.append(dict(title=p['title'],group=p['group'],terms=p['terms']+' '+pages[n-1]['terms'],
                       note=f"{p['group']}　/　{p['title']}　·　第 {n} 页，来自简中模式的一次冷启动。",
                       origin=f"第 {p['keys']} 次按键后　·　显存帧 {p['scanout']}",
                       sha=p['sha256'],image=image(base+f'cn/{n:02}',p)))
        pages[n-1]['terms']+=' '+p['title']+' '+p['terms']
    for seq,title,note in [
        (5,'选择简体中文','在初始语言列表向下 5 次，简体中文出现在第六行。'),
        (12,'简中主菜单','跳过日期并确认触屏提示后按 MENU。'),
        (15,'影像质量 / 记录','照片 AUTO 的初始设置为 3∶2、26M。'),
        (22,'纵横比 · 1∶1','选择 1∶1 后，影像尺寸联动为 17M。'),
        (23,'待机 · 17M','退出到待机，顶部仍显示 17M。'),
        (25,'切换到视频 M','在待机界面切换下层和上层拨盘。'),
        (26,'切回照片 M','机身保留 M 挡，状态栏重新显示 17M。'),
        (28,'重进纵横比','经过视频模式和曝光挡的切换，1∶1 仍为当前设置。'),
        (30,'恢复 3∶2','恢复 26M。在 M 挡，长时曝光降噪由灰色变为可选。'),
        (32,'ISO AUTO','在照片 M 挡的拍摄待机画面按右键。'),
        (36,'ISO 100','向下 4 次，经 50、64、80 选到 ISO 100。'),
        (38,'M 挡读回 ISO 100','确认、退到待机，再按右键。'),
        (41,'P 挡读回 ISO 100','切换到 P 挡再打开 ISO，整个选择页与上次相同。'),
        (47,'恢复 ISO AUTO','确认恢复后重新打开，显存与初始 ISO AUTO 页面相同。'),
        (52,'回到拍摄菜单','两项设置都还原，再拨回照片 AUTO，整帧与初始简中拍摄菜单一致。')]:
        ref=report['practice']['frames']
        row=ref.get(seq) or ref[str(seq)]
        tests.append(dict(title=title,group='简中实测',note=note,terms=note,
                          origin=f"第 {seq} 次操作后　·　显存帧 {row['scanout']}",
                          sha=row['sha256'],image=image(f'practice/{seq:02}')))
    data=dict(cn=cn,pages=pages,tests=tests,dials=dials) if cn else dict(pages=pages,tests=tests,dials=dials)
    photos=[]
    if full:
        for k,title,note in [
            (12,'全画幅主菜单','以下 13 张来自一次全画幅配置的冷启动，记录同一次开机中的真实按键和原厂显示。'),
            (15,'照片 · 60M','进入拍摄设置。虚拟镜头覆盖全画幅，画幅模式为自动。'),
            (20,'APS-C S35 · 自动','向下五次，定位到画幅设置。'),
            (23,'打开裁切 · 26M','选择开，原厂程序收到裁切画幅反馈，上方影像尺寸变为 26M。'),
            (32,'当前 JPEG 尺寸','打开影像质量设置，尝试更改 JPEG 影像尺寸，60M 已变灰。'),
            (34,'原厂提示','移到 60M 并按确认，机身显示画幅限制。'),
            (37,'返回影像质量设置','关闭提示，退回拍摄菜单，26M 保持不变。'),
            (45,'关闭裁切 · 60M','回到 APS-C S35 拍摄并选择关，默认的全画幅尺寸恢复。'),
            (54,'再次查看尺寸','按刚才的路径打开 JPEG 尺寸，L 60M 已可选，圆点表示选中。'),
            (55,'确认 60M','关闭选择框后，JPEG 影像尺寸仍为 60M。'),
            (57,'待机 · J-FINE 60M','回到原厂待机。取景区没有传感器像素。'),
            (65,'恢复自动','将画幅设置从关改回自动，整帧与第 20 次操作后完全相同。'),
            (70,'恢复起始画面','返回第一行，整帧与第 15 次操作后的菜单完全相同。')]:
            frames=full['area']['frames']
            row=frames.get(k) or frames[str(k)]
            photos.append(dict(title=title,group='画幅联动',terms=note,note=note,
                               origin=f"Windows　·　第 {k} 次操作后　·　显存帧 {row['scanout']}",
                               sha=row['sha256'],image=image(area+f'{k:02}',row)))
    for session,seq,group,title,note in [
        ('resolution',20,'画幅对照','早期拨盘版 · 26M','原始拨盘配置没有传感器通知，APS-C S35 拍摄处于自动。'),
        ('resolution',23,'画幅对照','关闭 APS-C S35','只有设置值变化。没有画幅反馈的这次启动仍显示 26M。'),
        ('resolution',32,'画幅对照','60M 不可选','进入 JPEG 影像尺寸，选择为 M 26M。'),
        ('resolution',34,'画幅对照','原厂限制提示','尝试选择 60M，机身提示当前画幅受限。'),
        ('measure1',32,'画幅对照','画幅通知 1','单次上报裁切画幅后，整个页面与早期 26M 配置逐字节一致。'),
        ('measure1',34,'画幅对照','再次验证限制','按相同的按键，原厂应用显示同一条提示。'),
        ('measure0',32,'画幅对照','画幅通知 0 · 60M','同样的前 32 次按键，只有虚拟设备的画幅通知不同。60M 可用且已选中。'),
        ('measure0',33,'画幅对照','确认 L 60M','在原厂 JPEG 尺寸页面确认，返回上一级，仍显示 60M。'),
        ('measure0',35,'画幅对照','拍摄待机 · 60M','状态栏出现 J-FINE 60M。此测试使用固定全画幅反馈，未拍照。'),
        ('resolution',47,'照片尺寸','选择 15M','在原来的 26M 设置下，改选 S 15M。'),
        ('resolution',49,'照片尺寸','待机 · 15M','顶部状态栏联动为 J-FINE 15M。'),
        ('resolution',55,'照片尺寸','读回 15M','返回原厂菜单，15M 仍为选择项。'),
        ('resolution',60,'照片尺寸','恢复 26M','将 JPEG 影像尺寸改回 M。'),
        ('resolution',62,'8K 设置','文件格式列表','在拍摄菜单选择视频文件格式。以下画面只验证菜单和待机状态。'),
        ('resolution',66,'8K 设置','XAVC HS 8K','确认文件格式后，照片模式下的菜单也可看到选择结果。'),
        ('resolution',68,'8K 设置','视频待机 · 8K 24p','切换至视频 P 挡，顶栏显示 8K 和 24p。无卡，未进行录制。'),
        ('resolution',71,'8K 设置','24p · 200M','初始记录设置为 200M、4:2:0、10bit。'),
        ('resolution',73,'8K 设置','选择码率','查看 400M 和 200M 选项。'),
        ('resolution',75,'8K 设置','400M · 10bit','确认更高的码率，原厂页面立即更新。'),
        ('resolution',79,'8K 设置','读回 400M','返回后重新打开，仍显示 400M。'),
        ('resolution',84,'8K 设置','恢复 200M','整帧与最初的 24p 200M 画面完全一致。'),
        ('resolution',92,'8K 设置','恢复 HD 60p','更改格式，返回视频待机核对。'),
        ('resolution',105,'照片尺寸','回到原有设置','回到照片 AUTO，拍摄菜单与本次开机最初的第 3 页完全一致。')]:
        if 'imager' not in report:break
        refs=report['imager'][session]['frames']
        row=refs.get(seq) or refs[str(seq)]
        photos.append(dict(title=title,group=group,note=note,terms=note,
                           origin=f"{session}　·　第 {seq} 次操作后　·　显存帧 {row['scanout']}",
                           sha=row['sha256'],image=image(f'{session}/{seq:02}')))
    if current:
        labels=[
            ('首次开机 · 60M','默认使用自动画幅，虚拟镜头覆盖全画幅。'),
            ('记住 APS-C · 26M','在原厂菜单打开 APS-C S35 拍摄，勾选窗口上方的「记住画幅」。'),
            ('再次开机 · 26M','第二台独立来宾从本机偏好中恢复了开关。进入第 3 页就能看到 26M。'),
            ('取消记忆 · 26M','本次开机的裁切状态保留，关闭记忆只影响下次启动。'),
            ('第三次开机 · 60M','新来宾恢复自动画幅。画面与第一次开机逐字节一致。')]
        for i,((title,note),rec) in enumerate(zip(labels,current['memory'],strict=True),1):
            src='sessions/'+rec['session']+'/'+rec['stage']+'.raw'
            h=hashlib.sha256((D/src).read_bytes()).hexdigest()
            if h[:16]!=rec['frame']:raise ValueError(src)
            photos.append(dict(title=title,group='画幅记忆',terms=note,note=note,
                origin='冷启动 '+str((1,1,2,2,3)[i-1])+'　·　'+str(len(rec['keys']))+' 次按键',
                sha=h,image=image(base+'memory-'+rec['stage'],dict(source=src,sha256=h))))
    if photos:data['imager']=photos
    # This reference also contains earlier control experiments. Mark the
    # build next to the digest of each capture, even after filtering.
    if current and current.get('release')=='v0.4':
        for kind,rows in data.items():
            for row in rows:
                current_source=(kind in ('cn','pages','dials') or
                                (kind=='tests' and row['group']=='拨盘') or
                                (kind=='imager' and row['group'] in ('画幅联动','画幅记忆')))
                row['origin']=('v0.4' if current_source else '早期对照')+'　·　'+row['origin']
    content=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    template=(D/'catalog.html').read_text(encoding='utf8')
    html=template.replace('__R5_DATA__',content).replace('__R5_SOURCE__',source)
    (OUT/'index.html').write_text(html,encoding='utf8')
    print('Gallery',len(cn),'+',len(pages),'pages,',len(tests),'interactions,',len(dials),'dial positions,',len(photos),'optics and 8K')
if __name__=='__main__':build(json.loads((OUT/'checks.json').read_bytes()))
