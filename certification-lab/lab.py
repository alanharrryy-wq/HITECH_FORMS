import hashlib,json,os,platform,re,stat,subprocess,sys,tempfile,unittest,zipfile
from pathlib import Path
from urllib.request import urlopen
HERE=Path(__file__).resolve().parent
GROUPS="clean_install code_atlas change_assurance mamastrophic mcp_22 hybrid_static_dynamic chromium external_repos scaling identity_integrity tampered_evidence permissions_unknown rollback dependency_locks deterministic_claims".split()
REQUIRED={"README.md","PAYLOAD_MANIFEST.json","install.py","certification/neutral_certify.py","certification/universal_lab.py","reports/SOURCE_PROVENANCE.json"}
def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def digest(s): return isinstance(s,str) and re.fullmatch("[0-9a-f]{64}",s)
def pairs(items):
    d={}
    for k,v in items:
        need(k not in d,"duplicate JSON key");d[k]=v
    return d
def parse(b): return json.loads(b,object_pairs_hook=pairs)
def safe(n):
    need(isinstance(n,str) and n and not n.startswith("/") and "\\" not in n,"unsafe path")
    for p in n.split("/"):
        need(p not in ("",".","..") and not p.endswith((" ",".")) and not re.search(r'[<>:"|?*\x00-\x1f]',p),"unsafe component")
        need(not re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]",p.split(".")[0],re.I),"reserved path")
    return n
def unpack(a,h,size,dest,required):
    need(digest(h) and a.stat().st_size==size and 0<size<2**31 and sha(a)==h,"outer identity mismatch")
    need(not dest.exists(),"destination exists")
    with zipfile.ZipFile(a) as z:
        members={};fold=set();total=0
        need(len(z.infolist())<=100000,"member count")
        for i in z.infolist():
            n=safe(i.filename.rstrip("/") if i.is_dir() else i.filename)
            need(n.casefold() not in fold,"case/duplicate collision");fold.add(n.casefold())
            need(stat.S_IFMT(i.external_attr>>16) in (0,stat.S_IFREG,stat.S_IFDIR) and not i.flag_bits&1,"special or encrypted file")
            if not i.is_dir(): members[n]=i;total+=i.file_size
        need(total<=8*2**30,"expanded limit")
        need(required|{"MANIFEST_SHA256.json"}<=members.keys(),"missing required file")
        need(members["MANIFEST_SHA256.json"].file_size<=32*2**20,"manifest size")
        rows={}
        for e in parse(z.read("MANIFEST_SHA256.json"))["files"]:
            n=safe(e["path"]);need(n not in rows and digest(e["sha256"]) and type(e["bytes"]) is int and e["bytes"]>=0,"invalid manifest");rows[n]=e
        need(set(rows)==set(members)-{"MANIFEST_SHA256.json"},"manifest coverage")
        ff={n.casefold() for n in members}
        for n in members:
            for k in range(1,len(n.split("/"))):
                need("/".join(n.split("/")[:k]).casefold() not in ff,"file parent collision")
        dest.mkdir()
        for n,i in members.items():
            p=dest/n;p.parent.mkdir(parents=True,exist_ok=True)
            with z.open(i) as src,p.open("xb") as dst:
                h=hashlib.sha256();count=0
                while b:=src.read(1024*1024):
                    count+=len(b);need(count<=i.file_size,"overflow");h.update(b);dst.write(b)
            need(count==i.file_size,"length mismatch")
            if n in rows: need(count==rows[n]["bytes"] and h.hexdigest()==rows[n]["sha256"],"member integrity")
    return len(rows)
class Tests(unittest.TestCase):
    def trial(self,extra=None,bad=False,wrong=False):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);a=p/"a.zip";b=b"explicit synthetic fixture"
            with zipfile.ZipFile(a,"w") as z:
                z.writestr("README.md",b)
                if extra:z.writestr(extra,b)
                z.writestr("MANIFEST_SHA256.json",json.dumps({"files":[{"path":"README.md","sha256":"0"*64 if bad else hashlib.sha256(b).hexdigest(),"bytes":len(b)}]}))
            return unpack(a,"0"*64 if wrong else sha(a),a.stat().st_size,p/"out",{"README.md"})
    def test_valid(self): self.assertEqual(self.trial(),1)
    def test_digest(self):
        with self.assertRaises(ValueError): self.trial(wrong=True)
    def test_tamper(self):
        with self.assertRaises(ValueError): self.trial(bad=True)
    def test_traversal(self):
        with self.assertRaises(ValueError): self.trial(extra="../outside")
    def test_drive(self):
        with self.assertRaises(ValueError): self.trial(extra="C:/outside")
    def test_duplicate(self):
        with self.assertRaises(ValueError): self.trial(extra="readme.md")
    def test_unlisted(self):
        with self.assertRaises(ValueError): self.trial(extra="unlisted")
    def test_reserved(self):
        with self.assertRaises(ValueError): self.trial(extra="NUL.txt")
