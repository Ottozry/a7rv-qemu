"""Separate archive, read-only loop, pivot_root and process evidence."""
import re
from pathlib import Path
from stock import HERE,FW,check,digest
from verify import lines,read
from .audit import BOARDS,EXPECTED
from peer_profiles import FIRMWARE,FSTAB,RUNTIME,RECALL,ENDPOINT,STOCK_BUS,DIRECT_LINK

def inputs(name,v,previous):
    data=HERE/'build'/(name+'.cpio')
    meta=read(data.with_suffix('.json'))
    board=digest(HERE/'out/qemu-r5-link') if name in ENDPOINT else previous['desktop']
    check(v['desktop']==board and v['programs']==previous['programs'] and
          v['kernel']==previous['kernel'] and v['av_camera']==previous['av_camera'] and
          v['base'] in ('os400','osmemory') and meta['base_archive']==previous['ramfs'],name+' system')
    if name in FIRMWARE+RUNTIME+STOCK_BUS:
        check((name in RECALL.values())==(v['base']=='osmemory'),name+' settings')
    for tag,rows in v['scripts'].items():
        for key,value in rows.items():
            check(value==digest(FW/'fs/nflasha7'/key),tag+' '+key)
    load_order=[f.replace('/simulation/','/nmnt/')for f in previous['load_order']]
    order=['insmod_drv1','fstab','fstab.ext','insmod_drv2','setup_console']
    check(set(order)==BOARDS,'bind set')
    if name in FSTAB:order=[order[0],*order[3:]]
    entry=lines(data.with_suffix('.init'))
    adapter={n:lines(data.with_suffix('.board')/n) for n in order}
    first=adapter['insmod_drv1']
    second=adapter['insmod_drv2']
    check('/nmnt/attach' in entry and 'exec /bin/busybox chroot . /sbin/init' in entry and
          '. /nmnt/first/insmod_drv1' in first and '. /nmnt/sony/insmod_drv2' in second and
          'Backup_load=1 Backup_save=0' in second and '/nmnt/hal-stock --init --lazy' in second,
          name+' board')
    check(all('/usr/bin/bootin.elf' not in s and '/usr/bin/im.elf' not in s and
          '/sbin/pivot_root' not in s and '/sbin/init2' not in s
          for s in [entry,*adapter.values()]),name+' delegated startup')
    check('for n in '+' '.join(order[1:])+'; do' in first and
          '/nmnt/board/insmod_drv1 /stage/sbin/initrc/insmod_drv1' in entry and
          '/nmnt/board/$n /rootfs/sbin/initrc/$n' in first,name+' mounts')
    dev=v['devices']
    for fn in ['attach','volume','hal-stock','hci-check','bus','lens','power']:
        if name in DIRECT_LINK and fn=='bus':
            check('nmnt/bus' not in dev and '/nmnt/bus ' not in second,name+' remove MPR helper')
            continue
        origin='power-memory' if (fn=='power' and v['base']=='osmemory') else fn
        if name in FSTAB and fn=='attach':origin='attach-scratch'
        if name in ENDPOINT and fn in ('power','bus','lens'):
            origin=fn+'-link'+('-memory' if fn=='power' and v['base']=='osmemory' else '')
        check(dev['nmnt/'+fn]==digest(HERE/'out/mounts'/origin),name+' '+origin)
    if name in ENDPOINT:
        load_order=[f if f!='/nmnt/sony_virtual_cp_transport.ko' else '/usr/kmod/pcie-if.ko' for f in load_order]
        stock=[k for k in previous['stock_module_requests'] if k not in
               previous['absent_from_firmware']+previous['unattached_media']]
        check(load_order==stock and not any(k.endswith('.ko') for k in dev) and
              'sony_virtual_cp_transport' not in second and 'load_module "$@"\nfor pin' in second and
              '/usr/kmod/pcie-if.ko)' in second and 'r5_cp_counts' not in second,name+' original transport')
    else:
        check(dev['nmnt/sony_virtual_cp_transport.ko']==digest(HERE/'out/body.ko'),name+' transport')
    scripts=['sbin/init2','sbin/init','sbin/initrc/setup_rootfs','sbin/initrc/setup_nflash']
    root=FW/'fs/nflasha7'
    for f,match in zip(scripts,['/usr/bin/bootin.elf &','setup_rootfs','/sbin/pivot_root .','rename_nflasha']):
        check(match in lines(root/f),name+' original '+f)
    return dict(**v,bindings=order,stock_boot=v['scripts']['root'],load_order=load_order,
          stock_module_requests=previous['stock_module_requests'],
          absent_from_firmware=previous['absent_from_firmware'],
          unattached_media=previous['unattached_media'],principal_loader='sbin/init2')

