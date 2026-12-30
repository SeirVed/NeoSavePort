"""NEO Save Port: conservative offline 747-to-748 migration prototype."""
from argparse import ArgumentParser
from collections import defaultdict,Counter
from hashlib import sha256
from pathlib import Path
import json,struct,sys,re
from amf_spans import Save,u29,require

ITEM_ID=re.compile(r"\d+\.\d+\Z")
STATIC_TABLES=("m_dictFactions","m_aAttackModes","m_aHexTypes")
# Reviewed SaveGameData, Creature, Condition, Wound, Item, Hex and FlxPoint fields.
FIELDS=set("""Alive Identified WetTempAdjustMod bAsleep fCoreTemp fDurability fFoodDebt fHoursSlept fSleepDebt fSleepQuality fWaterDebt m_aWeather m_bAlive m_bCampTile m_bHiding m_bScavTut m_bSplinted m_bStaunched m_dictCamps m_dictMapLabels m_dictMinimapLabels m_fAngle m_fBleedRate m_fBloodLeft m_fBluntArmor m_fBluntSeverity m_fBluntSeverityOld m_fCutArmor m_fCutSeverity m_fCutSeverityOld m_fDate m_fHealPerHourMod m_fHours m_fImmuneLeft m_fInfectRate m_fLeader m_fMoney m_fMoveCost m_fMoveReserveRemaining m_fMovesLeft m_fPain m_fPainLeft m_fScent m_fSleepAwareness m_fVisibility m_fZoom m_nAttackMode m_nCampItems m_nExploredState m_nID m_nIndex m_nMapIndex m_nMorality m_nScentOwnerIndex m_nSlotIndex m_nStacked m_objLocker m_objPlayer m_ptHex m_strCharname m_strUsername m_strVersion m_vCampItems m_vComponents m_vCreatures m_vEncQueue m_vEncounterTriggersRemaining m_vEventQueue m_vFactions m_vItems m_vKnownRecipes m_vNonInventoryItems m_vOccupantIndices m_vScavengeItems m_vStack m_vVisibleHexes m_vWaypoints ptOffset strID vAllWoundSlots vCurrentStates x y waypointRow""".split())
# Unknown source layout (including fresh 748 AI state arrays) is refused rather
# than making assumptions. Support future versions by adding reviewed schema.
def sha(raw):return sha256(raw).hexdigest()
def load_json(path):
    raw=path.read_bytes();return json.loads(raw.decode("utf-8-sig")),sha(raw)
def row_key(row):return (str(row[0]),str(row[1]),*row[3:])
class Rows:
    def __init__(self,old,new):
        self.old=defaultdict(set);self.new=defaultdict(set);self.dest=defaultdict(set)
        for r in old:self.old[str(r[2])].add(row_key(r))
        for r in new:
            self.new[str(r[2])].add(row_key(r));self.dest[row_key(r)].add(str(r[2]))
    def match(self,v):
        rows=self.old.get(str(v),set())
        candidates={x for row in rows for x in self.dest.get(row,set())}
        if len(candidates)==1:return candidates.pop(),"same authored row and signature"
        return None,"unknown source" if not rows else "ambiguous or missing authored signature"
class Catalog:
    def __init__(self,old,new):
        self.old=old;self.new=new;self.owners=defaultdict(set);self.dest=defaultdict(set);self.newowners=defaultdict(set)
        for t,out in [(old,self.owners),(new,self.newowners)]:
            for ns,rows in t["owners"].items():
                for local,v in rows.items():out[str(v)].add((ns,str(local)))
        for k,owners in self.newowners.items():
            for owner in owners:self.dest[owner].add(k)
    def match(self,v):
        v=str(v);name=self.old["definitions"].get(v)
        if name is None:return None,"unknown source"
        owners=self.owners[v]
        candidates={k for owner in owners for k in self.dest[owner] if self.new["definitions"].get(k)==name}
        if len(candidates)==1:return int(candidates.pop()),"same authored row and name"
        # Base records do not have mod-owner entries in runtime capture. Only
        # the unchanged numeric identity + same display label are allowed.
        if not owners and not self.newowners[v] and self.new["definitions"].get(v)==name:
            return int(v),"same base row and name"
        return None,"ambiguous or missing authored identity"
def checked_catalogs(old,new,ev,oldhash,newhash):
    require(ev.get("format")=="NEO_SAVE_PORT_REVIEW_V1" and ev.get("source_schema")=="NSE747","unsupported evidence format/schema")
    require(ev.get("source_catalog_sha256")==oldhash and ev.get("target_catalog_sha256")==newhash,"evidence does not match exact catalog hashes")
    require(ev.get("map_identity_verified") is True and ev.get("source_load_order_verified") is True and ev.get("target_load_order_verified") is True,"map/load-order evidence missing")
    require(ev.get("source_map_rows_sha256")==ev.get("target_map_rows_sha256") and re.fullmatch("[a-f0-9]{64}",ev.get("source_map_rows_sha256","")),"map identity digests missing or different")
    for key in ("source_getmods_sha256","target_getmods_sha256"):
        require(re.fullmatch("[a-f0-9]{64}",ev.get(key,"")),"missing reviewed getmods identity")
    for table in STATIC_TABLES:require(old["catalogs"][table]==new["catalogs"][table],f"{table} changed; this prototype will not reinterpret dependent indices")
