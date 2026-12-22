"""Build only an add-on virtual device. Neither boot nor mount the original files."""
from pathlib import Path
import os,sys,hashlib,json,subprocess
D=Path(__file__).resolve().parent
ROOT=D.parent
O=ROOT/'out'
C=ROOT.parent/'menu/cp/caller/source/cp-transport'
S=D/'source/cp-transport'
link=sys.argv[1:]==['vram']
body=sys.argv[1:]==['body']
rawadc=sys.argv[1:]==['rawadc'] or body
panellist=sys.argv[1:]==['panellist'] or rawadc
native=sys.argv[1:]==['scanout'] or panellist
station=sys.argv[1:]==['station'] or native
background=sys.argv[1:]==['vactive'] or station
peer=sys.argv[1:]==['vpeer'] or background
imager=sys.argv[1:]==['sensor'] or link or peer
adc=sys.argv[1:]==['adc'] or imager
if adc:S=D/'source/adc-transport'
if imager:S=D/'source'/('transport-'+sys.argv[1])
S.mkdir(exist_ok=True,parents=True)
O.mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT.parent/'cp'))
from build_r5 import shape
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def base(file,expected):
    p=C/file
    if sha(p)!=expected:raise ValueError('changed '+file)
    return p.read_text()
b=base('build.py','921cd6c86354e07cc7a14d19683f81447a72a6e8578c6d989150e964af1465df')
src=base('transport.c','36b3e9ae57b9005bdadaac310fbe3695e127a838ee0f94416c1597e883eda3e8')
desc=base('descriptor.S','84fde1d87d28e0964ce28cb220663e692dd5ac5e2266130cd216e070a51b59af')
def change(a,z):
    global src
    if src.count(a)!=1:raise ValueError(a)
    src=src.replace(a,z)
change('GROUP_LIMIT 32u','GROUP_LIMIT 96u')
change('bins=32','bins=96')
change('u64 sequence, u32 depth)','u64 sequence, u32 depth, u32 id)')
src=src.replace('WATCH_DEST,sequence','id,sequence')
change('static u32 caller_seen;','')
change('const int sample_caller = id==WATCH_DEST && !caller_seen;','const int sample_caller = sequence<=1000 && bytes!=1504 && id!=0x92a208fcu;')
change('if (sample_caller) caller_seen=1;','')
change('r5_report_context(sequence,depth);','r5_report_context(sequence,depth,id);')
change('if (sample_caller) r5_report_context(sequence,depth,id);',r'''if (sample_caller) r5_report_context(sequence,depth,id);
    if (sequence<2000 && event.bin>=GROUP_LIMIT && !handled && id!=0x92a208fcu && bytes!=1504)
        printk("\0016R5_EXTRA seq=%lu src=%#x dst=%#x cmd=%#x bytes=%u\n",sequence,source,id,command,bytes);
    if (sequence<2000 && (source&0xfffff000u)==0x81cf6000u && command==source && bytes>=32)
        printk("\0016R5_FLOW seq=%lu size=%u meta=%x/%x/%x/%x/%x id=%x spec=%x\n",
           sequence,bytes,get32(body+4),get32(body+8),get32(body+12),get32(body+16),
           get32(body+20),get32(body+24),get32(body+28));
    if(sequence<2000 && (source&0xfffff000u)==0x81cf6000u && command==source &&
       (bytes==48||bytes==64) && (get32(body+24)&0xffffu)==0x1000u)
        printk("\0016R5_PIN seq=%lu q=%x code=%x unit=%x/%x/%x/%x\n",
             sequence,id,get32(body+24),get32(body+32),get32(body+36),get32(body+40),get32(body+44));
    if (sequence<1000 && bytes>=8 && (id==ADF_QUEUE || id==HDMI_QUEUE || id==PORT_QUEUE))
        printk("\0016R5_PANEL seq=%lu word=%#x meta=%#x v=%#x size=%u\n",
             sequence,command,get32(body+4),bytes>=12?get32(body+8):bytes>=10?(u32)(body[8]|body[9]<<8):0u,bytes);''')
service=(D/'service.h').read_text()
if imager:service='#define R5_IMAGER 1\n'+service
if background:service='#define R5_BACKGROUND 1\n'+service
if native:service='#define R5_PANEL_CP 1\n'+service
if panellist:service='#define R5_PANEL_HANDLE 1\n'+service
if body:service='#define R5_LIRO_DISPLAY 1\n'+service
for inc in ('capture.h','display.h','pool.h','flow.h','pins.h','imager.h','remote.h'):
    service=service.replace('#include "'+inc+'"',(D/inc).read_text())
