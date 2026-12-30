import tempfile,sys,unittest,struct,json
from pathlib import Path
from neo_stock_profiles import installation_facts,recognize
from neo_stock_migrate import patch
from test_synthetic import fixture,obj,s,text,integer,vec_int,vec_obj,HEADER
from neo_save_port import sha
from amf_spans import Save

class StockTests(unittest.TestCase):
    def test_detection_and_modified_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"data").mkdir()
            (root/"data"/"example.xml").write_text("<test/>",encoding="utf8")
            (root/"getmods.php").write_text("nRows=0",encoding="utf8")
            movie=b"FWS\x09"+struct.pack("<I",8)
            exe=root/"NEOScavenger.exe"
            exe.write_bytes(b"MZsynthetic"+movie+struct.pack("<II",0xfa123456,len(movie)))
            expected=installation_facts(root);profiles={"installations":{"stock747":expected}}
            self.assertEqual(recognize(exe,profiles)["profile"],"stock747")
            renamed=root/"Renamed.exe";renamed.write_bytes(exe.read_bytes())
            self.assertEqual(recognize(renamed,profiles)["profile"],"stock747")
            (root/"data"/"example.xml").write_text("<changed/>",encoding="utf8")
            result=recognize(root,profiles)
            self.assertIsNone(result["profile"]);self.assertIn("stock747",result["engine_candidates"])
    def test_stock_beta_refuses_unknown_identity(self):
        # Script-owned synthetic SOL structure, no real game content.
        payload=HEADER+s("objSG")+obj([("m_strVersion",text("v1.15 1/6/2017")),
            ("m_aWeather",integer(0)),("m_vKnownRecipes",vec_int([1])),
            ("m_objPlayer",obj([("m_vItems",vec_obj([obj([("strID",text("8.1"))])]))])),
            ("m_vVisibleHexes",vec_obj([])),("m_vCreatures",vec_obj([])),
            ("m_vEncounterTriggersRemaining",vec_int([0])),("m_vEventQueue",vec_int([0]))])+b"\x00"
        raw=b"\x00\xbf"+len(payload).to_bytes(4,"big")+payload
        route={"items":{"8.1":"8.2"},"recipes":{"1":2},"numeric":{"m_aEncounterTriggers":{"1":1},"m_aEncounters":{"1":1}}}
        b={"routes":{"stock747":route}}
        out,report=patch(raw,"stock747",b)
        self.assertTrue(report["unrelated_bytes_verified"]);self.assertEqual(Save(out).recipes[3],(2,))
        route["items"]={}
        out,report=patch(raw,"stock747",b)
        self.assertIsNone(out);self.assertTrue(report["unresolved"])
if __name__=="__main__":unittest.main()

