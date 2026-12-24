"""Bounded read-only access to the 4.00 apps partition. Never mounted on the host."""
import hashlib, stat, struct
from stock import check

LENGTH=410652672
BLOCKS=LENGTH//1024
def elf(header,size):
    check(size>=65536 and size<=160*1024**2 and len(header)>=64 and
          header[:7]==b'\x7fELF\x02\x01\x01' and struct.unpack_from('<HHI',header,16)==(3,183,1),
          '需要解包后的 AArch64 appFw.so 动态库')
    phoff,=struct.unpack_from('<Q',header,32)
    eh,entry,num=struct.unpack_from('<HHH',header,52)
    check((eh,entry)==(64,56) and 0<num<512 and 64<=phoff<=size-entry*num,'应用程序头不完整')

def app_identity(disk):
    """Read only /lib/appFw.so. No symlinks, recursive traversal or arbitrary output paths."""
    u=lambda p:struct.unpack_from('<I',disk,p)[0]
    h=lambda p:struct.unpack_from('<H',disk,p)[0]
    check(len(disk)==LENGTH and h(1080)==0xef53 and h(1082)==1 and
          (u(1024),u(1028),u(1044),u(1048),u(1056),u(1064),h(1112))==
          (100352,BLOCKS,1,0,8192,2048,128) and u(1120)==2,'应用分区格式不兼容或未正常卸载')
    def inode(ino,kind,limit):
        check(1<=ino<=100352,'inode 范围异常')
        group,num=divmod(ino-1,2048)
        table=u(2048+32*group+8)
        check(1<table<=BLOCKS-256,'inode 表异常')
        pos=table*1024+128*num
        size=u(pos+4)
        check(stat.S_IFMT(h(pos))==kind and 0<size<=limit and u(pos+20)==0 and
              (kind!=stat.S_IFREG or not u(pos+108)),'应用分区文件类型或长度异常')
        return size,pos+40
    def blocks(ino,kind,limit):
        size,base=inode(ino,kind,limit)
        def pieces(block,depth,left):
            check(block<BLOCKS,'应用分区块越界')
            if not block:
                while left:
                    n=min(left,1024)
                    yield bytes(n)
                    left-=n
            elif not depth:
                yield disk[block*1024:block*1024+left]
            else:
                capacity=1024*(256**(depth-1))
                for child in struct.unpack_from('<256I',disk,block*1024):
                    if not left:break
                    n=min(capacity,left)
                    yield from pieces(child,depth-1,n)
                    left-=n
        for j,block in enumerate(struct.unpack_from('<15I',disk,base)):
            if not size:break
            level=max(j-11,0)
            n=min(size,1024*256**level)
            yield from pieces(block,level,n)
            size-=n
        check(not size,'应用分区文件不完整')
    def child(ino,want):
        result=[]
        for page in blocks(ino,stat.S_IFDIR,1024*1024):
            p=0
            while p<len(page):
                check(p+8<=len(page),'目录项不完整')
                num,width,length=struct.unpack_from('<IHB',page,p)
                check(8+length<=width<=len(page)-p and width%4==0,'目录项异常')
                if num and page[p+8:p+8+length]==want:result.append(num)
                p+=width
        check(len(result)==1,'找不到唯一的 /lib/appFw.so')
        return result[0]
    app=child(child(2,b'lib'),b'appFw.so')
    size,_=inode(app,stat.S_IFREG,160*1024**2)
    digest=hashlib.sha256()
    for i,page in enumerate(blocks(app,stat.S_IFREG,160*1024**2)):
        if not i:elf(bytes(page[:64]),size)
        digest.update(page)
    return digest.hexdigest()

