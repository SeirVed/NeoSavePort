"""Read-only recognition of the exact reviewed stock installation, not save origin."""
from pathlib import Path
from hashlib import sha256
import json,re,struct,zlib,sys
from urllib.parse import parse_qsl

def require(ok,msg):
    if not ok:raise ValueError(msg)
def digest(raw):return sha256(raw).hexdigest()
def stable(obj):return digest(json.dumps(obj,ensure_ascii=True,separators=(",",":"),sort_keys=True).encode("utf8"))
def exe_movie_hash(exe):
    require(exe.stat().st_size<=256*1024*1024,"oversized executable")
    raw=exe.read_bytes()
    require(len(raw)>8 and raw[:2]==b"MZ","not a Windows projector executable")
    magic,size=struct.unpack("<II",raw[-8:])
    require(magic==0xfa123456 and 8<=size<=len(raw)-8 and size<128*1024*1024,"unrecognized projector footer")
    movie=raw[-8-size:-8];n=int.from_bytes(movie[4:8],"little")
    require(8<=n<=128*1024*1024,"invalid or oversized projector movie")
    if movie[:3]==b"CWS":
        dec=zlib.decompressobj()
        payload=dec.decompress(movie[8:],n-8+1)
        require(len(payload)==n-8 and dec.eof and not dec.unconsumed_tail and not dec.unused_data,"movie decompression length mismatch")
        movie=b"FWS"+movie[3:8]+payload
    require(movie[:3]==b"FWS" and len(movie)==n,"unrecognized movie format or length")
    return digest(movie)
def registration(root):
    path=root/"getmods.php"
    if not path.is_file():return []
    raw=path.read_text(encoding="utf-8-sig")
    require(len(raw)<100_000,"oversized registration")
    parsed=parse_qsl(raw.replace("\r","").replace("\n",""),keep_blank_values=True)
    values={}
    for key,value in parsed:
        require(key not in values,"duplicate registration key")
        values[key]=value
    names={int(m.group(1)) for k in values if (m:=re.fullmatch(r"strModName(\d+)",k))}
    urls={int(m.group(1)) for k in values if (m:=re.fullmatch(r"strModURL(\d+)",k))}
    require(names==urls==set(range(len(names))),"non-consecutive or incomplete registration")
    require(set(values)=={"nRows"}|{f"strMod{name}{i}" for i in names for name in ("Name","URL")},"unknown registration fields")
    n=int(values.get("nRows","0"))
    require(n in {len(names),max(0,len(names)-1)},"registration count mismatch")
    result=[]
    for i in sorted(names):
        name=values[f"strModName{i}"].strip()
        rel=values[f"strModURL{i}"].replace("\\","/").strip()
        bits=rel.split("/")
        require(len(bits)>=2 and bits[0].lower()=="mods" and all(x not in ("",".","..") and ":" not in x for x in bits),"unsafe/nonstandard mod directory")
        folder=root.joinpath(*bits).resolve(strict=True)
        require(folder.is_dir() and folder.is_relative_to(root),"mod directory outside installation")
        result.append((name,rel.lower(),folder))
    return result
def installation_facts(selection):
    q=Path(selection).expanduser().resolve(strict=True)
    if q.is_dir():
        root=q;exe=root/"NEOScavenger.exe"
        require(exe.is_file(),"choose NEOScavenger.exe or select the executable directly")
    else:
        require(q.suffix.lower()==".exe","choose the game's directory or EXE")
        exe=q;root=q.parent
    reg=registration(root)
    actual=[]
    for index,folder in [(-1,root/"data")]+[(i,r[2])for i,r in enumerate(reg)]:
        require(folder.is_dir(),"missing game data directory")
        folder=folder.resolve(strict=True)
        require(folder.is_relative_to(root),"data directory outside installation")
        found=[]
        for path in folder.rglob("*.xml"):
            if not path.is_file():continue
            require(path.resolve(strict=True).is_relative_to(folder),"XML points outside data directory")
            require(path.stat().st_size<=32*1024*1024 and len(found)<10000,"oversized or unusually large XML collection")
            found.append((path.relative_to(folder).as_posix().lower(),digest(path.read_bytes())))
        require(found,"missing XML data")
        actual.append((index,sorted(found)))
    return {"movie_sha256":exe_movie_hash(exe),
            "registration":[[name,rel]for name,rel,_ in reg],
            "data_sha256":stable(actual),"data_files":sum(len(x[1])for x in actual)}
def load_profiles(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))
def recognize(selection,profiles):
    facts=installation_facts(selection)
    candidates=[key for key,expected in profiles["installations"].items() if facts==expected]
    engine=[key for key,expected in profiles["installations"].items() if facts["movie_sha256"]==expected["movie_sha256"]]
    return {"profile":candidates[0] if len(candidates)==1 else None,
            "engine_candidates":engine,"facts":facts,
            "reason":"verified engine and loaded XML/registration" if len(candidates)==1 else ("known engine, unreviewed registration or data" if engine else "unknown engine")}


