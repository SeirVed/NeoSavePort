"""Reviewed vanilla 1.15 -> NSE 7.4.8 initial-state adapter.

This first adapter only accepts explicitly reviewed initial-state source saves.
It rebases built-in knowledge and initial trigger lists from the actual target
engine, preserves inventory and character state, and ports saved terrain cells.
It refuses progressed games until their story/faction/recipe state is reviewed.
"""
from pathlib import Path
from collections import Counter
import struct,sys
from amf_spans import Save,u29,require
from neo_save_port import sha,load_json,FIELDS,spans,invariant,make_item_resolver,Catalog

from amf_read import AMF

def object_data(raw):
    parser=AMF(raw);parser.pos=28
    require(parser.string()=="objSG","bad game root")
    return parser.value()

class VanillaSpans(Save):
    def __init__(self,raw):
        self.hex_fields=[]
        self.trigger_span=None
        self.weather_span=None
        parser=AMF(raw);parser.pos=28
        require(parser.string()=="objSG" and parser.byte()==10,"unexpected root trait")
        self.root_header_start=parser.pos
        self.root_header=parser.uint()
        self.root_header_end=parser.pos
        require(self.root_header&15==3,"only inline sealed game root is reviewed")
        parser.string()
        for _ in range(self.root_header>>4):parser.string()
        self.root_trait_end=parser.pos
        super().__init__(raw)
    def value(self,scope=None,field=None,root=False,depth=0):
        start=self.pos
        super().value(scope,field,root,depth)
        if scope=="m_vVisibleHexes" and field in ("m_nMapIndex","m_nIndex"):
            require(self.data[start]==4,"terrain/index is not AMF integer")
            parser=AMF(self.data);parser.pos=start
            value=parser.value()
            require(parser.pos==self.pos,"terrain integer span mismatch")
            self.hex_fields.append((field,start+1,self.pos,value))
        if field=="m_aWeather" and scope=="m_aWeather":
            self.weather_span=(start,self.pos)
        if field=="m_vEncounterTriggersRemaining":
            require(self.data[start]==13 and self.trigger_span is None,"unsupported trigger vector")
            self.trigger_span=(start+1,self.pos)
    def tracked_spans(self):
        basic=spans(self)
        # Include vector length header & fixed flag for the rebased vector.
        tr=next(x for x in self.vectors if x[3]=="m_vEncounterTriggersRemaining")
        basic.remove((tr[0],tr[1]))
        if self.weather_span:
            a,b=self.weather_span
            basic=[x for x in basic if not (a<=x[0] and x[1]<=b)]
            basic.append(self.weather_span)
        return basic+[self.trigger_span,(self.root_header_start,self.root_header_end)]+[(a,b) for _,a,b,_ in self.hex_fields]