def intake(d,root):
    need(d.get("schema")=="hitech.universal.intake.v1" and d.get("publicReleaseReviewed") is True,"publication review required")
    tag,asset=d["releaseTag"],d["asset"]
    need(all(isinstance(x,str) and re.fullmatch("[A-Za-z0-9._-]+",x) and x not in (".","..") for x in (tag,asset)) and asset.endswith(".zip"),"invalid locator")
    need(digest(d["sha256"]) and type(d["bytes"]) is int and 0<d["bytes"]<2**31,"outer identity")
    need(all(re.fullmatch("[a-f0-9]{40}",d[k]) for k in ("sourceHead","sourceTree")),"source identity")
    a=root/"package.zip"
    with urlopen(f"https://github.com/alanharrryy-wq/HITECH_FORMS/releases/download/{tag}/{asset}",timeout=60) as src,a.open("xb") as out:
        n=0
        while b:=src.read(1024*1024):
            n+=len(b);need(n<=d["bytes"],"download overflow");out.write(b)
    p=root/"payload";count=unpack(a,d["sha256"],d["bytes"],p,REQUIRED)
    provenance=parse((p/"reports/SOURCE_PROVENANCE.json").read_bytes())
    need(provenance.get("currentCanonicalHead")==d["sourceHead"] and provenance.get("currentCanonicalTree")==d["sourceTree"],"provenance mismatch")
    result=root/"RESULT.json"
    env={k:v for k,v in os.environ.items() if k.upper() in ("PATH","SYSTEMROOT","WINDIR","HOME","USERPROFILE","TEMP","TMP","TMPDIR","LOCALAPPDATA","APPDATA","PROGRAMFILES","PROGRAMFILES(X86)","COMSPEC","LANG")}
    env.update(PYTHONUTF8="1",PIP_NO_INPUT="1",GIT_TERMINAL_PROMPT="0")
    subprocess.run([sys.executable,str(p/"certification/universal_lab.py"),"--work-root",str(root/"work"),"--result",str(result),"--platform",os.environ["LAB_RUNNER"]],cwd=p,env=env,timeout=1500,check=True)
    r=parse(result.read_bytes())
    need(r.get("schema")=="hitech.universal.result.v1" and r.get("productionCertified") is False and r.get("platform")==os.environ["LAB_RUNNER"] and all(r.get(k)==d[k] for k in ("sourceHead","sourceTree")),"result identity")
    c=r["checks"];need(set(c)==set(GROUPS),"coverage missing")
    for k,v in c.items():
        need(v.get("status")=="PASS" and type(v.get("executed")) is int and v["executed"]>0 and v.get("evidence"),"unproven group "+k)
        for e in v["evidence"]:
            f=root/"work"/safe(e["path"]);need(f.is_file() and f.resolve().is_relative_to((root/"work").resolve()) and digest(e["sha256"]) and sha(f)==e["sha256"],"evidence mismatch")
    return dict(state="CANONICAL_GROUPS_REPORTED_PASS",manifestMembers=count,packageSha256=d["sha256"],sourceHead=d["sourceHead"],groups={k:v["executed"] for k,v in c.items()})
def main():
    r=dict(state="FAILED",productionCertified=False,independentAi="NOT_CERTIFIED",physicalHardware="NOT_CERTIFIED")
    try:
        arch={"amd64":"x64","x86_64":"x64","aarch64":"arm64","arm64":"arm64"}[platform.machine().lower()]
        need(platform.system()==os.environ["LAB_OS"] and arch==os.environ["LAB_ARCH"],"runner identity mismatch")
        r.update(os=platform.system(),arch=arch,runner=os.environ["LAB_RUNNER"],python=platform.python_version(),node=subprocess.check_output(["node","--version"],text=True).strip(),git=subprocess.check_output(["git","--version"],text=True).strip(),sha=os.getenv("GITHUB_SHA","local"),run=os.getenv("GITHUB_RUN_ID","local"),attempt=os.getenv("GITHUB_RUN_ATTEMPT","local"))
        print("25% | 75% remaining | runner identity",flush=True)
        t=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests));need(t.wasSuccessful(),"receiver fixture failure")
        r["fixtureTests"]=t.testsRun
        print("60% | 40% remaining | receiver fixtures",flush=True)
        d=HERE/"intake.json"
        if d.exists():
            with tempfile.TemporaryDirectory() as tmp:r.update(intake(parse(d.read_bytes()),Path(tmp)))
        else:r.update(state="PASS_RECEIVER_FIXTURES_ONLY",motorCertification="NOT_RUN")
        print("100% | 0% remaining | completed",flush=True)
    except Exception as e:r.update(state="FAILED",error=type(e).__name__+": "+str(e)[:300])
    finally:
        s=json.dumps(r,sort_keys=True);print(s,flush=True)
        if os.getenv("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf8") as f:f.write("## Universal lab\n\n"+s+"\n")
    return int(r["state"]=="FAILED")
if __name__=="__main__":raise SystemExit(main())
