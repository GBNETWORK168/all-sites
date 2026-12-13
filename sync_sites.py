#!/usr/bin/env python3
"""AI 助理網站整合入口 - 自動同步腳本

用法:
  python3 sync_sites.py              # 掃描並更新 sites.json（有變更才寫檔）
  python3 sync_sites.py --deploy     # 有變更時自動 git add/commit/push 到 GBNETWORK168/all-sites
  python3 sync_sites.py --baseline   # 首次建檔：既有非 GitHub 站不標記「新收錄」
  python3 sync_sites.py --dry-run    # 只列出變更，不寫檔
無任何變更時印出 NO_CHANGES。
"""
import json, os, re, subprocess, sys, time, datetime, urllib.request, urllib.error, concurrent.futures as cf

HERE = os.path.dirname(os.path.abspath(__file__))
SITES = os.path.join(HERE, "sites.json")
MANUAL = os.path.join(HERE, "manual_sites.json")
GH_CONFIG_DIR = os.environ.get("GH_CONFIG_DIR", "/home/box/.config/gh-gbn")  # GBNETWORK168 登入
GH_ACCOUNTS = ["GBNETWORK168", "dashin-team", "S193YT"]  # 第一個為主帳號；其餘為助理另用過的 GitHub 帳號
SELF_REPO = "all-sites"
DEPLOY_REMOTE = "https://github.com/GBNETWORK168/all-sites.git"
SCAN_ROOT = "/workspace"
SCAN_EXT = (".md", ".sh", ".toml", ".txt", ".json")
SKIP_DIRS = {"node_modules", "site-packages", ".git", "all-sites", "__pycache__", "dist-packages"}
HOST_RE = re.compile(r"https?://[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:pages\.dev|netlify\.app|vercel\.app|surge\.sh)\b")
CJK = re.compile(r"[\u4e00-\u9fff]")
CATEGORIES = ["團隊官網與入口", "報價與商品試算", "投資與基金", "理賠與條款查詢", "保險知識與教學", "團隊活動與管理", "旅遊與生活工具", "其他工具"]
RULES = [
    ("團隊官網與入口", r"入口|官網|願景|portal|hub|首頁"),
    ("理賠與條款查詢", r"理賠|條款|實支|比較|佣金|查詢|權益"),
    ("投資與基金", r"基金|配息|財經|新聞|報報|日報|投資|分紅|房產|房貸|稅"),
    ("報價與商品試算", r"報價|試算|quote|計算|保費"),
    ("保險知識與教學", r"教學|教戰|手冊|指南|知識|風險|小教室|guide|傳承|重大傷病|長照|癌|險種"),
    ("團隊活動與管理", r"活動|業績|團隊|CRM|抽獎|抽抽樂|訓練|獎勵|名單|報表"),
    ("旅遊與生活工具", r"旅|翻譯|地圖|逛街|日本|攜帶|出國|travel|map"),
]
UA = {"User-Agent": "Mozilla/5.0 (all-sites-sync)"}

def now_tpe():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))

def roc_version(dt):
    return "版本 %d/%02d/%02d %02d:%02d" % (dt.year - 1911, dt.month, dt.day, dt.hour, dt.minute)

def norm_url(u):
    return u.strip()

def slug(u):
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"^https?://", "", u.lower())).strip("-")

def host_of(u):
    return re.sub(r"^https?://([^/]+).*$", r"\1", u)

def hosting_label(u):
    h = host_of(u)
    if h.endswith(".github.io"): return "GitHub Pages"
    if h.endswith(".pages.dev"): return "Cloudflare Pages"
    if h.endswith(".netlify.app"): return "Netlify"
    if h.endswith(".vercel.app"): return "Vercel"
    if h.endswith(".surge.sh"): return "Surge"
    return "其他"

