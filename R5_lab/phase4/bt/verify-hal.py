"""Review the pinned R5 4.00 ELF files and saved QEMU observations without executing them."""
import json, re, struct
from verify import BT, FS, sha, check

# The table address returned by the exported getter and the reference from
# wrapper_bt_interface_init were read from the public ELF entry points in 4.00.
# Pin these hashes so a firmware change requires a new compatibility review.
STOCK={
    'libhardware.so':'86416c4fc2fc3385ac66efa8543fa6190234544ab74d1231ffbcdd8333c5f027',
    'libInfraBluetoothCore.so':'867d49bb929773c64d831f4c1b342a29ef210cee426f9b1aba23ef938f7b5b55',
    'libbluetoothdefault.so':'cd5854a4fce37e4186c36c7cb5b1d5b0ca50e75813dde7f74b746c87c4e67d81',
    'libObj.so':'0d0be8f1e48b3c74330f9afab698ac352b3c2a922f7231ffc836591529a9fdf9',
    'libBTUtils.so':'175283ffc2c4a7a37d8efc04a7f6ef83d6431896173a4e70f400a255f9152262',
    'libosal_uipc.so':'09ebf5980237fc473077dc844763dcb00cba423f431646e3be7c0ca49ea70ff3',
    'libbt-vendor.so':'64b14a713359e6435859201b661cafc2495132a3e6106826b63691788eee3fb4',
}

