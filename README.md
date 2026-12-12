# AI 助理網站整合入口

- index.html 讀取 sites.json 顯示；manual_sites.json 放人工補齊的中文名／分類／簡介／Cloudflare 等託管站。
- 更新：`python3 sync_sites.py`（無變更印 NO_CHANGES）；`--deploy` 有變更時 commit+push 到 GBNETWORK168/all-sites。
- 需用 GBNETWORK168 的 gh 設定：GH_CONFIG_DIR=/home/box/.config/gh-gbn（腳本預設）。
- 敏感站（客戶資料、名單、帳本、報表）以 manual_sites.json 的 exclude_* 排除，不公開列出。