def make_item_resolver(old,new,ev):
    items=Rows(old["items"],new["items"]);recipes=Rows(old["recipes"],new["recipes"])
    renames={}
    for review in ev.get("reviewed_renames",[]):
        before,after=review["source"],review["target"]
        require(before in old["items"] and after in new["items"],"reviewed rename row not in exact catalogs")
        require(before[:2]==after[:2] and before[3]==after[3] and before[4]!=after[4],"reviewed rename is not a display-only change with same authored identity")
        require(items.old[str(before[2])]=={row_key(before)} and items.new[str(after[2])]=={row_key(after)},"ambiguous reviewed rename runtime identity")
        require(str(before[2]) not in renames,"duplicate reviewed rename")
        renames[str(before[2])]=str(after[2])
    headline=ev.get("headlines",{})
    checked_headline=False
    if headline:
        # A reviewed evidence manifest must bind exact old/new headline rows.
        require(headline.get("source_rows_sha256")==headline.get("target_rows_sha256") and re.fullmatch("[a-f0-9]{64}",headline.get("source_rows_sha256","")),"headline identity evidence invalid")
        require(type(headline.get("count")) is int and headline["count"]>0,"headline count missing")
        require(headline.get("source_template") in old["items"] and headline.get("target_template") in new["items"],"headline templates absent from catalogs")
        require(row_key(headline["source_template"])==row_key(headline["target_template"]) and str(headline["source_template"][2])==str(headline["target_template"][2])=="7.0","newspaper template identity changed")
        require(items.old["7.0"]=={row_key(headline["source_template"])} and items.new["7.0"]=={row_key(headline["target_template"])},"ambiguous newspaper template")
        checked_headline=True
    def resolve(v):
        if not ITEM_ID.fullmatch(v):return None,"unsupported runtime item ID"
        g,n=v.split(".");n=int(n)
        if g=="7" and n>0:
            if not checked_headline or not 1<=n<=headline["count"]:return None,"unverified dynamic newspaper headline"
            return v,"verified unchanged newspaper headline"
        if g=="9" and n>0:
            if v not in items.old:return None,"source recipe slip absent from runtime catalog"
            target,reason=recipes.match(n)
            if target is None:return None,"recipe slip "+reason
            target="9."+target
            if target not in items.new:return None,"destination recipe slip absent from runtime catalog"
            return target,"recipe slip: "+reason
        if v in renames:return renames[v],"reviewed authored item description change"
        return items.match(v)
    return resolve,recipes.match

def invariant(data,spans):
    h=sha256();cursor=6
    for start,end in sorted(spans):
        require(cursor<=start<=end<=len(data),"overlapping/out-of-range edit spans")
        h.update(data[cursor:start]);cursor=end
    h.update(data[cursor:]);return h.hexdigest()
def spans(s):
    return [(a,b)for a,b,*_ in s.tokens]+[(a,b)for a,b,*_ in s.numbers]+[(a,b)for a,b,*_ in s.vectors]+[s.recipes[:2]]

