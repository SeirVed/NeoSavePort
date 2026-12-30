"""Synthetic tests only. No player saves or game/mod catalog data."""
import copy, json, hashlib, tempfile, unittest, subprocess, sys
from pathlib import Path
from unittest.mock import patch
from amf_spans import Save,HEADER,u29
from neo_save_port import sha,migrate
from neo_save_chain import Registry,get_route,execute_route
from neo_save_ticket import ticket,safe_registration,submit

def s(x):
    b=x.encode("utf8");return u29(2*len(b)+1)+b
def integer(x):return b"\x04"+u29(x)
def text(x):return b"\x06"+s(x)
def vec_int(xs):return b"\x0d"+u29(len(xs)*2+1)+b"\x00"+b"".join(x.to_bytes(4,"big",signed=True)for x in xs)
def vec_obj(xs):return b"\x10"+u29(len(xs)*2+1)+b"\x00"+s("*")+b"".join(xs)
def obj(fields):return b"\x0a\x0b\x01"+b"".join(s(k)+v for k,v in fields)+b"\x01"
def fixture():
    data=HEADER+s("objSG")+obj([
        ("m_strVersion",text("v1.0")),
        ("m_vKnownRecipes",vec_int([1])),
        ("m_objPlayer",obj([("vCurrentStates",vec_obj([obj([("m_nID",integer(3))])])),
                            ("m_vItems",vec_obj([obj([("strID",text("8.1"))])]))])),
        ("m_vVisibleHexes",vec_obj([])),
        ("m_vCreatures",vec_obj([])),
        ("m_vEncounterTriggersRemaining",vec_int([0])),
        ("m_vEventQueue",vec_int([0]))
    ])+b"\x00"
    return b"\x00\xbf"+len(data).to_bytes(4,"big")+data
def catalogs():
    def cat(item,recipe,n):
        return {"items":[["ExampleMod","part",item,"example object","synthetic only"]],
                "recipes":[["ExampleMod",1,recipe,"example recipe"]],
                "catalogs":{"m_aConditions":{"definitions":{str(n):"example status"},"owners":{"ExampleMod":{"1":n}}},
                            "m_aEncounters":{"definitions":{"1":"example event"},"owners":{}},
                            "m_aEncounterTriggers":{"definitions":{"1":"example trigger"},"owners":{}},
                            "m_aCreatures":{"definitions":{},"owners":{}},
                            "m_aAttackModes":{"definitions":{},"owners":{}},
                            "m_aHexTypes":{"definitions":{},"owners":{}},
                            "m_dictFactions":{"definitions":{},"owners":{}}}}
    return cat("8.1",1,3),cat("8.2",2,4)
def evidence(oh,nh):
    return {"format":"NEO_SAVE_PORT_REVIEW_V1","source_schema":"NSE747","target_schema":"NSE748",
            "source_catalog_sha256":oh,"target_catalog_sha256":nh,
            "source_load_order_verified":True,"target_load_order_verified":True,"map_identity_verified":True,
            "source_getmods_sha256":"1"*64,"target_getmods_sha256":"2"*64,"source_map_rows_sha256":"3"*64,"target_map_rows_sha256":"3"*64}
def write_json(path,obj):
    path.write_text(json.dumps(obj,indent=2),encoding="utf8")
    return sha(path.read_bytes())