class StockELF:
    def __init__(self,name):
        path=FS/'nflasha15/lib'/name
        check(sha(path)==STOCK[name],name)
        b=self.raw=path.read_bytes()
        check(b[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',b,18)[0]==183,name)
        start=struct.unpack_from('<Q',b,40)[0]
        count=struct.unpack_from('<H',b,60)[0]
        self.sections=list(struct.iter_unpack('<IIQQQQIIQQ',b[start:start+count*64]))
        self.symbols={}
        self.order=[]
        self.reloc={}
        self.needed=[]
        def data(s):return b[s[4]:s[4]+s[5]]
        for sec in self.sections:
            if sec[1] in (6,11):
                names=data(self.sections[sec[6]])
                def string(i):return names[i:names.index(0,i)].decode()
                if sec[1]==6:
                    self.needed=[string(i) for tag,i in struct.iter_unpack('<QQ',data(sec)) if tag==1]
                else:
                    for ix,info,other,ndx,va,size in struct.iter_unpack('<IBBHQQ',data(sec)):
                        self.order.append(string(ix))
                        self.symbols[string(ix)]=(va,size)
            elif sec[1]==4:
                for va,info,addend in struct.iter_unpack('<QQq',data(sec)):
                    self.reloc[va]=(info>>32,addend)
    def pos(self,va):
        sec=next(s for s in self.sections if s[3] and s[3]<=va<s[3]+s[5])
        return sec[4]+va-sec[3]
    def qword(self,va):return struct.unpack_from('<Q',self.raw,self.pos(va))[0]

def check_abi():
    hw=StockELF('libhardware.so')
    bt=StockELF('libbluetoothdefault.so')
    core=StockELF('libInfraBluetoothCore.so')
    obj=StockELF('libObj.so')
    utils=StockELF('libBTUtils.so')
    for name in ('_Z16PhyKeyConfigFreePv','_Z17PhyKeyConfigAllociPi'):
        check(not utils.symbols[name][0] and obj.symbols[name][0],name)
    osal=StockELF('libosal_uipc.so')
    vendor=StockELF('libbt-vendor.so')
    needs=sorted(k for k,(v,_) in vendor.symbols.items() if k.startswith('osal_') and not v)
    check(len(needs)==6 and all(osal.symbols[k][0] for k in needs),'vendor OSAL imports')
    check('libosal_uipc.so' not in vendor.needed and vendor.symbols['BLUETOOTH_VENDOR_LIB_INTERFACE'][0],'vendor interface')
    check(hw.symbols['hw_get_module'][0]!=0 and not bt.symbols['hw_get_module'][0],'hw_get_module')
    check('libhardware.so' in core.needed and 'libhardware.so' not in bt.needed,'ELF dependencies')
    hmi,size=bt.symbols['HMI']
    check(size==248 and struct.unpack_from('<IHH',bt.raw,bt.pos(hmi))==(0x48574d54,1,0),'HMI')
    check(bt.raw.startswith(b'bluetooth\0',bt.pos(bt.qword(hmi+8))),'module ID')
    check(bt.symbols['bluetooth__get_bluetooth_interface'][0] and bt.qword(0x20e5e8)==320,'getter')
    cb,sz=core.symbols['wrapper_server_dm_callbacks']
    check(sz==core.qword(cb)==144,'callback length')
    ref,addend=core.reloc[0x4ffe0]
    check(core.order[ref]=='wrapper_server_dm_callbacks' and addend==0,'stock table reference')
    return dict(stock=STOCK,module_bytes=248,interface_bytes=320,stock_callback_bytes=144,
                hw_get_module_provider='libhardware.so',bluetooth_dt_needed=bt.needed,
                vendor_dt_needed=vendor.needed,vendor_uses_osal=needs)

def evidence():
    abi=check_abi()
    runs={}
    for exe in ('hal-check','hal-init','hal-stock','hal-power','hal-vnet','hal-osal'):
        checksum,name=(BT/'out'/(exe+'.sha256')).read_text().split()
        check(name=='out/'+exe and sha(BT/name)==checksum,exe)
        for meta in sorted((BT.parent/'runs').glob('*/guest.json')):
            info=json.loads(meta.read_text())
            if info['build']['devices'].get('simulation/'+exe)!=checksum:continue
            args=info['command']
            check('-nodefaults' in args and '-nic' in args and args[args.index('-nic')+1]=='none','QEMU isolation')
            log=meta.with_suffix('.log')
            check(sha(log)==info['log_sha256'],log)
            text=log.read_text(errors='replace')
            check('R5_HCI_LOOP_OK' in text and 'R5_HCI_ATTACHED' in text,'PTY evidence')
            evidence=[s for s in text.splitlines() if s.startswith(('R5_HAL_','R5_TRIAL_','R5_LOADER_LIST','R5_STOCK_INIT_','R5_POWER_','R5_VENDOR_'))]
            runs[meta.parent.name]=dict(executable=exe,sha256=checksum,guest_log=sha(log),events=evidence,
                lookup_ok='R5_HAL_LOOKUP rc=0 module=1' in text,
                open_ok='R5_HAL_OPEN rc=0 device=1' in text,
                getter_ok='R5_HAL_INTERFACE present=1 size=320' in text,
                init_ret_zero='R5_HAL_INIT rc=0 enable_called=0' in text,
                stock_callbacks='R5_HAL_CALLBACKS stock=1 size=144' in text,
                close_ret_zero='R5_HAL_CLOSE rc=0' in text,
                init_process_clean=('R5_TRIAL_END init rc=0' in text or 'R5_STOCK_INIT_EXIT rc=0' in text or
                    ('R5_HAL_INIT rc=0' in text and 'R5_POWER_EXIT rc=0' in text)),
                power_requested='R5_POWER_BEGIN virtual_pty=1' in text,
                power_request_ret_zero='R5_POWER_REQUEST rc=0' in text,
                power_exit_ret_zero='R5_POWER_EXIT rc=0' in text,
                vendor_interface_error="lib_interface != NULL" in text,
                vendor_interface_load='R5_VENDOR_LOAD stage=after_osal ok=1 interface=1' in text,
                hci_thread_observed='thread name hci_thread started' in text,
                disable_ret_zero='R5_POWER_DISABLE rc=0' in text,
                hci_after_self_test_observed=sorted({int(k) for k in re.findall(r'VHCI trace=(\d+)',text) if int(k)>2}))
    if 'lazy' in runs:
        check(all(runs['lazy'][key] for key in ('lookup_ok','open_ok','getter_ok','stock_callbacks','init_ret_zero',
            'close_ret_zero','init_process_clean')),'lazy HAL regression')
    out=BT/'out/hal-evidence.json'
    out.write_text(json.dumps(dict(abi=abi,runs=runs),indent=2)+'\n')
    print('Stock HAL layout and guest traces validated:',list(runs))
    for mode,obs in runs.items():
        if not obs['events']:
            print(mode,'probe packaged only')
            continue
        successful=[key for key in ('lookup_ok','open_ok','getter_ok','stock_callbacks','init_ret_zero',
            'power_request_ret_zero','disable_ret_zero','close_ret_zero','init_process_clean') if obs[key]]
        print(mode,'observed',','.join(successful) or 'no successful HAL milestones')
if __name__=='__main__':evidence()