def migrate(raw,old,new,ev,oh,nh):
    checked_catalogs(old,new,ev,oh,nh)
    save=Save(raw);require(save.fields<=FIELDS,"unknown save fields: "+", ".join(sorted(save.fields-FIELDS)))
    idx={k:Catalog(old["catalogs"][k],new["catalogs"][k]) for k in ("m_aConditions","m_aCreatures","m_aEncounters","m_aEncounterTriggers")}
    reviewed={}
    for r in ev.get("reviewed_numeric_identities",[]):
        table=r["table"];a,b=str(r["source"]),str(r["target"]);i=idx[table]
        require(a==b and i.old["definitions"].get(a)==i.new["definitions"].get(b)==r["name"] and r["source_row_sha256"]==r["target_row_sha256"] and re.fullmatch("[a-f0-9]{64}",r["source_row_sha256"]),"invalid reviewed numeric identity")
        require(i.owners[a]=={tuple(x)for x in r["source_owners"]} and i.newowners[b]=={tuple(x)for x in r["target_owners"]},"reviewed numeric owner mismatch")
        reviewed[(table,a)]=int(b)
    def number_match(table,v):
        if (table,str(v)) in reviewed:return reviewed[(table,str(v))],"reviewed unchanged authored XML despite alias change"
        return idx[table].match(v)
    lookup,recipe=make_item_resolver(old,new,ev)
    edits=[];changed=Counter();preserved=Counter();unresolved=Counter()
    cache={}
    def convert(kind,scope,v,fn):
        key=(kind,str(v))
        if key not in cache:cache[key]=fn(v)
        target,reason=cache[key]
        if target is None:
            unresolved[kind,str(scope),str(v),reason]+=1
            return v
        if str(v)!=str(target):changed[kind,str(scope),str(v),str(target),reason]+=1
        else:preserved[kind,reason]+=1
        return target
    nums=[]
    for a,b,table,scope,v in save.numbers:
        target=int(convert(table,scope,v,lambda v:number_match(table,v)));nums.append(target)
        if target!=v:edits.append((a,b,u29(target)))
    vecs=[]
    for a,b,table,field,values,offset in save.vectors:
        mapped=tuple(int(convert(table,field,v+offset,lambda v:number_match(table,v)))-offset for v in values);vecs.append(mapped)
        if mapped!=values:edits.append((a,b,struct.pack(f">{len(mapped)}i",*mapped)))
    a,b,fixed,values=save.recipes;mapped=tuple(int(convert("recipes","m_vKnownRecipes",v,recipe))for v in values)
    if mapped!=values:edits.append((a,b,u29(len(mapped)*2+1)+bytes([fixed])+struct.pack(f">{len(mapped)}i",*mapped)))
    strings={};expected=[]
    for a,b,v,scope,field in save.tokens:
        target=str(convert("items",scope,v,lookup)) if field=="strID" else v
        expected.append(target)
        if not target:encoded=b"\x01"
        elif target in strings:encoded=u29(strings[target]*2)
        else:
            text=target.encode("utf8");strings[target]=len(strings);encoded=u29(len(text)*2+1)+text
        if raw[a:b]!=encoded:edits.append((a,b,encoded))
    report={"source_sha256":sha(raw),"source_catalog_sha256":oh,"target_catalog_sha256":nh,"changed":[[*k,v] for k,v in changed.items()],"preserved":[[*k,v]for k,v in preserved.items()],"unresolved":[[*k,v]for k,v in unresolved.items()]}
    if unresolved:return None,report
    result=bytearray();cursor=0
    for a,b,v in sorted(edits):
        require(cursor<=a<=b<=len(raw),"overlapping/out-of-range edits");result+=raw[cursor:a]+v;cursor=b
    result+=raw[cursor:];result[2:6]=(len(result)-6).to_bytes(4,"big");result=bytes(result)
    verify=Save(result)
    require([x[2]for x in verify.tokens]==expected,"string round-trip failed")
    require([x[-1]for x in verify.numbers]==nums,"numeric reference round-trip failed")
    require([x[4]for x in verify.vectors]==vecs,"vector round-trip failed")
    require(verify.recipes[3]==mapped,"known recipes round-trip failed")
    require(verify.data[verify.game_end:]==save.data[save.game_end:],"unrelated SOL metadata changed")
    require(invariant(raw,spans(save))==invariant(result,spans(verify)),"unrelated payload bytes changed")
    report["target_sha256"]=sha(result);report["unrelated_bytes_verified"]=True
    return result,report

def exclusive(path,data):
    with path.open("xb") as f:f.write(data)
def main(argv=None):
    p=ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True,help="immutable backup nsSGv1.sol, not a live file")
    p.add_argument("--source-catalog",type=Path,required=True)
    p.add_argument("--target-catalog",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True,help="reviewed pair manifest")
    p.add_argument("--source-sha256",required=True,help="expected backup SHA256")
    mode=p.add_mutually_exclusive_group(required=True);mode.add_argument("--dry-run",action="store_true");mode.add_argument("--output",type=Path)
    p.add_argument("--report",type=Path,help="optional new JSON report file")
    a=p.parse_args(argv)
    try:
        source=a.source.resolve(strict=True)
        require("sharedobjects" not in str(source).lower(),"use a backup outside live Flash SharedObjects")
        for dst in (a.output,a.report):
            if dst:
                d=dst.resolve()
                require(d!=source and not d.exists() and "sharedobjects" not in str(d).lower(),"refusing existing, source, or live save output")
        if a.output and a.report:require(a.output.resolve()!=a.report.resolve(),"output/report collision")
        raw=source.read_bytes();require(sha(raw)==a.source_sha256.lower(),"source SHA256 mismatch")
        old,oh=load_json(a.source_catalog);new,nh=load_json(a.target_catalog);ev,_=load_json(a.evidence)
        result,report=migrate(raw,old,new,ev,oh,nh)
        require(source.read_bytes()==raw,"source changed during migration")
        if a.report:exclusive(a.report,json.dumps(report,indent=2,ensure_ascii=False).encode("utf8"))
        print(json.dumps({"status":"ready" if result is not None else "refused","source_sha256":report["source_sha256"],"target_sha256":report.get("target_sha256"),"changes":sum(x[-1]for x in report["changed"]),"unresolved":report["unresolved"][:30]},indent=2))
        if result is None:return 2
        if a.output:exclusive(a.output,result)
        return 0
    except (OSError,ValueError,KeyError,TypeError,IndexError,struct.error,UnicodeError) as e:
        print(f"REFUSED: {e}",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