change('static int receive(u32 id, void *message) {',service+'\nstatic int receive(u32 id, void *message) {')
change('u32 source = osal_get_msg_src(message);','''u32 source = osal_get_msg_src(message);
    struct response answer={0};
    int task=0;
    if (r5_depth()==0) task=__task_pid_nr_ns(r5_current(),PIDTYPE_PID,0);''')
change('struct sample event = record_group(source, id, command, bytes);','''struct sample event = record_group(source, id, command, bytes);
    /* Validate and take a bounded local copy before releasing the request. */
    int handled=business(&answer,task>0?(u32)task:0,id,source,body,bytes);
    u32 ready=camera.ready;''')
change('if (sequence <= 16 || !(sequence & (sequence - 1)))',r'''if (handled) {
        int rc2=handled>0?deliver(id,source,&answer):handled;
        if(id==POOL_QUEUE)printk("\0016R5_DMM op=%#x handle=%#x status=%d bytes=%u bus=%#x\n",answer.op,answer.w[3],(int)answer.w[0]>>16,answer.op==0x18?answer.w[4]:answer.w[8],answer.w[6]);
        printk("\0016R5_BUSINESS seq=%lu task=%d service=%#x client=%#x op=%#x size=%u answer=%u ready=%u rc=%d\n",
            sequence,task,id,source,answer.op,bytes,handled>0?answer.n:0,ready,rc2);
    } else if (sequence <= 16 || !(sequence & (sequence - 1)))''')
change('no CP execution or business replies','selectively model declared cold-start messages in RAM')
change('discard_unimplemented_async=1','typed_device=1 discard_unimplemented_async=1')
desc=desc.replace('no CP business replies','typed RAM-only peripherals')
b=b.replace("'osal_reg_public', 'osal_free_msg',","'memset', 'osal_reg_public', 'osal_valloc_msg_wait', 'osal_snd_msg', 'osal_set_msg_src', 'osal_free_msg',")
if imager:
    change('    u32 ready=camera.ready;',r'''    u32 ready=camera.ready;
    if (sequence<10000 && id==CP_BACKUP_Q && command==0x30 && bytes==40)
        printk("\0016R5_VOLATILE src=%x meta=%x/%x/%x ctl=%x/%x/%x/%x phase=%x aux=%x status=%d\n",
            source,get32(body+4),get32(body+8),get32(body+12),get32(body+16),get32(body+20),
            get32(body+24),get32(body+28),get32(body+32),get32(body+36),handled?(int)answer.w[1]:1);
    if (sequence<10000 && bytes>=4 && (id==CAM_BACKGROUND||id==IMAGE_AGENT||(source&0xfffff000u)==0x81026000u))
        printk("\0016R5_IMAGE_IO seq=%lu task=%d src=%x dst=%x cmd=%x size=%u tag=%x arg=%x\n",
            sequence,task,source,id,command,bytes,bytes>=8?get32(body+4):0,
            (command==0x40a20005 || command==0x40a30005) && bytes==12?body[8]:0);''')
if adc and not rawadc:
    change('int __attribute__((section(".init.text"))) init_module(void) {',
           (D/'adc.h').read_text()+'\nint __attribute__((section(".init.text"))) init_module(void) {')
    change('if (!rc) r5_export_counts();','if (!rc) {r5_export_counts(); r5_register_adc();}')
    b=b.replace("expected = {'memset',","expected = {'gpio_get_data_bit','osal_reg_sync_msg_queue_cb','memset',")
if link:
    mark='int __attribute__((section(".init.text"))) init_module(void) {'
    change(mark,(D/'pcitest.h').read_text()+'\n'+mark+
           r''' 
    int result=r5_dma_prove();
    printk("\0016R5_PCITEST verified=%d rc=%d\n",result==0,result);''')
    extra=('pci_find_bus pci_get_domain_bus_and_slot pci_bus_read_config_dword pci_enable_device '
           'pci_dev_put pci_set_master pcidma_connect pcidma_transfer_async get_zeroed_page '
           'free_pages arch_va_to_phys msleep').split()
    b=b.replace('expected = {','expected = {'+','.join(map(repr,extra))+',')
