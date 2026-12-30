"""Local, read-only NeoSavePort diagnostics for an immutable save backup."""
import argparse,json,sys
from pathlib import Path
from collections import Counter
from neo_save_chain import Registry,version_hint
from amf_spans import Save,require
from neo_save_port import sha
from neo_save_ticket import safe_registration,show_ticket

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path,help="backup nsSGv1.sol, outside the live Flash slot")
    p.add_argument("--registry",type=Path)
    p.add_argument("--getmods",type=Path)
    p.add_argument("--ticket-ui",action="store_true",help="open consent-based issue preview if profile is unknown")
    a=p.parse_args(argv)
    try:
        source=a.source.resolve(strict=True)
        require("sharedobjects" not in str(source).lower(),"use an immutable backup, not a live Flash slot")
        raw=source.read_bytes()
        save=Save(raw)
        version=version_hint(raw)
        result={"base_version":version,"nse_profile":"unknown","save_sha256_local_only":sha(raw),
                "known_recipe_count":len(save.recipes[3]),"numeric_reference_counts":dict(Counter(x[2] for x in save.numbers)),
                "item_reference_count":sum(x[4]=="strID" for x in save.tokens),
                "note":"The base-game version is not proof of NSE version or mod load order."}
        registry=None
        if a.registry:
            registry=Registry(a.registry);ident,_=registry.identify(raw)
            if ident:
                result["nse_profile"]=ident;result["nse_version"]=registry.profiles[ident]["nse_version"]
        if a.getmods:
            result["registration"] = safe_registration(a.getmods)
            result["registration_sha256"]=sha(a.getmods.read_bytes())
        print(json.dumps(result,indent=2))
        if a.ticket_ui and result["nse_profile"]=="unknown":
            show_ticket({"code":"unknown-source-profile","base_version":version},registry.profiles if registry else {},a.getmods)
        return 0
    except (OSError,ValueError,KeyError,TypeError,IndexError,UnicodeError) as err:
        print("REFUSED: "+str(err),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())

