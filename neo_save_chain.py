"""NeoSavePort: reviewed profile registry and in-memory migration chain."""
import argparse, json, re, sys
from collections import defaultdict
from pathlib import Path
from neo_save_port import load_json, sha, migrate, exclusive
from amf_spans import Save, require

FORMAT = "NEO_SAVE_CHAIN_V1"
HEX = re.compile(r"[a-f0-9]{64}\Z")
PROFILE = re.compile(r"[A-Za-z0-9._-]{1,100}\Z")

def digest(value):
    require(isinstance(value, str) and HEX.fullmatch(value), "invalid digest")
    return value

def version_hint(raw):
    save = Save(raw)
    hints = {v for _, _, v, _, field in save.tokens if field == "m_strVersion"}
    require(len(hints) == 1, "missing or inconsistent base-engine version")
    return next(iter(hints))

def get_route(edges, source, target):
    """Require exactly one vetted route; reject cycles/ambiguous paths."""
    adjacency = defaultdict(list)
    for edge in edges:
        adjacency[edge["from"]].append(edge)
    paths = []
    def visit(node, seen, route):
        if node == target:
            paths.append(route)
            return
        for edge in adjacency[node]:
            require(edge["to"] not in seen, "cyclic migration registry")
            visit(edge["to"], seen | {edge["to"]}, route + [edge])
            if len(paths) > 1:
                return
    visit(source, {source}, [])
    require(len(paths) == 1, "no reviewed migration path" if not paths else "ambiguous migration path")
    return paths[0]

def execute_route(raw, route, adapter):
    reports = []
    for edge in route:
        before = sha(raw)
        result, report = adapter(edge, raw)
        require(report["source_sha256"] == before, "step input hash mismatch")
        reports.append({"from":edge["from"], "to":edge["to"], "report":report})
        if result is None:
            return None, reports
        require(report.get("target_sha256") == sha(result) and report.get("unrelated_bytes_verified") is True,
                "step output not verified")
        raw = result
    return raw, reports