def migrate_vanilla(raw,old,new,evidence,oh,nh,source_map,target_map,base_old,base_new,weather_source=None):
    require(evidence["format"] in ("NEO_VANILLA_INITIAL_REVIEW_V1","NEO_VANILLA_EARLY_REVIEW_V1"),"unsupported vanilla evidence")
    require(evidence["source_catalog_sha256"]==oh and evidence["target_catalog_sha256"]==nh,"catalog digest mismatch")
    require(sha(raw) in evidence["reviewed_source_save_sha256"],"source save not reviewed for initial-state adapter")
    require(sha(base_old)==evidence["source_baseline_sha256"] and sha(base_new)==evidence["target_baseline_sha256"],"baseline digest mismatch")
    require(len(source_map)==len(target_map)==12720,"unexpected map dimensions")
    require(evidence["source_map_sha256"]==sha(struct.pack(">12720i",*source_map)) and evidence["target_map_sha256"]==sha(struct.pack(">12720i",*target_map)),"map digest mismatch")
    s=VanillaSpans(raw);g=object_data(raw);oldbase=VanillaSpans(base_old);newbase=Save(base_new)
    require(s.fields<=FIELDS,"unknown source fields")
    early=evidence["format"]=="NEO_VANILLA_EARLY_REVIEW_V1"
    require((g["m_fHours"]==0 if not early else 0<g["m_fHours"]<=24) and not g["m_vCreatures"] and not g["m_objPlayer"]["m_vFactions"] and g["m_objPlayer"]["m_nAttackMode"]==0,
            "progressed character, faction, or combat state needs further review")
    gb=object_data(base_new)
    require(not gb["m_objPlayer"]["m_vFactions"] and gb["m_objPlayer"]["m_nAttackMode"]==0,"target defaults changed")
    require(s.recipes[3]==oldbase.recipes[3] or (early and set(oldbase.recipes[3])<=set(s.recipes[3])),"source known recipe history requires separate review")
    # All saved old default knowledge is replaced by the target game's real
    # initial knowledge (including new recipes, excluding retired resources).
    target_recipes=newbase.recipes[3]
    lookup,recipe_lookup=make_item_resolver(old,new,{"reviewed_renames":evidence["reviewed_renames"]})
    catalogs={k:Catalog(old["catalogs"][k],new["catalogs"][k]) for k in ("m_aConditions","m_aCreatures","m_aEncounters","m_aEncounterTriggers")}
    changes=Counter();unresolved=[];edits=[];expected_nums=[];expected_vec=[];expected_strings=[]
    extras=[x for x in s.recipes[3] if x not in set(oldbase.recipes[3])]
    preserved_learned=[]
    for x in extras:
        n,reason=recipe_lookup(x)
        if n is None:unresolved.append(["recipes","learned",str(x),reason,1])
        else:preserved_learned.append((x,int(n)))
    target_recipes=tuple(dict.fromkeys((*target_recipes,*(n for _,n in preserved_learned))))
    def mapped(table,v):
        target,reason=catalogs[table].match(v)
        if target is None:unresolved.append([table,"vanilla",str(v),reason,1]);return v
        if v!=target:changes[table]+=1
        return target
    for a,b,k,scope,v in s.numbers:
        n=mapped(k,v);expected_nums.append(n)
        if n!=v:edits.append((a,b,u29(n)))
    for a,b,k,field,vs,offset in s.vectors:
        if field=="m_vEncounterTriggersRemaining":
            oldvs=next(x[4] for x in oldbase.vectors if x[3]==field)
            require(vs==oldvs or (early and set(vs)<=set(oldvs)),"non-default trigger history requires separate review")
            dest=next(x[4] for x in newbase.vectors if x[3]==field)
            if early:
                # Keep every old trigger's completed/pending status; introduce
                # only default target triggers with no vanilla identity.
                c=catalogs["m_aEncounterTriggers"]
                all_old_targets=set()
                for value in c.old["definitions"]:
                    n,reason=c.match(int(value))
                    require(n is not None,"unreviewed trigger catalog identity")
                    all_old_targets.add(n-1)
                mapped_pending=[mapped(k,x+offset)-offset for x in vs]
                introduced=[x for x in dest if x not in all_old_targets]
                dest=tuple(dict.fromkeys((*mapped_pending,*introduced)))
            expected_trigger_dest=dest
            source_trigger_values=vs
            start,end=s.trigger_span;fixed=raw[a-1]
            edits.append((start,end,u29(len(dest)*2+1)+bytes([fixed])+struct.pack(f">{len(dest)}i",*dest)))
        else:
            dest=tuple(mapped(k,x+offset)-offset for x in vs)
            if dest!=vs:edits.append((a,b,struct.pack(f">{len(dest)}i",*dest)))
        expected_vec.append(dest)
    a,b,fixed,vs=s.recipes
    edits.append((a,b,u29(len(target_recipes)*2+1)+bytes([fixed])+struct.pack(f">{len(target_recipes)}i",*target_recipes)))
    hexes=g["m_vVisibleHexes"]
    index_spans=[x for x in s.hex_fields if x[0]=="m_nMapIndex"]
    type_spans=[x for x in s.hex_fields if x[0]=="m_nIndex"]
    require(len(index_spans)==len(type_spans)==len(hexes),"unexpected hex field layout")
    terrain=[]
    for h,(_,_,_,mi),(_,a,b,terrain_id) in zip(hexes,index_spans,type_spans):
        require(mi==h["m_nMapIndex"] and terrain_id==h["m_nIndex"] and 0<=mi<len(source_map),"hex span mismatch")
        require(terrain_id==source_map[mi],"modified vanilla terrain requires separate review")
        dest=target_map[mi]
        oldname=old["catalogs"]["m_aHexTypes"]["definitions"].get(str(terrain_id+1))
        newname=new["catalogs"]["m_aHexTypes"]["definitions"].get(str(dest+1))
        require(oldname and newname,"unknown authored terrain")
        if dest!=terrain_id or newname!=oldname:
            require(not h["m_bCampTile"] and not h["m_vCampItems"] and not h["m_vOccupantIndices"] and h["m_fScent"]==0,
                    "changed map cell contains player/NPC/camp state")
            def inventory_ids(items):
                found=[]
                for item in items:
                    found.append(item["strID"])
                    for subfield in ("m_vItems","m_vComponents","m_vStack"):
                        found.extend(inventory_ids(item.get(subfield,[])))
                return found
            ground_ids=inventory_ids(h["m_vItems"])
            require(not ground_ids or ground_ids==evidence.get("reviewed_ground_retention",{}).get(str(mi)),
                    "changed map cell contains unreviewed ground state")
            terrain.append({"map_index":mi,"old":terrain_id,"new":dest,"old_label":oldname,"new_label":newname,
                            "preserved_scavenge_items":len(h["m_vScavengeItems"]),"preserved_ground_ids":ground_ids})
            if dest!=terrain_id:edits.append((a,b,u29(dest)))
        changes["terrain"]+=int(dest!=terrain_id)
    require("m_aWeather" not in g and s.game_end==len(raw)-1,"expected reviewed vanilla root with absent weather and no trailing entries")
    if weather_source is None:weather_source=base_new
    else:require(sha(weather_source)==evidence["weather_baseline_sha256"],"weather baseline digest mismatch")
    weather_obj=object_data(weather_source)
    weather=weather_obj["m_aWeather"]["__array__"]
    require(len(weather)==7 and weather_obj["m_fHours"]==g["m_fHours"],"weather baseline time mismatch")
    require(all(type(weather[i]) in (int,float) for i in (0,1,2,5)) and all(type(weather[i]) is bool for i in (3,4)) and type(weather[6]) is str,"invalid baseline weather")
    table={}
    def encode_string(value):
        if not value:return b"\x01"
        if value in table:return u29(table[value]*2)
        val=value.encode("utf8");table[value]=len(table)
        return u29(len(val)*2+1)+val
    inserted_weather_field=False
    # The vanilla root is sealed: extend its field trait by one and insert
    # the new field name at the exact trait boundary. Rebuild subsequent AMF
    # string references using the new table order.
    edits.append((s.root_header_start,s.root_header_end,u29(s.root_header+16)))
    for a,b,v,scope,field in s.tokens:
        if not inserted_weather_field and a>=s.root_trait_end:
            edits.append((s.root_trait_end,s.root_trait_end,encode_string("m_aWeather")))
            expected_strings.append("m_aWeather");inserted_weather_field=True
        target=v
        if field=="strID":
            # Initial reviewed profile has no physical recipe slips/headlines.
            if v.startswith(("9.","7.")) and v.split(".")[1]!="0":
                unresolved.append(["items","vanilla",v,"dynamic slip/headline requires review",1])
            else:
                n,reason=lookup(v)
                if n is None:unresolved.append(["items","vanilla",v,reason,1])
                else:target=n;changes["items"]+=int(n!=v)
        expected_strings.append(target)
        enc=encode_string(target)
        if raw[a:b]!=enc:edits.append((a,b,enc))
    require(inserted_weather_field,"weather field insertion point missing")
    # New AMF array inserted at the end of the sealed root before its SOL
    # entry terminator. There are no later object/string references.
    weather_data=bytearray(b"\x09"+u29(len(weather)*2+1)+b"\x01")
    expected_strings.append("")
    for value in weather:
        if type(value) is bool:weather_data+=bytes([3 if value else 2])
        elif type(value) in (int,float):weather_data+=b"\x05"+struct.pack(">d",float(value))
        else:weather_data+=b"\x06"+encode_string(value);expected_strings.append(value)
    edits.append((s.game_end,s.game_end,bytes(weather_data)))
    target_trigger_values=expected_trigger_dest
    changes["missing weather initialized"]=1
    changes["recipe defaults added"]=len(set(target_recipes)-set(vs))
    changes["recipe defaults removed"]=len(set(vs)-set(target_recipes))
    changes["trigger defaults added"]=len(set(target_trigger_values)-set(source_trigger_values))
    changes["trigger defaults removed"]=len(set(source_trigger_values)-set(target_trigger_values))
    report={"source_sha256":sha(raw),"source_catalog_sha256":oh,"target_catalog_sha256":nh,
            "changed":[[k,"vanilla-initial",v] for k,v in changes.items() if v],
            "unresolved":unresolved,"terrain_changes":terrain,
            "recipes_rebased":{"old_count":len(vs),"new_count":len(target_recipes),"old_default_ids":list(vs),"new_default_ids":list(target_recipes)},
            "learned_recipes_preserved":preserved_learned,"triggers_rebased":{"old_count":len(source_trigger_values),"new_count":len(target_trigger_values),"consumed_old_preserved":sorted(set(oldvs)-set(source_trigger_values))},
            "weather_initialized":weather,"note":"Default knowledge rebased; reviewed extra learning and consumed triggers preserved. Changed untouched terrain adopts NSE map with legacy scavenging cache retained. Vanilla saves omit weather; target weather copied from same-time engine-generated baseline."}
    if unresolved:return None,report
    out=bytearray();cursor=0
    for a,b,v in sorted(edits):
        require(cursor<=a<=b<=len(raw),"overlapping patches")
        out+=raw[cursor:a]+v;cursor=b
    out+=raw[cursor:];out[2:6]=(len(out)-6).to_bytes(4,"big");out=bytes(out)
    check=VanillaSpans(out);newobj=object_data(out)
    require([x[-1] for x in check.numbers]==expected_nums and [x[4] for x in check.vectors]==expected_vec
            and check.recipes[3]==target_recipes and [x[2] for x in check.tokens]==expected_strings,"round-trip mismatch")
    require([h["m_nIndex"] for h in newobj["m_vVisibleHexes"]]==[target_map[h["m_nMapIndex"]] for h in hexes],"terrain round-trip mismatch")
    require(newobj["m_aWeather"]["__array__"]==weather,"weather round-trip mismatch")
    require(raw[s.game_end:]==out[check.game_end:],"SOL trailing metadata changed")
    require(invariant(raw,s.tracked_spans())==invariant(out,check.tracked_spans()),"unrelated bytes changed")
    report.update(target_sha256=sha(out),unrelated_bytes_verified=True)
    return out,report







