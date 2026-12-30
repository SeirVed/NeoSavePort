"""NeoSavePort Windows tester GUI for reviewed stock configurations."""
from pathlib import Path
import json,sys,tkinter as tk
from tkinter import ttk,filedialog,messagebox
from neo_stock_profiles import recognize,load_profiles,stable
from neo_stock_migrate import convert,bundle_path
from neo_save_ticket import show_ticket

LABELS={"vanilla":"Stock vanilla 1.15","stock747":"Stock NSE 7.4.7","stock748":"Stock NSE 7.4.8"}
class App:
    def __init__(self,root):
        self.root=root;self.bundle=load_profiles(bundle_path())
        root.title("NeoSavePort 0.2.0 — Stock beta");root.geometry("790x615");root.minsize(690,540)
        frame=ttk.Frame(root,padding=16);frame.pack(fill="both",expand=True);frame.columnconfigure(0,weight=1)
        ttk.Label(frame,text="NeoSavePort",font=("Segoe UI",17,"bold")).grid(row=0,column=0,sticky="w")
        ttk.Label(frame,text="Stock vanilla / NSE 7.4.7 → stock NSE 7.4.8. Offline copy only. Back up first.",wraplength=735).grid(row=1,column=0,sticky="w",pady=(2,12))
        self.source=tk.StringVar();self.target=tk.StringVar();self.save=tk.StringVar()
        self.source_status=tk.StringVar(value="Old installation optional if it was already replaced.")
        self.target_status=tk.StringVar(value="Select the installed target 7.4.8 game.")
        def install_row(row,label,var,status):
            ttk.Label(frame,text=label).grid(row=row,column=0,sticky="w")
            line=ttk.Frame(frame);line.grid(row=row+1,column=0,sticky="ew");line.columnconfigure(0,weight=1)
            ttk.Entry(line,textvariable=var).grid(row=0,column=0,sticky="ew")
            ttk.Button(line,text="Folder…",command=lambda:self.select_install(var,status,True)).grid(row=0,column=1,padx=3)
            ttk.Button(line,text="EXE…",command=lambda:self.select_install(var,status,False)).grid(row=0,column=2,padx=3)
            ttk.Button(line,text="Detect",command=lambda:self.detect(var,status)).grid(row=0,column=3,padx=3)
            ttk.Label(frame,textvariable=status,wraplength=730).grid(row=row+2,column=0,sticky="w",pady=(2,8))
        install_row(2,"1. Original installation (if available)",self.source,self.source_status)
        self.fallback=tk.StringVar(value="Select only if original folder is unavailable")
        line=ttk.Frame(frame);line.grid(row=5,column=0,sticky="ew",pady=(0,8))
        ttk.Label(line,text="Old install unavailable:").pack(side="left")
        ttk.Combobox(line,state="readonly",width=44,textvariable=self.fallback,values=("Select only if original folder is unavailable",LABELS["vanilla"],LABELS["stock747"])).pack(side="left",padx=8)
        install_row(6,"2. New installation (reviewed stock 7.4.8 required)",self.target,self.target_status)
        ttk.Label(frame,text="3. Original save backup (not the live Flash slot)").grid(row=9,column=0,sticky="w")
        row=ttk.Frame(frame);row.grid(row=10,column=0,sticky="ew");row.columnconfigure(0,weight=1)
        ttk.Entry(row,textvariable=self.save).grid(row=0,column=0,sticky="ew")
        ttk.Button(row,text="Browse…",command=self.select_save).grid(row=0,column=1,padx=3)
        self.attest=tk.BooleanVar(value=False)
        ttk.Checkbutton(frame,variable=self.attest,text="I confirm this backup was made in the original stock version selected above.").grid(row=11,column=0,sticky="w",pady=8)
        self.status=tk.StringVar(value="Vanilla beta: only reviewed early-game state (no NPC/faction or non-default combat state). Unsupported files are refused rather than guessed.")
        ttk.Label(frame,textvariable=self.status,wraplength=735,justify="left").grid(row=12,column=0,sticky="ew",pady=8)
        self.log=tk.Text(frame,height=7,wrap="word",state="disabled",font=("Consolas",9));self.log.grid(row=13,column=0,sticky="nsew")
        frame.rowconfigure(13,weight=1)
        buttons=ttk.Frame(frame);buttons.grid(row=14,column=0,sticky="ew",pady=12)
        ttk.Button(buttons,text="Preview (no writes)",command=lambda:self.go(False)).pack(side="left")
        ttk.Button(buttons,text="Convert Backup Copy…",command=lambda:self.go(True)).pack(side="left",padx=8)
        self.ticket=ttk.Button(buttons,text="Compatibility Report…",command=self.report,state="disabled");self.ticket.pack(side="right")
        self.last_error=None
    def select_install(self,var,status,isdir):
        choice=filedialog.askdirectory(title="Select game folder") if isdir else filedialog.askopenfilename(title="Select game EXE",filetypes=[("Windows executable","*.exe")])
        if choice:var.set(choice);self.detect(var,status)
    def detect(self,var,status):
        try:
            self.root.config(cursor="watch");self.root.update_idletasks()
            result=recognize(var.get(),self.bundle)
            status.set(LABELS[result["profile"]]+" — verified engine and XML files" if result["profile"] else result["reason"]+" (not supported)")
        except (OSError,ValueError,KeyError) as e:status.set("Not verified: "+str(e))
        finally:self.root.config(cursor="")
    def select_save(self):
        choice=filedialog.askopenfilename(title="Select save backup",filetypes=[("Flash save","*.sol"),("All files","*.*")])
        if choice:self.save.set(choice)
    def write_log(self,value):
        self.log.configure(state="normal");self.log.delete("1.0","end");self.log.insert("1.0",value);self.log.configure(state="disabled")
    def go(self,write):
        self.last_error=None;self.ticket.configure(state="disabled")
        try:
            if not self.attest.get():raise ValueError("Confirm the save's original stock version.")
            source=Path(self.save.get())
            profile=next((k for k,v in LABELS.items()if v==self.fallback.get()),None) if not self.source.get() else None
            dest=None
            if write:
                dest=filedialog.asksaveasfilename(title="Write a separate migrated copy",defaultextension=".sol",
                    initialdir=str(source.parent),initialfile=source.stem+"-NSE748.sol",filetypes=[("Flash save","*.sol")])
                if not dest:return
            self.status.set("Checking installation and all saved references…");self.root.config(cursor="watch");self.root.update_idletasks()
            result,report=convert(source,self.source.get() or None,self.target.get(),profile,self.attest.get(),
                dest,Path(dest+".migration.json")if dest else None,self.bundle)
            if result is None:
                self.last_error=report;self.ticket.configure(state="normal")
                self.status.set("Migration refused. Some IDs have no reviewed mapping; no save copy was written.")
                self.write_log(json.dumps({"unresolved":report["unresolved"][:50]},indent=2));return
            self.status.set(("Wrote separate migrated copy: "+dest)if write else "Preview passed. No save written.")
            self.write_log(json.dumps({"source":LABELS[report["source_profile"]],"target":LABELS[report["target_profile"]],
                "verified old installation":report["source_installation_verified"],"changes":report["changed"],"terrain":report["terrain_changes"],"note":report.get("note","Original save and unrelated bytes preserved.")},indent=2))
        except (OSError,ValueError,KeyError,IndexError,TypeError) as e:
            self.status.set("Refused: "+str(e));self.last_error={"code":"migration-refused","source_profile":None,"target_profile":"stock748"};self.ticket.configure(state="normal")
        finally:self.root.config(cursor="")
    def report(self):
        if not self.last_error:return
        info=dict(self.last_error);p={}
        for key,v in self.bundle["installations"].items():p[key]={"nse_version":{"vanilla":"vanilla","stock747":"7.4.7","stock748":"7.4.8"}[key],"catalog_sha256":self.bundle["catalog_sha256"][key],"getmods_sha256":stable(v["registration"])}
        selection=self.source.get() or self.target.get()
        reg=Path(selection)
        if reg.is_file():reg=reg.parent
        show_ticket(info,p,reg/"getmods.php")
def main():
    root=tk.Tk()
    if len(sys.argv) in (3,7) and sys.argv[1]=="--self-test":
        root.withdraw()
        app=App(root)
        proof={"ok":True,"profiles":list(app.bundle["installations"]),"tk":tk.TkVersion}
        if len(sys.argv)==7:
            result,report=convert(sys.argv[3],sys.argv[4],sys.argv[5],attest=True,destination=sys.argv[6],bundle=app.bundle)
            proof["ok"]=result is not None
            proof["migration"]=report
        Path(sys.argv[2]).write_text(json.dumps(proof,indent=2),encoding="utf8")
        root.destroy();return
    App(root);root.mainloop()
if __name__=="__main__":main()