class Registry:
    def __init__(self, path):
        self.path = path.resolve(strict=True)
        self.data, _ = load_json(self.path)
        require(self.data["format"] == FORMAT, "unknown registry format")
        self.profiles = {}
        self.hashes = defaultdict(set)
        for p in self.data["profiles"]:
            ident = p["id"]
            require(PROFILE.fullmatch(ident) and ident not in self.profiles, "duplicate/invalid profile ID")
            digest(p["catalog_sha256"]); digest(p["getmods_sha256"])
            self.profiles[ident] = p
            for h in p.get("known_save_sha256", []):
                self.hashes[digest(h)].add(ident)
        self.current = self.data["current"]
        require(self.current in self.profiles, "current profile not registered")
        self.edges = self.data["edges"]
        pairs = set()
        for e in self.edges:
            pair = (e["from"], e["to"])
            require(pair[0] in self.profiles and pair[1] in self.profiles and pair[0] != pair[1] and pair not in pairs,
                    "invalid/duplicate migration edge")
            pairs.add(pair)
            require(self.profiles[pair[0]]["sequence"] < self.profiles[pair[1]]["sequence"],
                    "migration edge must advance the reviewed sequence")
    def file(self, name):
        return (self.path.parent / name).resolve(strict=True)
    def catalog(self, ident):
        profile = self.profiles[ident]
        catalog, h = load_json(self.file(profile["catalog"]))
        require(h == profile["catalog_sha256"], "registry catalog digest mismatch")
        return catalog, h
    def identify(self, raw, binding=None):
        h = sha(raw); hint = version_hint(raw); candidates = set(self.hashes[h])
        if binding is not None:
            require(binding["format"] == "NEO_SAVE_SOURCE_BINDING_V1" and binding["save_sha256"] == h,
                    "source binding does not match save")
            ident = binding["profile_id"]; p = self.profiles[ident]
            require(binding["catalog_sha256"] == p["catalog_sha256"] and binding["getmods_sha256"] == p["getmods_sha256"],
                    "source binding does not match reviewed catalog/load order")
            require(not candidates or candidates == {ident}, "source binding conflicts with known save")
            candidates.add(ident)
        require(len(candidates) <= 1, "ambiguous save fingerprint")
        if not candidates:
            return None, hint
        ident = next(iter(candidates))
        require(hint == self.profiles[ident]["base_version"], "base-version mismatch")
        self.catalog(ident)
        return ident, hint
    def verify_registration(self, ident, path):
        if path is not None:
            require(sha(path.read_bytes()) == self.profiles[ident]["getmods_sha256"],
                    "ordered registration differs from reviewed profile")

    def migrate_step(self, edge, raw):
        # Future transitions may need a different schema reader, not merely new numbers.

        src, dst = self.profiles[edge["from"]], self.profiles[edge["to"]]

        old, oh = self.catalog(edge["from"]); new, nh = self.catalog(edge["to"])
        ev, eh = load_json(self.file(edge["evidence"]))
        require(eh == digest(edge["evidence_sha256"]), "review evidence digest mismatch")
        require(ev["source_getmods_sha256"] == src["getmods_sha256"] and ev["target_getmods_sha256"] == dst["getmods_sha256"],
                "step load order does not match reviewed profile")
        if edge["adapter"] in ("reviewed-vanilla-initial-748-v1","reviewed-vanilla-early-748-v1"):
            require(src["nse_version"]=="vanilla" and dst["nse_version"]=="7.4.8","adapter version mismatch")
            from neo_vanilla_port import migrate_vanilla
            source_map,_=load_json(self.file(edge["source_map"]))
            target_map,_=load_json(self.file(edge["target_map"]))
            result,report=migrate_vanilla(raw,old,new,ev,oh,nh,source_map,target_map,self.file(edge["source_baseline"]).read_bytes(),self.file(edge["target_baseline"]).read_bytes(),self.file(edge["weather_baseline"]).read_bytes() if edge.get("weather_baseline") else None)
        else:
            require(edge["adapter"]=="reviewed-747-748-v1" and src["nse_version"]=="7.4.7" and dst["nse_version"]=="7.4.8","unknown adapter/version mismatch")
            require(ev["source_schema"]=="NSE747" and ev["target_schema"]=="NSE748","step schema mismatch")
            result,report=migrate(raw,old,new,ev,oh,nh)
        if result is not None:
            require(version_hint(result) == dst["base_version"], "target base engine mismatch")
        return result, report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry", type=Path, default=Path(__file__).with_name("local-reviewed-chain.json"))
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--binding", type=Path, help="trusted snapshot/explicitly reviewed source binding, not inferred from version")
    p.add_argument("--target", default="current")
    p.add_argument("--report", type=Path)
    p.add_argument("--ticket-ui", action="store_true", help="review privacy checkboxes if migration is refused")
    p.add_argument("--getmods", type=Path, help="optional registration for ticket preview; does not establish save identity")
    p.add_argument("--source-getmods", type=Path, help="optional actual old registration to compare against reviewed source")
    p.add_argument("--target-getmods", type=Path, help="optional actual new registration to compare against reviewed target")
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--output", type=Path)
    a=p.parse_args(argv)
    info={"status":"refused", "code":"invalid-input", "source_profile":None, "target_profile":None, "steps":[]}
    registry=None
    try:
        source=a.source.resolve(strict=True)
        require("sharedobjects" not in str(source).lower(), "use an immutable backup outside live slot")
        for dest in (a.report,a.output):
            if dest:
                resolved=dest.resolve()
                require(resolved!=source and not resolved.exists() and "sharedobjects" not in str(resolved).lower(),
                        "refusing source, existing, or live output")
        if a.output and a.report:
            require(a.output.resolve()!=a.report.resolve(), "output/report collision")
        raw=source.read_bytes()
        registry=Registry(a.registry)
        info["code"]="unknown-source-profile"
        binding=load_json(a.binding)[0] if a.binding else None
        ident,hint=registry.identify(raw,binding)
        info["base_version"]=hint
        info["source_profile"]=ident
        if ident is not None:
            info["source_nse_version"]=registry.profiles[ident]["nse_version"]
        target=registry.current if a.target=="current" else a.target
        require(target in registry.profiles, "unknown target profile")
        info["target_profile"]=target
        info["target_nse_version"]=registry.profiles[target]["nse_version"]
        require(ident is not None, "NSE version unknown; exact old catalog or trusted snapshot binding required")
        info["code"]="registration-mismatch"
        if a.source_getmods:
            info["registration_role"]="source"
            registry.verify_registration(ident,a.source_getmods)
        if a.target_getmods:
            info["registration_role"]="target"
            registry.verify_registration(target,a.target_getmods)
        info.pop("registration_role",None)
        info["code"]="no-reviewed-route"
        try:
            route=get_route(registry.edges,ident,target)
        except ValueError:
            if a.inspect:
                info.update(status="identified",code="no-reviewed-route",route=None)
                print(json.dumps(info,indent=2));return 0
            raise
        info["route"]=[ident]+[e["to"] for e in route]
        if a.inspect:
            info.update(status="identified",code="identified")
            print(json.dumps(info,indent=2)); return 0
        info["code"]="migration-refused"
        result,reports=execute_route(raw,route,registry.migrate_step)
        info["steps"]=reports
        require(result is not None, "unresolved references; no output created")
        require(source.read_bytes()==raw, "source changed during migration")
        info.update(status="ready",code="ready",target_sha256=sha(result),
                    changes=sum(sum(x[-1] for x in s["report"]["changed"]) for s in reports))
        if a.report: exclusive(a.report,json.dumps(info,indent=2).encode("utf8"))
        if a.output: exclusive(a.output,result)
        print(json.dumps({k:v for k,v in info.items() if k!="steps"},indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, UnicodeError, OverflowError, RecursionError) as err:
        print("REFUSED: "+str(err), file=sys.stderr)
        if a.ticket_ui:
            # Do not include arbitrary exception text, source path, or raw save.
            from neo_save_ticket import show_ticket
            profiles=registry.profiles if registry else {}
            registration=(a.getmods or (a.target_getmods if info.get("registration_role")=="target" else a.source_getmods) or a.target_getmods)
            show_ticket(info, profiles, registration)
        return 2

if __name__=="__main__":
    sys.exit(main())





