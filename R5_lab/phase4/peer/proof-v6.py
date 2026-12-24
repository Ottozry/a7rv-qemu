"""Publish only measured, passing v0.6 runs. No guest binaries or body files copied."""
from pathlib import Path
import hashlib,json,re,shutil,sys,statistics
from PIL import Image
from v6.firmware import BASE,choose
from stock import digest

out=BASE/'proof/v6'
read=lambda p:json.loads(p.read_bytes())
manifest=read(BASE/'v6/version.json')
for name in ('cp-observer.so','qemu-r5-v6'):
    assert digest(BASE/'out'/name)==manifest[name]
imports=read(out/'imports.json')
assert imports['partition_rebuilt']==choose('stock').sha and imports['stock_unchanged']
assert imports['same_template_reused'] and len(imports['rejections'])>=10
def trial(arg):
    assert re.fullmatch('[0-9a-f]{8}',arg)
    path=out/'trials'/arg
    data=read(path/'result.json')
    assert data['pass']
    for run in data['sessions']:
        base=BASE/'sessions'/run['id']
        record=read(base/'guest.json')
        fw=choose(run['fw'])
        assert record['v6']==dict(fw.record(),observer=manifest['cp-observer.so'],board=manifest['qemu-r5-v6'])
        assert record['exit_code']==0 and not record['panic'] and not record['observations']['exception']
        assert record['ramfs']==fw.sha and run['body']==(base/'committed').read_text()
        cp=run['cp']
        assert cp['sent']==cp['ap_read']==cp['ack']==sum(run['ap'].values())
        assert not any(cp[x] for x in ('fail','drops','warnings','pending')) and not run['bad']
        assert not run['link']['negative'] and not run['link']['stopped']
        assert run['mp']['packets']>0
        run['source_files']={name:digest(base/name) for name in
            ('firmware.json','guest.json','gpe.log','dial.log','power.tsv','preview.json')}
    return path,data,{i['title']:i for i in data['steps']}

main,m,s=trial(sys.argv[1])
opt,o,u=trial(sys.argv[2])
r=m['streams'][0]
assert r['seconds']>=90 and r['display_fps']>=15 and r['sleep']==r['crc_errors']==r['missing_samples']==0
assert r['max_gap']<.7 and r['distinct']>1000
assert m['video']['distinct']>12 and m['video']['sent']>40
assert m['mm']==['155f7e6cacbd8bb5','14e4898562e61ddc']
assert s['live']['words'][22]>>24==1 and s['half']['words'][22]>>24==0
assert all(s[x]['match'] for x in ('live','half','fixed','iris','shutter'))
assert s['fixed']['words'][6:9]==[400,125,100] and s['iris']['words'][6:9]==[560,125,100]
assert s['shutter']['words'][6:9]==s['reloaded']['words'][6:9]==[560,100,100]
assert s['reloaded']['sleep']==0 and s['alternate']['sleep']==4
a,b,c=m['sessions']
assert [v['fw'] for v in (a,b,c)]==['stock','ha483fix','stock']
assert a['instance']==c['instance']!=b['instance'] and a['sha']==c['sha']!=b['sha']
assert 'loaded '+a['body'] in (BASE/'sessions'/c['id']/'power.tsv').read_text()
assert 'loaded factory' in (BASE/'sessions'/b['id']/'power.tsv').read_text()
with Image.open(main/'shutter-raw.png') as off,Image.open(main/'reloaded-raw.png') as on:
    assert off.crop((300,440,405,477)).tobytes()==on.crop((300,440,405,477)).tobytes()
assert u['aps']['words'][12]==u['aps-loaded']['words'][12]==1
assert len(o['ae'])==2 and len(o['bounds'])==6
recovery=o.get('recovery',{})
if recovery:
    first=BASE/'sessions'/recovery['simulated_missing_adc']
    assert (first/'stop').is_file() and not (first/'committed').exists() and not (first/'displayed').exists()
    assert recovery['body_unchanged'] and recovery['recovered']==o['sessions'][1]['id']
    assert o['sessions'][0]['instance']==o['sessions'][1]['instance']
    assert 'loaded '+o['sessions'][0]['body'] in (first/'power.tsv').read_text()
    assert 'loaded '+o['sessions'][0]['body'] in (BASE/'sessions'/recovery['recovered']/'power.tsv').read_text()
