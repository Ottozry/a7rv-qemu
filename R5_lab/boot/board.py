"""Read and repack a QEMU-generated flat device tree, big-endian.""" 
import struct
def dt_read(b):
 magic,ts,o,n=struct.unpack_from('>4I',b)
 assert magic==0xd00dfeed and ts<=len(b)
 tree={}; stack=[]
 while o<ts:
  tag=struct.unpack_from('>I',b,o)[0];o+=4
  if tag==1:
   end=b.index(b'\0',o);stack.append(b[o:end].decode());o=(end+4)&~3
   node='/'.join(stack) or '/'
   tree[node]={}
  elif tag==2:stack.pop()
  elif tag==3:
   s,k=struct.unpack_from('>II',b,o);o+=8
   tree['/'.join(stack) or '/'][b[n+k:b.index(b'\0',n+k)].decode()]=b[o:o+s];o=(o+s+3)&~3
  elif tag==4:continue
  elif tag==9:break
  else: raise ValueError(tag)
 return tree

def pack(tree):
    strings=bytearray()
    body=bytearray()
    u=lambda *args: struct.pack('>'+str(len(args))+'I',*args)
    def padded(s):return s+bytes(-len(s)%4)
    indices={}
    def emit(node):
        body.extend(u(1)+padded(node.split('/')[-1].encode()+b'\0'))
        for name,value in tree[node].items():
            if name not in indices:
                indices[name]=len(strings)
                strings.extend(name.encode()+b'\0')
            body.extend(u(3,len(value),indices[name])+padded(value))
        for n in tree:
            if n!='/' and (n.rsplit('/',1)[0] or '/')==node:
                emit(n)
        body.extend(u(2))
    emit('/')
    body.extend(u(9))
    data=u(0xd00dfeed,56+len(body)+len(strings),56,56+len(body),40,17,16,0,len(strings),len(body))+bytes(16)+body+strings
    assert dt_read(data)==tree
    return data
