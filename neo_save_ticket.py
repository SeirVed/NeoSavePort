"""Opt-in redacted public issue preview for NeoSavePort (no save uploads)."""
import hashlib, json, re, subprocess
from pathlib import Path
from urllib.parse import parse_qsl

REPO="SeirVed/NeoSavePort"   # eventual public repository; not created by this tool
TITLE="NeoSavePort compatibility report"
CODES={"invalid-input","unknown-source-profile","no-reviewed-route","migration-refused","registration-mismatch"}
OPTIONS={
    "mods":"Mod registration names and order (relative mod folders)",
    "versions":"Base/NSE versions and reviewed catalog fingerprints",
    "unresolved":"Unresolved numeric item, recipe, condition and encounter IDs"
}
SAFE_LABEL=re.compile(r"[A-Za-z0-9_. ()-]{1,100}\Z")
SAFE_VERSION=re.compile(r"(?:v?\d+(?:\.\d+){1,3})(?: \d{1,2}/\d{1,2}/\d{4})?\Z")
SAFE_HASH=re.compile(r"[a-f0-9]{64}\Z")
SAFE_ID=re.compile(r"\d+(?:\.\d+)?\Z")
TABLES={"items","recipes","m_aConditions","m_aCreatures","m_aEncounters","m_aEncounterTriggers"}

def safe_registration(path):
    """Preserve duplicates and order. Only share relative Mods/ folder labels."""
    if path is None:return []
    raw=Path(path).read_bytes()
    if len(raw)>100_000: return []
    values={}
    for key,val in parse_qsl(raw.decode("utf-8-sig").replace("\r","").replace("\n",""),keep_blank_values=True):
        if key in values: raise ValueError("duplicate indexed registration field")
        values[key]=val
    indices=sorted(int(m.group(1)) for k in values if (m:=re.fullmatch(r"strModName(\d+)",k)))
    result=[]
    for i in indices[:250]:
        ns=values[f"strModName{i}"]
        path=values.get(f"strModURL{i}","").replace("\\","/")
        parts=path.split("/")
        # No absolute paths, arbitrary URI, traversal, or a machine/user directory.
        folder=path if len(parts)>=2 and parts[0].casefold()=="mods" and all(p not in (".","..") and SAFE_LABEL.fullmatch(p) for p in parts) else "[folder redacted]"
        result.append({"index":i,"namespace":ns if SAFE_LABEL.fullmatch(ns) else "[redacted]","mod_folder":folder})
    return result

def ticket(info,profiles,registration,selected):
    result={"tool":"NeoSavePort chain V1","category":info.get("code") if info.get("code") in CODES else "migration-refused"}
    if "mods" in selected:
        result["mod_registration"]=registration
    if "versions" in selected:
        result["profiles"]={}
        for role in ("source","target"):
            p=profiles.get(info.get(role+"_profile"),{})
            values={}
            for k in ("base_version","nse_version"):
                v=p.get(k) or (info.get("base_version") if k=="base_version" and role=="source" else None)
                if isinstance(v,str) and (SAFE_VERSION.fullmatch(v) or v=="vanilla"): values[k]=v
            for k in ("catalog_sha256","getmods_sha256"):
                v=p.get(k)
                if isinstance(v,str) and SAFE_HASH.fullmatch(v): values[k]=v
            result["profiles"][role]=values
    if "unresolved" in selected:
        rows=[]
        for step in info.get("steps",[]):
            for row in step.get("report",{}).get("unresolved",[]):
                if len(row)==5:
                    table,_,value,_,count=row
                    if table in TABLES and isinstance(value,str) and SAFE_ID.fullmatch(value) and type(count) is int and count>0:
                        rows.append({"domain":table,"runtime_id":value,"count":count})
        result["unresolved"]=rows[:100]
        if len(rows)>100:result["additional_unresolved_rows"]=len(rows)-100
    return "Compatibility report (player opted in; no game save attached).\n\n"+json.dumps(result,indent=2,ensure_ascii=True)+"\n"

def submit(body):
    """Called ONLY after the player explicitly approves the displayed body."""
    proc=subprocess.run(["gh","issue","create","--repo",REPO,"--title",TITLE,"--body-file","-"],
                        input=body,text=True,encoding="utf-8",capture_output=True,timeout=60)
    if proc.returncode: raise RuntimeError("GitHub issue not confirmed. Check repository availability and gh authentication.")
    url=proc.stdout.strip()
    if not re.fullmatch(r"https://github\.com/SeirVed/NeoSavePort/issues/\d+",url,re.I):
        raise RuntimeError("Submission outcome uncertain; check the repository before retrying.")
    return url

def show_ticket(info,profiles,registration_path):
    import tkinter as tk
    from tkinter import ttk, messagebox
    try: registration=safe_registration(registration_path)
    except (OSError,ValueError,UnicodeError):registration=[]
    root=tk.Tk()
    root.title("NeoSavePort - Compatibility report")
    root.geometry("780x610")
    ttk.Label(root,text="Optional public GitHub report. Select what you consent to share.",wraplength=740).pack(anchor="w",padx=12,pady=8)
    ttk.Label(root,text="Your save, save hash, account details, full file paths and credentials are never attached. Custom mod labels may reveal your mod choices.",wraplength=740).pack(anchor="w",padx=12)
    vars={key:tk.BooleanVar(value=False) for key in OPTIONS}
    box=tk.Text(root,wrap="word",height=20)
    def selected():return {k for k,v in vars.items() if v.get()}
    def render():
        body=ticket(info,profiles,registration,selected())
        box.configure(state="normal");box.delete("1.0","end");box.insert("1.0",body);box.configure(state="disabled")
        return body
    for key,label in OPTIONS.items():
        ttk.Checkbutton(root,text=label,variable=vars[key],command=render).pack(anchor="w",padx=12)
    box.pack(fill="both",expand=True,padx=12,pady=8)
    render()
    bar=ttk.Frame(root);bar.pack(fill="x",padx=12,pady=10)
    def copy():
        root.clipboard_clear();root.clipboard_append(render());root.update()
    def send():
        body=render()
        if not messagebox.askyesno("Public issue","Post exactly this preview to github.com/"+REPO+"? Your GitHub account will be visible as the issue author."):
            return
        try: url=submit(body)
        except (OSError,RuntimeError,subprocess.TimeoutExpired) as e:
            messagebox.showerror("No confirmed issue",str(e));return
        messagebox.showinfo("Posted",url);root.destroy()
    ttk.Button(bar,text="Close without sharing",command=root.destroy).pack(side="left")
    ttk.Button(bar,text="Copy preview",command=copy).pack(side="right")
    ttk.Button(bar,text="Submit public issue",command=send).pack(side="right",padx=10)
    root.mainloop()