def launch(n,j,t,v,req_index):
    check(j['build']['devices']==v['devices'] and j['build']['image_sources']==v['image_sources'],n+' volumes')
    check('R5_IMAGE_ERROR' not in t and 'R5_ANCHOR other' not in t and 'pivot_root:' not in t,n+' pivot errors')
    attached=re.findall(r'R5_IMAGE_MOUNT file=/images/(\w+) loop=/dev/loop(\d+) target=(\S+) bytes=(\d+) ro=1',t)
    expect=[('boot','1','initrd'),('root','2','/dev/pnflasha7'),('apps','3','/dev/pnflasha15'),
            ('sys','4','/dev/pnflasha3'),('cp','5','/dev/pnflasha8')]
    check(attached==[(*x,str(v['image_sources'][x[0]]['size']))for x in expect],n+' loop identity')
    req_index(t,['R5_MEDIA_ATTACH','R5_IMAGE_MOUNT file=/images/cp',' /stage ext2 ro,',
              ' /stage/sbin/initrc/insmod_drv1 rootfs ','R5_STOCK_INIT pid=1','R5_PID1 pid=1 name=init',
              'R5_FACTORY_ROOT',' /rootfs ext2 ro,','R5_BEFORE_PIVOT','R5_PID2 pid=',
              ' / ext2 ro,','R5_IN_MEMORY_VOLUMES','R5_PIVOT_OK','R5_IMAGE_CHAIN'],n+' PID 1')
    mounts=t.split('R5_PID2 pid=',1)[1].split('R5_IN_MEMORY_VOLUMES',1)[0]
    final={}
    for target,fs in [('/','ext2'),('/usr','ext2'),('/cp','vfat'),('/system','vfat')]:
        m=re.search(r'^(\S+) '+target+' '+fs+r' (ro,\S+) 0 0$',mounts,re.M)
        check(m,n+' system mount '+target)
        final[target]=dict(device=m[1],fs=fs,flags=m[2])
    for label in v['bindings'][1:]:
        check(' /sbin/initrc/'+label+' rootfs ' in mounts,n+' '+label)
    scratch={}
    if j['peer_profile'] in FSTAB:
        from .ram import NODES
        check('R5_SONY_FSTAB_OK' in t and 'R5_SCRATCH_FAIL' not in t and
              '/sbin/initrc/fstab rootfs ' not in t and '/sbin/initrc/fstab.ext rootfs ' not in t,
              n+' factory tables')
        for key,target in [*NODES.items(),(10,'/etc'),(10,'/var')]:
            if key==22:continue
            dev='/dev/nflasha'+str(key)
            check(dev+' '+target+' vfat rw,' in mounts,n+' FAT '+target)
            scratch[target]=dev
        check(re.findall(r'R5_SCRATCH number=(\d+) backing=ram bytes=(\d+) loop=(\d+) ro=0',t)==
             [(str(k),str(z),str(i))for i,(k,z)in enumerate(v['scratch'].items(),6)],n+' guest volumes')
        check(re.findall(r'R5_SEED_MEDIA number=(\d+) path=(\S+)',t)==
              [('2','/setting'),('10','/tmp'),('18','/lens')],n+' seeded FATs')
    else:
        for name in ('tmp','setting','etc','var','cert','lens','log'):
            check(' /'+name+' rootfs rw' in mounts,n+' RAM '+name)
    pairs=re.findall(r'R5_IMAGE_CHAIN init2=(\d+) caller=(\d+) media=ro',t)
    return pairs,dict(attachments=len(attached),readonly=final,stock_pivot=True,scratch=scratch)
