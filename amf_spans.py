"""Validate and collect AMF3 spans from a NEO Scavenger nsSGv1 SOL.

This is a conservative reader, not a general-purpose AMF serializer. Only the
verified 747/748 object layout is supported; externalizable data is rejected.
"""
import struct

HEADER=b"TCSO\x00\x04\x00\x00\x00\x00\x00\x06nsSGv1\x00\x00\x00\x03"
ITEM_SCOPES={"m_vVisibleHexes","m_vNonInventoryItems","inventory/m_objPlayer","inventory/m_vCreatures","locker/m_objPlayer","locker/m_vCreatures","m_objPlayer","m_vCreatures"}
VECTOR_TABLES={"m_vEventQueue":("m_aEncounters",1),
               "m_vEncounterTriggersRemaining":("m_aEncounterTriggers",1),
               "m_vEncQueue":("m_aEncounters",0),
               "m_vKnownRecipes":("recipes",0)}

def require(ok,message):
    if not ok: raise ValueError(message)

def u29(number):
    if number<0:number+=1<<29
    require(0<=number<1<<29,"U29 out of range")
    if number<128:return bytes([number])
    if number<16384:return bytes([128|number>>7, number&127])
    if number<2097152:return bytes([128|number>>14,128|(number>>7&127),number&127])
    return bytes([128|number>>22,128|(number>>15&127),128|(number>>8&127),number&255])

class Save:
    def __init__(self,data):
        self.data=data;self.pos=28;self.strings=[];self.traits=[];self.objects=[]; self.tokens=[]
        self.numbers=[];self.vectors=[];self.recipes=None;self.root_fields=set();self.fields=set()
        require(len(data)>=31 and data[:2]==b"\x00\xbf" and data[6:28]==HEADER,"not nsSGv1 AMF3 SOL")
        require(int.from_bytes(data[2:6],"big")==len(data)-6,"incorrect SOL length")
        require(self.string()=="objSG","expected objSG root")
        self.value(root=True)
        require(self.recipes is not None and self.byte()==0,"missing known recipes or game-entry terminator")
        self.game_end=self.pos-1
        require({"m_vKnownRecipes","m_objPlayer","m_vVisibleHexes","m_vCreatures"}<=self.root_fields,"unsupported save root schema")
    def take(self,n):
        require(0<=n<=len(self.data)-self.pos,f"truncated SOL at {self.pos}")
        b=self.data[self.pos:self.pos+n];self.pos+=n;return b
    def byte(self):return self.take(1)[0]
    def uint(self):
        value=0
        for _ in range(3):
            b=self.byte();value=(value<<7)|(b&127)
            if b<128:return value
        return (value<<8)|self.byte()
    def string(self,scope=None,field=None):
        start=self.pos;header=self.uint()
        if header&1:
            value=self.take(header>>1).decode("utf-8")
            if value:self.strings.append(value)
        else:
            require(header>>1<len(self.strings),"invalid AMF string reference")
            value=self.strings[header>>1]
        self.tokens.append((start,self.pos,value,scope,field))
        return value
    def value(self,scope=None,field=None,root=False,depth=0):
        require(depth<200,"AMF nesting limit")
        if field is not None:
            self.fields.add(field)
            if root:self.root_fields.add(field)
        if field=="vCurrentStates":scope="conditions/"+str(scope)
        if field=="m_vItems" and scope in ("m_vCreatures","m_objPlayer"):scope="inventory/"+scope
        if field=="m_objLocker" and scope in ("m_vCreatures","m_objPlayer"):scope="locker/"+scope
        if field=="m_vWaypoints":scope="waypoints/"+str(scope)
        marker=self.byte()
        if root:require(marker==10,"objSG is not an object")
        numeric_table=("m_aConditions" if str(scope).startswith("conditions/") else "m_aCreatures" if scope=="m_vCreatures" else None) if field=="m_nID" else None
        if field=="strID":require(marker==6 and scope in ITEM_SCOPES,f"unsupported item ID scope/type: {scope}, {marker}")
        if numeric_table:require(marker==4,f"unsupported {numeric_table} numeric representation")
        vec=VECTOR_TABLES.get(field)
        if vec:require(marker==13,f"unsupported {field} vector representation {marker}")
        if field=="m_vWaypoints":require(marker==16,"waypoint list must be object vector")
        if field=="waypointRow":require(marker==13,"waypoint row must be int vector")
        if marker<=3:return
        if marker==4:
            start=self.pos;num=self.uint();signed=num-(1<<29) if num&1<<28 else num
            if numeric_table:self.numbers.append((start,self.pos,numeric_table,scope,signed))
            return
        if marker==5:self.take(8);return
        if marker==6:self.string(scope,field);return
        start=self.pos;header=self.uint();count=header>>1
        require(marker in (7,8,9,10,11,12,13,14,15,16,17),f"unknown AMF marker {marker} at {start-1}")
        if not header&1:
            require(count<len(self.objects),"invalid AMF object reference")
            old_marker,old_scope,old_field=self.objects[count]
            require(old_marker==marker,"AMF object reference type mismatch")
            # A reference cannot silently reinterpret a runtime-ID vector or reuse an
            # item/condition object under another domain with different mapping rules.
            require(not vec and field not in ("m_vWaypoints","waypointRow"),"referenced ID vectors unsupported")
            require(old_scope==scope or marker not in (9,10,16,17),f"cross-scope AMF object reference: {old_scope} -> {scope}")
            return
        self.objects.append((marker,scope,field))
        def recurse(s=None,f=None,r=False):self.value(s,f,r,depth+1)
        if marker in (7,11,12):self.take(count)
        elif marker==8:self.take(8)
        elif marker==9:
            if count>len(self.data)-self.pos:raise ValueError("impossible AMF array length")
            while key:=self.string():recurse(scope,key)
            for _ in range(count):recurse(scope)
        elif marker==10:
            if header&3==1:
                require(header>>2<len(self.traits),"invalid AMF trait reference")
                fields,dynamic=self.traits[header>>2]
            else:
                require(not header&4,"externalizable AMF object unsupported")
                self.string();n=header>>4;require(n<=len(self.data)-self.pos,"impossible AMF trait length")
                fields=[self.string() for _ in range(n)];dynamic=bool(header&8);self.traits.append((fields,dynamic))
            for key in fields:
                if root:self.root_fields.add(key)
                recurse(key if root else scope,key)
            if dynamic:
                while key:=self.string():
                    if root:self.root_fields.add(key)
                    recurse(key if root else scope,key)
        elif marker in (13,14,15):
            fixed=self.byte();require(fixed in (0,1),"bad vector fixed flag")
            payload=self.pos;size=count*(8 if marker==15 else 4);raw=self.take(size)
            if field=="waypointRow":
                require(count==3,"unsupported waypoint tuple")
                self.vectors.append((payload+8,self.pos,"m_aEncounters","m_vWaypoints[2]",(struct.unpack(">3i",raw)[2],),0))
            if vec:
                values=struct.unpack(f">{count}i",raw)
                if field=="m_vKnownRecipes":
                    require(self.recipes is None and scope==field,"duplicate/non-root known recipes")
                    self.recipes=(start,self.pos,fixed,values)
                else:self.vectors.append((payload,self.pos,vec[0],field,values,vec[1]))
        elif marker==16:
            require(count<=len(self.data)-self.pos,"impossible vector length")
            self.byte();self.string()
            for _ in range(count):recurse(scope,"waypointRow" if field=="m_vWaypoints" else None)
        elif marker==17:
            require(count<=len(self.data)-self.pos,"impossible dictionary length")
            self.byte()
            for _ in range(count*2):recurse(scope)
