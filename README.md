# 譜面下載器（by Lzchi） / Beatmap Downloader (by Lzchi)

[繁體中文](#繁體中文) | [English](#english)

![AI-Built / Vibe Coding](https://img.shields.io/badge/AI--Built-Vibe%20Coding-111111?style=flat-square)
![Python 3](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20%2B%20Tkinter)-2E7D32?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-555555?style=flat-square)

---

## 繁體中文

> [!IMPORTANT]
> **AI 產品聲明（AI-Built / Vibe Coding Product）**
> 本專案為 **AI 協作／Vibe Coding 開發的 AI 產品**：由非資工背景的開發者（Lzchi）負責產品需求規劃、操作流程與介面設計及實機驗收，程式碼由 AI 生成並經多輪實測迭代完成。使用前請詳閱下方免責聲明並留意自身資料備份。

### 專案定位
這是一款專為 osu! 玩家打造的**本機譜面管理與自動同步工具**（單一 Python 檔案，支援 osu!stable 與 osu!lazer），協助您依自訂條件整理歌單、追蹤喜愛的譜師、檢查本機既有譜面與帳本差異，並透過公開社群鏡像站批次同步與管理本機譜面庫。

### 主要功能亮點
- **純標準函式庫・免安裝套件**：單檔 `osu_map_sync.py`，僅使用 Python 內建標準函式庫與 `tkinter`，無需 `pip install` 任何第三方套件。
- **多組命名設定方案（Preset Manager）**：內建日常追新／近 30 天／歷史全站範本，並可自訂不限數量的命名方案（如 4K 練切鍵、7★+ Mania），與訂閱譜師庫、API 金鑰及資料夾路徑完全解耦。
- **獨立訂閱譜師庫 ＋ 熱門／新人譜師雷達（v3.5.1 強化）**：
  - 獨立存檔於 `subscribed_mappers.txt`（每次寫入自動備份 `.bak`），支援備註、單次勾選與自動去重。
  - 內建「發掘熱門／新人譜師」雷達：支援訂閱人數區間（最低 ~ 最高選填，例 `30~150` 挖掘潛力新秀）與「最新上架／更新」排序、7 天本機持久化快取（`mapper_radar_cache.json`）與略過已訂閱譜師；掃描中可隨時點擊「停止並檢視結果」直接開表勾選匯入或匯出。
- **官方 API v2 ＋ 多鏡像自動備援 ＋ 任務期間防休眠**：
  - 支援 osu! 官方 API v2 唯讀直連（伺服器端篩選、HTTP 429 冷卻重試、暫時性逾時自動重試、每次掃描後「可能剩餘譜面數量分析」）。
  - 內建 5 個社群公開下載鏡像並行測速排序、單站卡死降級切換，以及遇 Cloudflare 403/503 自動切換 Windows 內建 `curl.exe`（HTTP/2）備援通道。
  - Windows 任務期間自動啟用防休眠（`ES_SYSTEM_REQUIRED`，允許螢幕熄滅省電），結束或關閉時自動恢復正常休眠。
- **帳本掃描與瘦身**：針對 `downloaded_ids.txt` 自動去重寫入，並可比對硬碟資料夾執行去重排序、清掉已刪除譜面紀錄或清掉 Songs 冗餘紀錄（操作前自動備份 `.bak`）。
- **低認知負荷介面與完整中英雙語**：極簡白底黑字 2 主分頁 + 工具箱選單，全介面支援繁體中文／English 即時切換與 `[?]` 浮動說明提示。

### 環境需求與啟動步驟
1. **環境需求**：Windows 10/11 與 **Python 3.10 以上**（安裝 Python 時請保持預設勾選 `tcl/tk and IDLE` 與 `Add Python to PATH`）。
2. **取得檔案**：下載本儲存庫並解壓至任一資料夾。
3. **啟動程式**：
   - 雙擊 **`launch_osu_sync.bat`**（使用 `pythonw` 啟動，無背景黑窗）；或
   - 在資料夾終端機執行：`python osu_map_sync.py`

### 申請 osu! 官方 API v2 唯讀金鑰（免帳號密碼）
綁定免費的官方 API v2 唯讀金鑰後，可使用伺服器端精準篩選、剩餘譜面分析、玩家 PP 榜查詢與「發掘熱門譜師」雷達：
1. 登入 osu! 官網，前往 **設定（Account Settings）➔ OAuth** 區塊（`https://osu.ppy.sh/home/account/edit#oauth`）。
2. 點擊 **新增 OAuth 應用程式（New OAuth Application）**：
   - **Application Name**：自訂名稱（例如 `LocalBeatmapSync`）。
   - **Application Callback URLs**：填寫 `http://localhost`（本工具僅使用 `client_credentials` 公開唯讀權限，不會要求您登入帳號密碼）。
3. 建立後取得 **Client ID** 與 **Client Secret**，貼入本程式的「設定與帳本」分頁並點擊「測試官網 API 連線」即可。

> [!CAUTION]
> 請妥善保管您的 `Client Secret`！本程式會將金鑰僅存於您本機的 `osu_map_sync_config.json`，切勿將該檔案上傳至網路或分享給他人。

### Windows 每日自動排程（`--auto`）
可在 Windows「工作排程器（Task Scheduler）」建立每日背景同步任務（程式內「工具箱 ▾ ➔ 每日自動排程說明」可直接一鍵複製指令）：
```bat
pythonw "C:\YourFolder\osu_map_sync.py" --auto
```
執行紀錄會自動寫入同資料夾的 `osu_map_sync.log` 與 `Logs/` 資料夾。

### 鏡像站禮貌使用規範
- 本工具依賴熱心社群維護的免費公開 osu! 鏡像站提供檔案下載。
- 為避免短時間大量連線造成社群伺服器負擔或被限速，**本程式已於介面、設定檔與 `--auto` 排程強制鎖定最低下載間隔為 `1.5` 秒**。
- 請合理設定「單次上限」與「掃描頁數」，勿以極短時間高併發方式濫用公開資源。

### 免責聲明（As-Is Disclaimer）
本軟體為 **AI 協作生成之開源工具**，依 MIT 授權條款**按「現況」（AS IS）提供，不附帶任何明示或默示之擔保**。開發者不保證第三方鏡像站或外部 API 的持續可用性，亦不對因使用本工具所導致之資料遺失、限流或任何間接損害負責。使用本工具前建議先備份重要檔案，並遵守 osu! 官方 API 與各社群鏡像站之使用規範。

---

## English

> [!IMPORTANT]
> **AI-Built / Vibe Coding Product Notice**
> This project is an **AI-collaborative / Vibe Coding product**: product requirements, UX workflow, interface design, and real-machine acceptance testing are directed by a non-CS developer (Lzchi), while the code is generated and iteratively refined with AI. Please review the disclaimer below before use.

### Overview
**Beatmap Downloader (by Lzchi)** is a **local osu! beatmap library manager and automatic sync tool** shipped as a single Python file (compatible with both osu!stable and osu!lazer). It helps you filter beatmaps by custom criteria, follow favorite mappers, reconcile your local beatmap folders and ledger, and politely sync beatmaps from public community mirrors.

### Key Features
- **Zero Dependencies (Single File)**: Pure Python 3 standard library + `tkinter` (`osu_map_sync.py`)—no `pip install` required.
- **Named Preset Manager**: Built-in templates (Daily Catch-up / Last 30 Days / Full Archive) plus unlimited custom named presets, cleanly decoupled from your subscribed mappers, API keys, and folder paths.
- **Standalone Subscribed Mappers + Popular & Newcomer Mapper Radar (Enhanced in v3.5.1)**:
  - Permanently stored in `subscribed_mappers.txt` (with automatic `.bak` backup on every write), supporting notes, per-run toggles, and deduplication.
  - **Mapper Radar**: Supports Min~Max follower ranges (e.g., `30~150` to discover rising newcomers), Newest/Updated sorting, persistent 7-day local cache (`mapper_radar_cache.json`), skipping already-subscribed mappers, and stopping anytime to immediately inspect, import, or export found results.
- **Official API v2 + Multi-Mirror HTTP/2 Fallback + Windows Anti-Sleep**:
  - Read-only osu! Official API v2 integration with server-side filtering, HTTP 429 cooldown retry, transient timeout auto-retry, and remaining-map estimation after every scan.
  - Parallel latency benchmarking across 5 public mirrors, stall-detection auto-switching, and automatic Windows `curl.exe` (HTTP/2) fallback on Cloudflare 403/503 challenges.
  - Automatic Windows sleep prevention (`ES_SYSTEM_REQUIRED`, display still dims normally) while scanning or downloading, cleanly restored upon completion, stop, or exit.
- **Ledger Audit & Pruning**: Automatic deduplicated writes to `downloaded_ids.txt`, plus one-click deduplication/sorting and disk reconciliation (auto-backed up to `.bak`).
- **Clean Bilingual UI**: Minimalist white/black 2-tab layout + Tools menu with live Traditional Chinese / English switching and `[?]` inline tooltips.

### Requirements & Quick Start
1. **Requirements**: Windows 10/11 with **Python 3.10+** (keep default `tcl/tk and IDLE` and `Add Python to PATH` checked during installation).
2. **Download**: Clone or download this repository into a local folder.
3. **Launch**:
   - Double-click **`launch_osu_sync.bat`** (starts via `pythonw` with no console window), or
   - Run `python osu_map_sync.py` in a terminal.

### Obtaining Free osu! Official API v2 Read-Only Keys (No Login Required)
1. Sign in to the osu! website and open **Account Settings ➔ OAuth** (`https://osu.ppy.sh/home/account/edit#oauth`).
2. Click **New OAuth Application**:
   - **Application Name**: Any name (e.g., `LocalBeatmapSync`).
   - **Application Callback URLs**: `http://localhost` (this tool only uses `client_credentials` public read-only scope and never asks for your password).
3. Copy your **Client ID** and **Client Secret** into the app's **Settings & Ledger** tab and click **Test Official API**.

> [!CAUTION]
> Keep your `Client Secret` private! Credentials are stored locally in `osu_map_sync_config.json`—never commit or share that file.

### Windows Daily Auto Schedule (`--auto`)
Create a daily task in Windows Task Scheduler (or copy the ready-made command from `Tools ▾ ➔ Daily Auto Schedule (--auto)` inside the app):
```bat
pythonw "C:\YourFolder\osu_map_sync.py" --auto
```
Run logs are saved to `osu_map_sync.log` and the `Logs/` folder.

### Polite Mirror Usage
- Beatmap downloads rely on free, community-funded osu! mirrors.
- To prevent abuse and rate-limiting, **a minimum download interval of `1.5` seconds is strictly enforced** across the UI, config loader, and `--auto` scheduled mode.
- Please use reasonable page/download limits and respect community infrastructure.

### Disclaimer (As-Is)
This software is an **AI-generated open-source tool** distributed under the MIT License **"AS IS", without warranty of any kind**, express or implied. The author makes no guarantee regarding the continued availability of third-party mirrors or external APIs and assumes no liability for data loss, rate limits, or indirect damages arising from its use. Please back up important files and comply with the osu! API and community mirror terms of service.