def probe(u, tries=2):
    last = (0, "", {}, "")
    for i in range(tries):
        try:
            req = urllib.request.Request(u, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                body = r.read(300000).decode("utf-8", "ignore")
                m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
                title = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
                title = title.replace("&amp;", "&")
                md = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', body, re.I)
                return (r.status, title, dict(r.headers), body, md.group(1).strip() if md else "")
        except urllib.error.HTTPError as e:
            last = (e.code, "", dict(e.headers or {}), "", "")
            if e.code in (404, 410, 401, 403): return last
        except Exception as e:
            last = (0, "", {}, "", "")
        time.sleep(1.5)
    return last

def gh_repos(owner):
    env = dict(os.environ, GH_CONFIG_DIR=GH_CONFIG_DIR)
    out = subprocess.run(["gh", "api", "--paginate", "users/%s/repos?per_page=100" % owner], capture_output=True, text=True, env=env)
    if out.returncode != 0:
        print("WARN: gh api 失敗 %s: %s" % (owner, out.stderr.strip()[:120]), file=sys.stderr)
        return None
    txt = out.stdout.strip()
    # --paginate 可能輸出多個 JSON 陣列
    items = []
    dec = json.JSONDecoder(); i = 0
    while i < len(txt):
        obj, j = dec.raw_decode(txt, i); items += obj if isinstance(obj, list) else [obj]
        i = j
        while i < len(txt) and txt[i].isspace(): i += 1
    return items

def classify(*texts):
    t = " ".join(x for x in texts if x)
    for cat, pat in RULES:
        if re.search(pat, t, re.I): return cat
    return "其他工具"

def clean_title(t, fallback):
    t = (t or "").strip()
    t = re.sub(r"[｜|]\s*南恩通訊處.*$", "", t).strip()
    return t[:40] if t else fallback

def local_scan(known_hosts):
    """掃描 /workspace 文字檔裡出現的 Cloudflare/Netlify/Vercel/Surge 網址（淺層、限時）"""
    found = set(); t0 = time.time()
    for root, dirs, files in os.walk(SCAN_ROOT):
        depth = root[len(SCAN_ROOT):].count(os.sep)
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".") and depth < 3]
        for f in files:
            if not f.endswith(SCAN_EXT): continue
            p = os.path.join(root, f)
            try:
                if os.path.getsize(p) > 300000: continue
                with open(p, "r", errors="ignore") as fh: txt = fh.read()
            except Exception: continue
            for m in HOST_RE.findall(txt): found.add(m.rstrip("/").lower())
        if time.time() - t0 > 90: break
    return sorted(h for h in found if host_of(h) not in known_hosts)