if peer:
    if background:
        change('if (sequence<10000 && bytes>=4 && (id==CAM_BACKGROUND',
               'if ((sequence<10000 || (source&0xfffff000u)==0x81026000u) && bytes>=4 && (id==CAM_BACKGROUND')
    extra=('pci_find_bus pci_get_domain_bus_and_slot pci_bus_read_config_dword pci_enable_device '
           'pci_dev_put pci_set_master pcidma_connect').split()
    b=b.replace('expected = {','expected = {'+','.join(map(repr,extra))+',')
    mark='static int receive(u32 id, void *message) {'
    change(mark,(D/'record.h').read_text()+'\n'+(D/'pciready.h').read_text()+'\n'+mark)
    mark='int __attribute__((section(".init.text"))) init_module(void) {'
    change(mark,mark+r'''
    int result=r5_pci_start();
    if(result){printk("\0013R5_ROM_FAILED rc=%d\n",result);return result;}''')
    # No PCI calls under the transport lock. Include only the observed
    # incoming fields. A negative test or a failed transfer stays negative.
    change('    struct response answer={0};',r'''    struct response answer={0};
    u32 ticket=(id==CP_BACKUP_Q && bytes==40)?r5_peer_ticket():0;''')
    change('    u32 ready=camera.ready;',r'''    u32 ready=camera.ready;
    int snapshot=(id==CP_BACKUP_Q && handled==1 && answer.op==0x30 && answer.n==40);
    if(snapshot) {
        u32 phase=answer.w[8];
        answer.w[1]=(u32)r5_record_result(&r5_settings_reader,task,phase,ticket);
        if(!answer.w[1] && phase==3)answer.w[8]=1;
        printk("\0016R5_ROM_STATUS task=%d phase=%u ticket=%x status=%d\n",
            task,phase,ticket,(int)answer.w[1]);
    }''')
    # Distinct response allocation. On an unsuccessful reply, ownership
    # remains with the caller. Stop accepting further transactions on
    # this board rather than guessing about the pending reader's state.
    change('    long rc = osal_free_msg(id, message);',r'''    if(snapshot) {
        int posted=deliver(id,source,&answer);
        if(posted) {
            flags=_raw_spin_lock_irqsave(&lock_word);
            retained[lease].message=0;
            --inflight_count;
            faulted=1;
            _raw_spin_unlock_irqrestore(&lock_word,flags);
            printk("\0013R5_ROM_FAILED reply=%d stopped=1\n",posted);
            return posted;
        }
    }
    long rc = osal_free_msg(id, message);''')
    change('int rc2=handled>0?deliver(id,source,&answer):handled;',
           'int rc2=snapshot?0:(handled>0?deliver(id,source,&answer):handled);')
if station:
    # Avoid synchronous serial output for thousands of periodic screen
    # notifications while recording counts for all of them as before.
    change('sequence<=1000 && bytes!=1504','sequence<=1000 && id!=0x9088076bu && bytes!=1504')
    change('sequence<2000 && event.bin>=GROUP_LIMIT',
           'sequence<2000 && id!=0x9088076bu && event.bin>=GROUP_LIMIT')
    src='#define R5_CONTACT_LOG 1\n'+src
if native:
    change('id!=0x9088076bu && bytes!=1504',
           'id!=0x9088076bu && (id!=PANEL_REMOTE || sequence<350) && bytes!=1504')
    change(r'printk("\0016R5_BUSINESS',r'if(id!=PANEL_REMOTE || sequence<=380 || !(sequence&255)) printk("\0016R5_BUSINESS')
if rawadc:
    change('if(id==POOL_QUEUE)printk','if(id==POOL_QUEUE && (answer.op!=0x2a || sequence<350))printk')
    change('id!=PANEL_REMOTE || sequence<=380','(id!=PANEL_REMOTE && answer.op!=0x2a) || sequence<=380')
    change('id!=PANEL_REMOTE || sequence<350','(id!=PANEL_REMOTE && id!=POOL_QUEUE) || sequence<350')
if body:
    key='    ok &= ok_node(debugfs_create_u32("groups", 0400, dir, &groups));'
    change(key,key+'''
    ok &= ok_node(debugfs_create_u32("presents",0400,dir,&r5_panel.presents));''')
    change('    u32 ready=camera.ready;',r'''    u32 ready=camera.ready;
    if(id==PANEL_REMOTE && answer.op==0x2002 && handled>0 &&
       (r5_panel.presents<=4 || !(r5_panel.presents & (r5_panel.presents-1))))
        printk("\0016R5_LIRO_OSD n=%u task=%d handle=%x\n",r5_panel.presents,task,PANEL_ID);''')
for file,s in [('build.py',b),('descriptor.S',desc),('transport.c',src)]:
    (S/file).write_text(s,encoding='utf8')
if (D/'test.c').exists():
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-O2','-fsanitize=address,undefined','-fno-omit-frame-pointer',str(D/'test.c'),'-o',str(O/'device-test')],check=True)
    subprocess.run([str(O/'device-test')],check=True,timeout=12)
built=Path(subprocess.check_output([sys.executable,'-B',str(S/'build.py')],text=True).strip())
shape(built)
sys.path.insert(0,str(ROOT))
from peer_profiles import BRIDGES
target=O/(sys.argv[1]+'.ko' if imager else 'adc.ko' if adc else BRIDGES[-1]+'.ko')
target.write_bytes(built.read_bytes())
if sha(built)!=sha(target):raise ValueError('build mismatch')
print('Device',sha(target),built.relative_to(ROOT))
