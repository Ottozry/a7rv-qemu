"""Select a disconnected, guest-only USB controller from the ILCE-7RM5 DTB."""
import struct

def usb_tree(tree,source,which,meta):
    if which not in ('core','full'):raise ValueError('USB configuration')
    root='/soc'
    regs=root+'/fusb_dwc3regs'
    otg=root+'/fusb_otg'
    top=root+'/usbs'
    usb=top+'/usb@0'
    if (source[regs]['reg']!=struct.pack('>QQ',0xf10c0000,0x11000) or
        source[usb]['reg']!=source[regs]['reg'] or source[otg]['phandle']!=source[usb]['extcon'] or
        source[usb]['interrupts']!=struct.pack('>III',0,184,4)):
        raise ValueError('unexpected camera USB hardware')
    if any(v.get('phandle')==source[otg]['phandle'] for v in tree.values()):
        raise ValueError('OTG handle collision')
    names=[root,otg,regs]
    if which=='full':names+=[top,usb]
    for n in names:
        if n in tree:raise ValueError(n)
        tree[n]=dict(source[n])
    if top in names:
        for attr,unit in [('clocks','clock-controller@0'),('resets','rst@300')]:
            reg=tree[top][attr]
            old=source['/soc/scu@F1388000/'+unit]['phandle']
            new=tree['/r5-syscon/'+unit]['phandle']
            if len(reg)!=32 or any(reg[i:i+4]!=old for i in range(0,len(reg),8)):
                raise ValueError('USB clock/reset references')
            tree[top][attr]=b''.join(new+reg[i+4:i+8] for i in range(0,len(reg),8))
    meta['usb_tree']=dict(variant=which,paths=names,attached=False)