rows=(main/'frames1.tsv').read_text().splitlines()[1:]
ticks=[float(x.split()[0]) for x in rows]
assert len(ticks)>1500 and ticks==sorted(ticks)
r['p95_ms']=round(1000*statistics.quantiles([y-x for x,y in zip(ticks,ticks[1:])],n=100)[94],1)
for path,names in ((main,'live-window home no-sleep live live-raw half fixed fixed-raw iris iris-raw shutter shutter-window iso-page fn menu back video sq still image movie osd compact-window alternate-window reloaded'),
                   (opt,'square four-three wide full aps aps-loaded ae-55 ae-176')):
    for name in names.split():
        file=path/(name+'.png')
        with Image.open(file) as im:
            if not name.endswith('window'):assert im.size==(640,480)
            im.verify()
        shutil.copyfile(file,out/file.name)
shutil.copyfile(main/'frames1.tsv',out/'frames.tsv')
shutil.copyfile(main/'live.webm',out/'live.webm')
items=['selector.png','live-window.png','live.webm','frames.tsv','imports.json','iris-raw.png','iris.png']
report=dict(release=manifest,tests={'main':sys.argv[1],'optics':sys.argv[2]},passed=True,
    targets=dict(seconds_min=90,display_fps_min=15,crc_errors=0,transport_failures=0,
                 switch=['stock','ha483fix','stock'],auto_recovery_limit=1),
    boundaries=['4.00 kernel only','functional CP model','no physical AF or card','webcam not exercised'],
    profiles=imports['images'],main=m,optics=o,sha256={k:digest(out/k) for k in items})
(out/'checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def render(name,before,after):
    return '<figure><a href="'+name+'.png"><img src="'+name+'.png" alt="'+before+'"></a><figcaption><b>'+before+'</b>'+after+'</figcaption></figure>'
def pair(names):return ''.join(render(*v) for v in names)
t=(BASE/'v6/report.html').read_text(encoding='utf8')
values=dict(fps=r['display_fps'],shown=f"{r['shown']:,}",seconds='%g'%r['seconds'],gap=round(r['max_gap']*1000),
    recovery=('另做了一次冷启动恢复测试。测试端故意忽略第二组按键采样的就绪信号，首屏没有向用户开放。程序停止该次启动，确认未提交新设置，自动重试一次后读取了相同的存档，恢复 APS-C。表格只计入完整开关机的会话。' if recovery else ''),
    p95=r['p95_ms'],sent=a['cp']['sent'],mp=f"{a['mp']['packets']:,}",unknown=f"{a['link']['unmodeled']:,}",
    before=m['exposure']['mean_before'],after=m['exposure']['mean_after'],n=m['video']['distinct'],
    photo=pair([('fixed','F4 · 1/125 · ISO 100','M.M. ±0.0'),('iris','F5.6 · 1/125 · ISO 100','M.M. −1.0')]),
    layers=pair([('iris-raw','原厂透明图层','M.M. 由应用绘制'),('iris','同一时刻的 LCD','虚拟成像和曝光数字已叠加')]),
    pages=pair([('iso-page','ISO 选择','原厂快捷设置'),('fn','Fn','背景取景继续'),('menu','MENU','停止输出传感器画面'),('back','半按回到拍摄','恢复曝光控件')]),
    area=pair([('full','3∶2','640 × 426'),('four-three','4∶3','568 × 426'),('wide','16∶9','640 × 360'),('square','1∶1','426 × 426')]),
    cropload=pair([('aps','打开 APS-C','应用显示 26M'),('aps-loaded','关机后冷启动','保留中心裁切')]),
    ae=''.join(render('ae-'+str(v['input']),'输入灰阶 '+str(v['input'])+' · 输出 '+str(v['mean']),
        'F%g · 1/%d · ISO %d'%(v['av']/100,v['tv'],v['iso'])) for v in o['ae']),
    swap=pair([('selector','启动固件选择','各镜像独立保存'),('alternate-window','社区应用','Hearts-Ace 4.83 画幅修正版')]),
    reboot=pair([('shutter','原厂关机前','1/100 · F5.6 · ISO 100'),('reloaded','切回原厂，重新选 M','1/100 · F5.6 · ISO 100')]),
    sessions=''.join('<tr><td>'+title+'</td><td>'+v['id']+'</td><td>'+str(v['cp']['sent'])+'</td><td>'+
              str(v['cp']['ack'])+'</td><td>'+str(v['cp']['ap_read'])+'</td></tr>' for v,title in
              zip(m['sessions']+o['sessions'],['原厂首设','社区构建','切回原厂','取景画幅','画幅冷启动'])))
for key,v in values.items():t=t.replace('@@'+key+'@@',str(v))
assert '@@' not in t
for link in re.findall(r'(?:src|href)="([^"]+)"',t):
    if link.startswith('#'):continue
    assert (out/link).is_file(),link
(out/'index.html').write_text(t,encoding='utf8')
print('PASS',r,len(rows),[i['cp']['sent'] for i in m['sessions']+o['sessions']])

