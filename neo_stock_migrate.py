"""Offline stock-profile converter. Only numeric reviewed maps are distributed."""
from pathlib import Path
from collections import Counter
import argparse,json,struct,sys,re,math
import xml.etree.ElementTree as ET
from amf_spans import Save,u29,require
from neo_save_port import sha,spans,invariant,FIELDS,exclusive
from neo_vanilla_port import VanillaSpans,object_data
from neo_stock_profiles import recognize,load_profiles
from neo_save_ticket import show_ticket

def maps_from_target(selected):
    path=Path(selected).resolve(strict=True)
    root=path if path.is_dir() else path.parent
    def maprow(file):
        row=next(({c.get("name"):c.text for c in t}for t in ET.parse(file).iter("table")if t.get("name")=="maps" and any(c.get("name")=="id" and c.text=="2"for c in t)),None)
        require(row is not None and row["strName"]=="MapMiniMichigan.png","reviewed map row missing")
        return [int(x)for x in re.split(r"[,\s]+",row["strDef"].strip())if x]
    a=maprow(root/"data/maps.xml");b=maprow(root/"Mods/NeoScavExtended/NSEoverride/data/maps.xml")
    require(len(a)==len(b)==12720,"reviewed map geometry mismatch")
    return a,b

def patch(raw,source_profile,bundle,map_arrays=None):
    require(source_profile in ("vanilla","stock747"),"unsupported source profile")
    vanilla=source_profile=="vanilla";mapping=bundle["routes"][source_profile]
    s=VanillaSpans(raw) if vanilla else Save(raw)
    require(s.fields<=FIELDS,"unknown source schema")
    hints={v for _,_,v,_,f in s.tokens if f=="m_strVersion"}
    require(hints=={"v1.15 1/6/2017"},"unexpected base-engine version")
    source_fields=s.root_fields
    require(("m_aWeather" not in source_fields) if vanilla else ("m_aWeather" in source_fields),"save schema contradicts selected source")
    changes=Counter();unresolved=Counter();edits=[];nums=[];vectors=[];strings=[];terrain=[]
    def mapped(domain,value,scope):
        table=mapping["items"] if domain=="items" else mapping["recipes"] if domain=="recipes" else mapping["numeric"][domain]
        t=table.get(str(value))
        if t is None:
            unresolved[(domain,str(scope),str(value),"no reviewed stock identity")]+=1
            return value
        changes[domain]+=int(str(t)!=str(value));return t
    for a,b,k,scope,v in s.numbers:
        n=int(mapped(k,v,scope));nums.append(n)
        if n!=v:edits.append((a,b,u29(n)))
    if vanilla:
        g=object_data(raw);defaults=bundle["vanilla_defaults"];hours=g["m_fHours"]
        require(type(hours) in (int,float) and math.isfinite(hours) and 0<=hours<=24,"vanilla beta supports reviewed early-game state only (0-24 in-game hours)")
        require(not g["m_vCreatures"] and not g["m_objPlayer"]["m_vFactions"] and g["m_objPlayer"]["m_nAttackMode"]==0,"vanilla NPC/faction/non-default combat state still needs review")
        require(s.game_end==len(raw)-1 and "m_aWeather" not in g,"unreviewed vanilla root or trailing entries")
        source_map,target_map=map_arrays
        require(len(source_map)==len(target_map)==12720,"map dimensions changed")
        source_triggers=set(defaults["source_triggers"])
        target_all={v-1 for v in mapping["numeric"]["m_aEncounterTriggers"].values()}
        introduced=[x for x in defaults["target_triggers"] if x not in target_all]
    for a,b,k,field,values,offset in s.vectors:
        out=tuple(int(mapped(k,v+offset,field))-offset for v in values)
        if vanilla and field=="m_vEncounterTriggersRemaining":
            require(set(values)<=source_triggers,"unreviewed vanilla trigger state")
            out=tuple(dict.fromkeys((*out,*introduced)))
            start,end=s.trigger_span
            if out!=values:edits.append((start,end,u29(len(out)*2+1)+raw[a-1:a]+struct.pack(f">{len(out)}i",*out)))
            changes["new target triggers"]+=len(introduced)
        elif out!=values:
            edits.append((a,b,struct.pack(f">{len(out)}i",*out)))
        vectors.append(out)
    a,b,fixed,old_recipes=s.recipes
    if vanilla:
        default_old=set(defaults["source_recipes"])
        require(default_old<=set(old_recipes),"nonstandard vanilla starting recipe history")
        extra=[int(mapped("recipes",x,"learned recipes"))for x in old_recipes if x not in default_old]
        new_recipes=tuple(dict.fromkeys((*defaults["target_recipes"],*extra)))
        changes["rebased recipe defaults added"]+=len(set(defaults["target_recipes"])-default_old)
        changes["rebased recipe defaults removed"]+=len(default_old-set(defaults["target_recipes"]))
    else:new_recipes=tuple(int(mapped("recipes",x,"learned recipes"))for x in old_recipes)
    if new_recipes!=old_recipes:
        edits.append((a,b,u29(len(new_recipes)*2+1)+bytes([fixed])+struct.pack(f">{len(new_recipes)}i",*new_recipes)))
    if vanilla:
        indices=[x for x in s.hex_fields if x[0]=="m_nMapIndex"]
        types=[x for x in s.hex_fields if x[0]=="m_nIndex"]
        hexes=g["m_vVisibleHexes"]
        require(len(indices)==len(types)==len(hexes),"unsupported vanilla hex layout")
        for h,(_,_,_,mi),(_,a,b,index) in zip(hexes,indices,types):
            require(0<=mi<len(source_map) and mi==h["m_nMapIndex"] and index==h["m_nIndex"]==source_map[mi],"dynamic vanilla terrain requires review")
            dest=target_map[mi]
            if dest!=index:
                require(not h["m_bCampTile"] and not h["m_vCampItems"] and not h["m_vOccupantIndices"] and h["m_fScent"]==0,"changed map cell contains camp, player or NPC state")
                require(all(i["strID"]=="93.4" for i in h["m_vItems"]),"changed map cell contains unreviewed ground structure")
                # Every nested saved item still passes the same ID mapper;
                # preserve all contents and explicitly disclose new terrain.
                terrain.append({"map_index":mi,"old_index":index,"new_index":dest,"scavenge_slots_retained":len(h["m_vScavengeItems"])})
                changes["terrain"]+=1;edits.append((a,b,u29(dest)))
    table={}
    def encode_string(value):
        if not value:return b"\x01"
        if value in table:return u29(table[value]*2)
        val=value.encode("utf8");table[value]=len(table)
        return u29(len(val)*2+1)+val
    inserted=False
    if vanilla:
        weather=list(defaults["weather_1"] if hours==1 else defaults["weather_0"])
        if hours!=1:weather[5]=defaults["weather_0"][5]+hours*3600000
        edits.append((s.root_header_start,s.root_header_end,u29(s.root_header+16)))
    for a,b,v,scope,field in s.tokens:
        if vanilla and not inserted and a>=s.root_trait_end:
            edits.append((s.root_trait_end,s.root_trait_end,encode_string("m_aWeather")))
            strings.append("m_aWeather");inserted=True
        out=str(mapped("items",v,scope)) if field=="strID" else v
        strings.append(out);enc=encode_string(out)
        if enc!=raw[a:b]:edits.append((a,b,enc))
    if vanilla:
        require(inserted,"weather field insertion point missing")
        wd=bytearray(b"\x09"+u29(len(weather)*2+1)+b"\x01");strings.append("")
        for value in weather:
            if type(value) is bool:wd+=bytes([3 if value else 2])
            elif type(value) in (int,float):wd+=b"\x05"+struct.pack(">d",float(value))
            else:wd+=b"\x06"+encode_string(value);strings.append(value)
        edits.append((s.game_end,s.game_end,bytes(wd)));changes["weather initialized"]+=1
    report={"status":"refused","code":"migration-refused","source_profile":source_profile,"target_profile":"stock748",
            "source_sha256":sha(raw),"changed":[[k,"stock",v]for k,v in changes.items()if v],
            "unresolved":[[*k,v]for k,v in unresolved.items()],"terrain_changes":terrain}
    if vanilla:
        report["recipe_counts"]=[len(old_recipes),len(new_recipes)]
        report["weather_initialized"]=weather
        report["note"]="NSE starting knowledge and new triggers added; extra learned recipes and completed triggers preserved. Vanilla did not store weather; initialized from reviewed NSE starting weather adjusted to saved hour."
    if unresolved:return None,report
    output=bytearray();cursor=0
    for a,b,data in sorted(edits):
        require(cursor<=a<=b<=len(raw),"overlapping or out-of-range edits")
        output+=raw[cursor:a]+data;cursor=b
    output+=raw[cursor:];output[2:6]=(len(output)-6).to_bytes(4,"big");output=bytes(output)
    check=VanillaSpans(output) if vanilla else Save(output)
    require([x[-1]for x in check.numbers]==nums and [x[4]for x in check.vectors]==vectors and check.recipes[3]==new_recipes and [x[2]for x in check.tokens]==strings,"round-trip mismatch")
    if vanilla:
        restored=object_data(output)
        require(restored["m_aWeather"]["__array__"]==weather,"weather round-trip mismatch")
        require([h["m_nIndex"]for h in restored["m_vVisibleHexes"]]==[target_map[h["m_nMapIndex"]]for h in hexes],"terrain round-trip mismatch")
    require(raw[s.game_end:]==output[check.game_end:],"SOL trailing metadata changed")
    require(invariant(raw,s.tracked_spans()if vanilla else spans(s))==invariant(output,check.tracked_spans()if vanilla else spans(check)),"unrelated bytes changed")
    report.update(status="ready",code="ready",target_sha256=sha(output),unrelated_bytes_verified=True)
    return output,report