def main():
    args = set(sys.argv[1:])
    dry = "--dry-run" in args; baseline = "--baseline" in args
    manual = json.load(open(MANUAL, encoding="utf-8"))
    excl_kw = manual.get("exclude_url_keywords", [])
    excl_title = re.compile(manual.get("exclude_title_regex") or r"(?!x)x")
    man = {norm_url(s["url"]): s for s in manual["sites"]}
    old = {}
    old_doc = {}
    if os.path.exists(SITES):
        old_doc = json.load(open(SITES, encoding="utf-8"))
        old = {s["id"]: s for s in old_doc.get("sites", [])}
    today = now_tpe().strftime("%Y-%m-%d")
    warns = []
    cands = {}  # url -> dict
    # 1) GitHub Pages
    for owner in GH_ACCOUNTS:
        repos = gh_repos(owner)
        if repos is None:
            warns.append("無法列出 %s 的 repos，沿用舊資料" % owner); continue
        for r in repos:
            if r["name"].lower() == SELF_REPO or not r.get("has_pages") or r.get("private") or r.get("archived"): continue
            u = "https://%s.github.io/%s/" % (owner.lower(), r["name"])
            if r["name"].lower() == owner.lower() + ".github.io": u = "https://%s.github.io/" % owner.lower()
            cands[u] = dict(url=u, repo="%s/%s" % (owner, r["name"]), repo_desc=r.get("description") or "",
                            added=(r.get("created_at") or "")[:10], updated=(r.get("pushed_at") or "")[:10], host="GitHub Pages", owner=owner)
    # 2) 手動清單（含 Cloudflare 等託管站、子工具頁）
    for u, s in man.items():
        c = cands.setdefault(u, dict(url=u, host=hosting_label(u), added=None, updated=None))
        c["manual"] = True
    # 3) /workspace 掃描自動發現
    known_hosts = {host_of(u) for u in cands}
    auto_new = [h + "/" for h in local_scan(known_hosts) if not re.match(r"https?://[0-9a-f]{8}\.", h)]  # 略過 Cloudflare 預覽網址
    for u in auto_new:
        cands.setdefault(u, dict(url=u, host=hosting_label(u), added=None, updated=None, discovered=True))
    # 排除敏感
    skipped = []
    for u in list(cands):
        if any(k in u.lower() for k in excl_kw):
            skipped.append(u); del cands[u]
    # 驗證
    urls = list(cands)
    with cf.ThreadPoolExecutor(8) as ex:
        res = dict(zip(urls, ex.map(probe, urls)))
    new_sites = {}; removed = []; ignored = []; kept_unverified = []
    for u, c in cands.items():
        status, title, hdr, body, mdesc = res[u]
        m = man.get(u, {})
        sid = slug(u)
        if status in (404, 410) or (status == 0 or status >= 500):
            if status in (404, 410):
                if sid in old: removed.append(old[sid]["name"] + " " + u)
                continue
            if sid in old:  # 暫時性錯誤：沿用舊資料
                new_sites[sid] = old[sid]; kept_unverified.append(u)
            continue
        needs_login = status in (401, 403) or bool(re.search(r"auth(?:-gate)?\.js|id=[\"']ag-gate|type=[\"']?password", body or "", re.I))
        if c.get("discovered") and not (CJK.search(title or "") and status == 200):
            ignored.append(u + " (" + (title or str(status))[:30] + ")"); continue
        if excl_title.search(title or ""):
            skipped.append(u + " (標題含敏感字)"); continue
        if re.search(r"網站已搬家", title or ""):
            ignored.append(u + " (已搬家)"); continue
        segs = [x.strip() for x in re.split(r"\s*[｜|]\s*", re.sub(r"[｜|]\s*南恩通訊處.*$", "", title or "")) if x.strip()]
        name = m.get("name") or (segs[0][:40] if segs else c.get("repo", u).split("/")[-1])
        rest = "；".join(segs[1:]) if len(segs) > 1 else ""
        desc = m.get("desc") or mdesc or c.get("repo_desc") or rest or name
        cat = m.get("category") or classify(name, desc, c.get("repo", ""))
        o = old.get(sid, {})
        added = m.get("added") or c.get("added") or o.get("added")
        if not added and not baseline: added = today
        updated = c.get("updated")
        if not updated:
            lm = hdr.get("Last-Modified") or hdr.get("last-modified")
            if lm:
                try: updated = datetime.datetime.strptime(lm, "%a, %d %b %Y %H:%M:%S %Z").strftime("%Y-%m-%d")
                except Exception: pass
        updated = updated or o.get("updated")
        new_sites[sid] = dict(id=sid, name=name, url=u, category=cat, desc=desc[:120], host=m.get("host") or c["host"],
                              kind=m.get("kind") or ("獨立站"), parent=m.get("parent", ""), auth=bool(needs_login or m.get("auth")),
                              added=added, updated=updated, repo=c.get("repo", ""), source=("manual" if m else ("github" if c.get("repo") else "scan")))
    # 舊站若被 GitHub 掃描漏列（gh 失敗）則保留
    for sid, s in old.items():
        if sid not in new_sites and any(w for w in warns) and s.get("repo", "").split("/")[0] in [w.split(" ")[1] for w in warns if w.startswith("無法列出")]:
            new_sites[sid] = s
    added_l = [s for sid, s in new_sites.items() if sid not in old]
    gone = [old[sid] for sid in old if sid not in new_sites]
    changed = [s for sid, s in new_sites.items() if sid in old and {k: s.get(k) for k in ("name", "category", "desc", "updated", "auth", "host", "kind", "parent")} != {k: old[sid].get(k) for k in ("name", "category", "desc", "updated", "auth", "host", "kind", "parent")}]
    summary = dict(added=[s["name"] + " " + s["url"] for s in added_l], updated=[s["name"] for s in changed],
                   removed=[s["name"] + " " + s["url"] for s in gone], dead_removed=removed, kept_unverified=kept_unverified,
                   ignored_candidates=ignored, excluded_sensitive=skipped, warnings=warns, total=len(new_sites))
    if not (added_l or changed or gone) and "--force" not in args and os.path.exists(SITES):
        print("NO_CHANGES"); print(json.dumps(dict(total=len(new_sites), ignored_candidates=ignored, excluded_sensitive=skipped, warnings=warns), ensure_ascii=False)); return 0
    ts = now_tpe()
    sites = sorted(new_sites.values(), key=lambda s: (CATEGORIES.index(s["category"]) if s["category"] in CATEGORIES else 99, s["kind"] != "獨立站", s["name"]))
    doc = dict(version=roc_version(ts), last_scan=ts.strftime("%Y-%m-%d %H:%M"), generated_at=ts.isoformat(), count=len(sites), categories=CATEGORIES, sites=sites)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if dry: print("DRY_RUN (未寫檔)"); return 0
    json.dump(doc, open(SITES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("CHANGED -> sites.json 已更新 (%s)" % doc["version"])
    if "--deploy" in args:
        env = dict(os.environ, GH_CONFIG_DIR=GH_CONFIG_DIR)
        def run(cmd): 
            r = subprocess.run(cmd, cwd=HERE, env=env, capture_output=True, text=True); print("$", " ".join(cmd), "->", r.returncode, (r.stdout + r.stderr).strip()[:200]); return r.returncode
        run(["git", "add", "-A"])
        msg = "更新網站清單 %s：+%d ~%d -%d" % (doc["version"], len(added_l), len(changed), len(gone))
        if run(["git", "commit", "-m", msg]) == 0:
            if run(["git", "push", "origin", "main"]) != 0: return 2
            print("DEPLOYED https://gbnetwork168.github.io/all-sites/")
    return 0

if __name__ == "__main__":
    sys.exit(main())