class Tests(unittest.TestCase):
    def test_synthetic_migration_and_exact_chain(self):
        raw=fixture();old,new=catalogs()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);source=p/"source.sol";source.write_bytes(raw)
            oh=write_json(p/"old.json",old);nh=write_json(p/"new.json",new)
            ev=evidence(oh,nh);eh=write_json(p/"review.json",ev)
            registry={"format":"NEO_SAVE_CHAIN_V1","current":"example-new","profiles":[
                {"id":"example-old","sequence":1,"base_version":"v1.0","nse_version":"7.4.7","catalog":"old.json","catalog_sha256":oh,"getmods_sha256":"1"*64,"known_save_sha256":[sha(raw)]},
                {"id":"example-new","sequence":2,"base_version":"v1.0","nse_version":"7.4.8","catalog":"new.json","catalog_sha256":nh,"getmods_sha256":"2"*64}],
                "edges":[{"from":"example-old","to":"example-new","adapter":"reviewed-747-748-v1","evidence":"review.json","evidence_sha256":eh}]}
            write_json(p/"registry.json",registry)
            reg=Registry(p/"registry.json")
            self.assertEqual(reg.identify(raw),("example-old","v1.0"))
            out,reports=execute_route(raw,get_route(reg.edges,"example-old","example-new"),reg.migrate_step)
            parsed=Save(out)
            self.assertEqual(parsed.recipes[3],(2,))
            self.assertEqual([x[-1]for x in parsed.numbers],[4])
            self.assertEqual([v for _,_,v,_,f in parsed.tokens if f=="strID"],["8.2"])
            self.assertEqual(sum(x[-1]for x in reports[0]["report"]["changed"]),3)
            self.assertTrue(reports[0]["report"]["unrelated_bytes_verified"])
            proc=subprocess.run([sys.executable,str(Path(__file__).parents[1]/"neo_save_chain.py"),"--registry",str(p/"registry.json"),"--source",str(source),"--output",str(p/"output.sol")],capture_output=True,text=True)
            self.assertEqual(proc.returncode,0,proc.stderr);self.assertEqual((p/"output.sol").read_bytes(),out);self.assertEqual(source.read_bytes(),raw)
            proc=subprocess.run([sys.executable,str(Path(__file__).parents[1]/"neo_save_inspect.py"),str(source)],capture_output=True,text=True)
            self.assertEqual(proc.returncode,0,proc.stderr);self.assertEqual(json.loads(proc.stdout)["nse_profile"],"unknown")
    def test_ambiguous_and_malformed_refusal(self):
        old,new=catalogs();new["items"].append(["ExampleMod","part","8.3","example object","synthetic only"])
        ev=evidence("a"*64,"b"*64)
        out,r=migrate(fixture(),old,new,ev,"a"*64,"b"*64)
        self.assertIsNone(out);self.assertTrue(r["unresolved"])
        with self.assertRaises(ValueError):Save(b"bad")
        with self.assertRaises(ValueError):Save(fixture()[:-1])
    def test_multiple_hops_and_failure(self):
        edges=[{"from":"a","to":"b"},{"from":"b","to":"c"}]
        def adapter(e,raw):
            out=raw+e["to"].encode();return out,{"source_sha256":sha(raw),"target_sha256":sha(out),"unrelated_bytes_verified":True}
        route=get_route(edges,"a","c")
        out,reports=execute_route(b"a",route,adapter)
        self.assertEqual(out,b"abc")
        with self.assertRaises(ValueError):get_route(edges+[{"from":"a","to":"c"}],"a","c")
        with self.assertRaises(ValueError):get_route(edges,"c","a")
        def fail(e,raw):return None,{"source_sha256":sha(raw)}
        out,reports=execute_route(b"a",route,fail)
        self.assertIsNone(out);self.assertEqual(len(reports),1)
    def test_ticket_opt_in_and_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"getmods.php"
            p.write_text("nRows=3\n&strModName0=0&strModURL0=Mods/ExampleA\n&strModName1=0&strModURL1=Mods/ExampleB\n&strModName2=Other&strModURL2=C:/Users/SECRET/private\n",encoding="utf8")
            registration=safe_registration(p)
            self.assertEqual([r["namespace"]for r in registration],["0","0","Other"])
            self.assertEqual(registration[2]["mod_folder"],"[folder redacted]")
            info={"code":"migration-refused","source_profile":"a","steps":[{"report":{"unresolved":[["items","SECRET","8.1","SECRET",2]]}}]}
            full=ticket(info,{"a":{"nse_version":"7.4.7","catalog_sha256":"a"*64}},registration,set())
            self.assertNotIn("ExampleA",full);self.assertNotIn("8.1",full)
            approved=ticket(info,{"a":{"nse_version":"7.4.7","catalog_sha256":"a"*64}},registration,{"mods","versions","unresolved"})
            self.assertNotIn("SECRET",approved);self.assertIn("ExampleA",approved);self.assertIn("8.1",approved)
            with patch("neo_save_ticket.subprocess.run")as gh:
                gh.return_value.returncode=0;gh.return_value.stdout="https://github.com/SeirVed/NeoSavePort/issues/1\n"
                self.assertTrue(submit(approved).endswith("/1"))
                self.assertEqual(gh.call_args.kwargs["input"],approved)
if __name__=="__main__":unittest.main()