def bundle_path():
    return Path(getattr(sys,"_MEIPASS",Path(__file__).parent))/"stock_profiles.json"
def convert(source,source_selection,target_selection,source_profile=None,attest=False,destination=None,report_path=None,bundle=None):
    # A source directory identifies the installation, not the save. Require an
    # explicit user statement that the supplied backup belongs to the profile.
    require(attest,"confirm this save was created in the selected stock source profile")
    bundle=bundle or load_profiles(bundle_path())
    require(bundle["format"]=="NEO_STOCK_PROFILE_V1","unsupported stock bundle")
    target=recognize(target_selection,bundle)
    require(target["profile"]=="stock748","target is not the reviewed stock 7.4.8 installation")
    if source_selection:
        detected=recognize(source_selection,bundle)
        require(detected["profile"] in ("vanilla","stock747"),detected["reason"])
        require(source_profile is None or detected["profile"]==source_profile,"source profile choice contradicts installation")
        source_profile=detected["profile"]
    require(source_profile in ("vanilla","stock747"),"select the old stock installation or explicitly identify the original stock profile")
    s=Path(source).resolve(strict=True)
    require("sharedobjects" not in str(s).lower(),"copy the live save to a separate backup first")
    for out in (destination,report_path):
        if out:
            out=Path(out).resolve()
            require(out!=s and not out.exists() and "sharedobjects" not in str(out).lower(),"refusing source, existing, or live output")
    if destination and report_path:require(Path(destination).resolve()!=Path(report_path).resolve(),"output/report collision")
    require(s.is_file() and s.stat().st_size<=64*1024*1024,"not a supported save backup size")
    raw=s.read_bytes()
    adjacent=Path(str(s)+".migration.json")
    if adjacent.is_file() and adjacent.stat().st_size<=1024*1024:
        try:
            prior=json.loads(adjacent.read_text(encoding="utf-8-sig"))
        except (ValueError,OSError,UnicodeError):prior={}
        require(not (prior.get("target_profile")=="stock748" and prior.get("target_sha256")==sha(raw)),
                "this backup is already a NeoSavePort stock 748 output")
    result,report=patch(raw,source_profile,bundle,maps_from_target(target_selection)if source_profile=="vanilla" else None)
    report["source_installation_verified"]=bool(source_selection)
    report["source_save_origin_attested"]=True
    require(s.read_bytes()==raw,"source changed during migration")
    if report_path:exclusive(Path(report_path),json.dumps(report,indent=2).encode("utf8"))
    if result is not None and destination:exclusive(Path(destination),result)
    return result,report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--detect",type=Path,help="inspect a game directory or EXE")
    p.add_argument("--source",type=Path);p.add_argument("--source-install",type=Path)
    p.add_argument("--source-profile",choices=("vanilla","stock747"))
    p.add_argument("--target-install",type=Path)
    p.add_argument("--attest-source",action="store_true")
    p.add_argument("--output",type=Path);p.add_argument("--dry-run",action="store_true");p.add_argument("--report",type=Path)
    a=p.parse_args(argv)
    try:
        if a.detect:
            print(json.dumps(recognize(a.detect,load_profiles(bundle_path())),indent=2));return 0
        require(a.source and a.target_install and bool(a.output)!=a.dry_run,"select source, target installation and output or dry-run")
        out,report=convert(a.source,a.source_install,a.target_install,a.source_profile,a.attest_source,a.output,a.report)
        print(json.dumps(report,indent=2));return 0 if out is not None else 2
    except (OSError,ValueError,KeyError,IndexError,TypeError,struct.error,UnicodeError) as e:
        print("REFUSED: "+str(e),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())


