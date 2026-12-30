"""Read-only AMF3/SOL decoder with object, trait and string references preserved."""
import struct

class AMF:
    def __init__(self, data):
        self.data, self.pos = data, 0
        self.strings, self.traits, self.objects = [], [], []
    def read(self, n):
        b = self.data[self.pos:self.pos+n]
        if len(b) != n: raise ValueError('Truncated AMF')
        self.pos += n
        return b
    def byte(self): return self.read(1)[0]
    def uint(self):
        v=0
        for _ in range(3):
            b=self.byte(); v=(v<<7)|(b&127)
            if b<128: return v
        return (v<<8)|self.byte()
    def string(self):
        n=self.uint()
        if not n&1: return self.strings[n>>1]
        s=self.read(n>>1).decode('utf-8')
        if s: self.strings.append(s)
        return s
    def value(self):
        m=self.byte()
        if m<2: return None
        if m<4: return m==3
        if m==4:
            n=self.uint(); return n-(1<<29) if n&(1<<28) else n
        if m==5: return struct.unpack('>d',self.read(8))[0]
        if m==6: return self.string()
        h=self.uint()
        if not h&1: return self.objects[h>>1]
        if m==10:
            if h&3==1: cls,fields,dynamic=self.traits[h>>2]
            else:
                if h&4: raise ValueError('Externalizable unsupported')
                cls=self.string(); fields=[self.string() for _ in range(h>>4)]; dynamic=bool(h&8)
                self.traits.append((cls,fields,dynamic))
            obj={'__class__':cls}; self.objects.append(obj)
            for field in fields: obj[field]=self.value()
            if dynamic:
                while True:
                    field=self.string()
                    if not field: break
                    obj[field]=self.value()
            return obj
        if m==9:
            obj={'__array__':[], '__assoc__':{}}; self.objects.append(obj)
            while True:
                key=self.string()
                if not key: break
                obj['__assoc__'][key]=self.value()
            obj['__array__'].extend(self.value() for _ in range(h>>1))
            return obj
        if m in (13,14,15,16):
            obj=[]; self.objects.append(obj); self.byte()
            if m==16:
                self.string(); obj.extend(self.value() for _ in range(h>>1))
            else:
                fmt={13:'i',14:'I',15:'d'}[m]
                obj.extend(struct.unpack('>'+fmt*(h>>1),self.read((8 if m==15 else 4)*(h>>1))))
            return obj
        if m in (7,11,12):
            obj=self.read(h>>1); self.objects.append(obj); return obj
        if m==8:
            obj=struct.unpack('>d',self.read(8))[0]; self.objects.append(obj); return obj
        if m==17:
            obj=[]; self.objects.append(obj); self.byte()
            obj.extend((self.value(),self.value()) for _ in range(h>>1)); return obj
        raise ValueError(f'Unsupported marker {m} at {self.pos}')

def load_sol(path):
    data=path.read_bytes()
    assert data[:2]==b'\0\xbf' and int.from_bytes(data[2:6],'big')==len(data)-6
    assert data[6:10]==b'TCSO'
    name_len=int.from_bytes(data[16:18],'big')
    start=18+name_len
    assert int.from_bytes(data[start:start+4],'big')==3
    parser=AMF(data); parser.pos=start+4
    result={}
    while parser.pos<len(data):
        key=parser.string(); result[key]=parser.value(); assert parser.byte()==0
    assert parser.pos==len(data)
    return result, parser

if __name__=='__main__':
    from pathlib import Path
    from collections import Counter
    import sys,json
    root,parser=load_sol(Path(sys.argv[1]))
    print('roots',list(root),'objects',len(parser.objects))
    print(Counter(x.get('__class__') for x in parser.objects if isinstance(x,dict)))
    for cls in ('SaveGameItem','SaveGameItemInstance','SaveGameData','SaveGameCreature'):
        samples=[x for x in parser.objects if isinstance(x,dict) and x.get('__class__')==cls]
        if samples:
            print(cls, {k: (f'{type(v).__name__}[{len(v)}]' if isinstance(v,(list,dict)) else v) for k,v in samples[0].items()})
