# 譜面下載器（by Lzchi）v3.5.1 / Beatmap Downloader (by Lzchi) v3.5.1

[繁體中文](#繁體中文) | [English](#english)

![AI-Built / Vibe Coding](https://img.shields.io/badge/AI--Built-Vibe%20Coding-111111?style=flat-square)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20%2B%20Tkinter)-2E7D32?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-555555?style=flat-square)

---

## 繁體中文

> [!IMPORTANT]
> **AI 產品聲明**：本專案為 **AI 協作／Vibe Coding 開發的 AI 產品**，由非資工背景開發者（Lzchi）負責產品需求與實機驗收，程式碼由 AI 生成與迭代。使用前請詳閱下方免責聲明。

單檔 Python 3（純標準函式庫 + `tkinter`，免安裝第三方套件）的 **osu! 本機譜面管理與自動同步工具**，相容 **osu!stable** 與 **osu!lazer**。

> [!TIP]
> **不想自己研究設定？直接丟給 AI 教你用！**
> 您可以直接把這份 `README.md`（或同時附上 `TECHNICAL.md` / `osu_map_sync.py`）貼給 Gemini、ChatGPT 或 Claude，並複製下方任一種提問範本：
> - **新手保姆模式（一步步帶設定）**：
>   ```text
>   這是一個 osu! 譜面管理同步工具的說明書（附上 README.md / TECHNICAL.md）。請用最白話的繁體中文當我的新手助教，每次只給我「一個步驟」並等我回報完成，依序帶我：1) 確認 Python 環境與啟動、2) 申請 osu! 官方 API v2 唯讀金鑰、3) 依我的遊玩模式設定第一組篩選方案。
>   ```
> - **快速上手模式（3 分鐘直接開跑）**：
>   ```text
>   請閱讀這份 README.md（與 TECHNICAL.md），用繁體中文幫我整理「3 分鐘快速啟動清單」，包含啟動方式、osu! 官方 API v2 金鑰貼入位置，以及適合我（例如：osu!mania 4K、6★ 以上）的推薦初始設定參數。
>   ```
>
> 若想讓 AI 或工程師深入了解內部架構、JSON 欄位與 API 端點規格，請參閱 **[TECHNICAL.md](./TECHNICAL.md)**。

### 功能一覽（v3.5.1）

#### 1. 譜面篩選與同步
| 類別 | 支援項目 |
| :--- | :--- |
| **遊戲模式** | `STD` / `TAIKO` / `CATCH` / `MANIA`（可複選） |
| **譜面狀態** | `RANKED` / `LOVED` / `QUALIFIED` / `訂閱譜師拋棄圖 (Graveyard)`（可選含 `WIP` / `Pending`） |
| **通用篩選** | 星數（★）、曲長（秒）、BPM、OD、HP、關鍵字（曲師／歌名／譜師／標籤） |
| **模式專屬篩選** | **Mania**：鍵數（`全部` / `4K`–`9K` / `其他` 複選）、LN 長條佔比（%）；**STD / Catch**：CS、AR |
| **時間範圍與排序** | 時間：`今天以後` / `上次開啟後` / `指定日期 (YYYY-MM-DD)` / `過往全部`；排序：`最新上架` / `難度高→低` / `最多收藏` / `最多遊玩` |
| **下載控制** | 單次下載上限（`0`＝不限）、最多掃描頁數、不含背景影片（`No Video`）、略過本機已有（`Skip Owned`）、失敗自動重試 |

- **僅掃描預覽與勾選挑歌**：先掃描清單不下載，完成後可開啟勾選視窗單獨挑歌下載。
- **剩餘譜面數量分析**：綁定官方 API v2 時依據回傳 `total` 推估符合條件且尚未抓取的可能剩餘數量。
- **唯讀即時回饋與匯出**：執行訊息即時寫入 `Logs/`（`latest_feedback.txt` 與時間戳檔），支援一鍵複製、另存回饋檔、匯出本次歌單 `.txt`。

#### 2. 常用設定方案（Preset Manager）
- **內建 3 組範本**：`日常追新`、`近 30 天補圖`、`歷史全站補齊`（僅調整時間、排序與掃描深度，保留目前模式與星數）。
- **不限數量自訂命名方案**：支援另存新方案、以目前條件覆蓋更新、重新命名、刪除。
- **設定解耦與自動存檔**：方案只保存篩選條件，切換方案絕不覆蓋訂閱譜師庫、API 金鑰與資料夾路徑；設定變更與關閉時自動存檔。

#### 3. 訂閱譜師庫與熱門／新人譜師雷達
- **獨立譜師庫（`subscribed_mappers.txt`）**：與主設定檔分離，每次寫入自動備份 `.bak`；支援逗號／多行批次新增去重、備註欄位、單次掃描勾選啟用 `[x]`／暫停 `[ ]`、關鍵字搜尋、`.txt` 匯入／匯出與 `.bak` 還原。
- **熱門／新人譜師雷達（官方 API v2）**：

| 項目 | 功能細節 |
| :--- | :--- |
| **條件篩選** | 支援 4 種遊戲模式、訂閱人數區間（`最低 ~ 最高` 選填，例 `30~150` 挖新人、`90+` 找熱門）、選填最低星數與 Mania 鍵數 |
| **來源與排序** | 來源：`Ranked + Loved + Qualified`、選填 `熱門 Graveyard`；排序：`最多收藏`、`最多遊玩`、`最新上架 / 更新`（可自訂每組掃描頁數） |
| **加速與快取** | 7 天本機持久化快取（`mapper_radar_cache.json`，定期自動存檔 + 一鍵清除快取）、可勾選「略過已在訂閱名單內的譜師」 |
| **結果與操作** | 掃描中可隨時按「停止並檢視結果 (N)」立即開表；雙擊任一列以預設瀏覽器開啟 `osu.ppy.sh/users/{id}`；一鍵去重匯入譜師庫（可選預設啟用或先暫停）或匯出 `.txt` 清單 |

#### 4. 工具箱
- **批次 ID / 網址下載**：貼上任意文字、譜面網址或數字 ID，自動萃取去重並略過本機已有後批次下載。
- **玩家 PP 榜查詢**：查詢指定玩家各模式前 100 名最佳成績（PP／ACC／Mods／星數／本機擁有狀態），支援一鍵下載未擁有譜面與匯出 `.txt`。
- **每日自動排程說明（`--auto`）**：一鍵複製 Windows 工作排程器靜音背景執行指令。

#### 5. 連線引擎、鏡像備援與系統防護
- **osu! 官方 API v2 唯讀直連**：伺服器端篩選、游標翻頁（`cursor_string`）、HTTP 429 自動冷卻重試、暫時性網路逾時／斷線自動重試（最多 3 次）。
- **多鏡像自動測速與防卡死**：內建 2 搜尋鏡像（`osu.direct`、`catboy.best`）與 5 下載鏡像（`osu.direct`、`mirror.nekoha.moe`、`osudl.org`、`SayoBot`、`beatconnect.io`），支援並行測速排序、單站卡頓降級切換、遇 Cloudflare 403/503 自動切換 Windows 內建 `curl.exe`（HTTP/2 + `-L` 轉址跟隨）、`PK\x03\x04` ZIP 檔頭驗證防壞檔，以及按「停止」立即中斷連線與清除 `.osz.tmp`。
- **下載間隔下限鎖定**：介面、設定檔與 `--auto` 排程皆強制鎖定下載間隔 `>= 1.5` 秒。
- **Windows 任務期間防休眠**：掃描、下載或雷達執行期間自動呼叫 `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` 防止系統睡眠（允許螢幕正常熄滅省電），結束、中止或關閉程式時自動恢復正常休眠（可於設定勾選開關）。

#### 6. 帳本掃描與瘦身（`downloaded_ids.txt`）
- 下載成功寫入時自動去重；可勾選「僅比對實際資料夾」暫時忽略帳本以補抓曾刪除的譜面。
- 內建帳本掃描統計面板與 3 種一鍵整理（操作前皆自動備份 `.bak`）：**整理去重排序**、**刪減硬碟已不存在紀錄**、**刪減 Songs 已有冗餘**。

#### 7. 語言與說明
- 繁體中文／English 即時切換，全介面重點欄位皆附 `[?]` 浮動說明提示。

---

### 環境需求與啟動
1. **需求**：Windows 10/11 與 **Python 3.10+**（安裝時保持勾選 `Add Python to PATH` 與 `tcl/tk`）。
2. **啟動**：雙擊 **`launch_osu_sync.bat`**（無黑窗啟動），或於終端機執行 `python osu_map_sync.py`。

### 申請 osu! 官方 API v2 唯讀金鑰（免帳密）
1. 登入 osu! 官網，前往 **Account Settings ➔ OAuth**（`https://osu.ppy.sh/home/account/edit#oauth`）。
2. 點擊 **New OAuth Application**：`Application Name` 自訂、`Application Callback URLs` 填 `http://localhost`（僅使用 `client_credentials` 公開唯讀權限）。
3. 將取得的 **Client ID** 與 **Client Secret** 貼入「設定與帳本」分頁並點擊「測試官網 API 連線」。

> [!CAUTION]
> 請勿外流 `Client Secret` 或將本機 `osu_map_sync_config.json` 上傳至公開網路。

### Windows 每日自動排程（`--auto`）
於 Windows「工作排程器」建立每日任務並貼入以下指令（日誌寫入 `osu_map_sync.log` 與 `Logs/`）：
```bat
pythonw "C:\YourFolder\osu_map_sync.py" --auto
```

### 鏡像規範與免責聲明
- **禮貌限速**：本工具強制鎖定最低 **`1.5` 秒**下載間隔以保護免費社群鏡像站，請勿過度高頻請求。
- **免責聲明（As-Is）**：本工具為 AI 協作產出之開源軟體，依 MIT 授權條款按「現況」（AS IS）提供，不附帶任何擔保，亦不保證第三方 API 或鏡像站持續可用；使用前請自行備份重要資料。

---

## English

> [!IMPORTANT]
> **AI Product Notice**: This project is an **AI-collaborative / Vibe Coding AI product**. Product requirements and real-machine acceptance testing are directed by a non-CS developer (Lzchi), while the code is generated and iteratively refined by AI. Please read the disclaimer below before use.

A single-file Python 3 (**zero external dependencies**, stdlib + `tkinter`) **local osu! beatmap library manager and automatic sync tool** compatible with **osu!stable** and **osu!lazer**.

> [!TIP]
> **Want an AI to walk you through setup? Paste this README to an AI!**
> Share this `README.md` (and optionally `TECHNICAL.md` or `osu_map_sync.py`) with Gemini, ChatGPT, or Claude, and copy either prompt below:
> - **Step-by-Step Beginner Mode (guided one step at a time)**:
>   ```text
>   Here is the documentation for a local osu! beatmap sync tool (README.md / TECHNICAL.md). Please act as a friendly beginner tutor: give me ONLY ONE step at a time and wait for my confirmation before moving on. Guide me through: 1) checking Python & launching the app, 2) creating free read-only osu! API v2 keys, and 3) setting up my first filter preset.
>   ```
> - **3-Minute Quick Start Mode (concise setup + recommended settings)**:
>   ```text
>   Please read this README.md (and TECHNICAL.md) and give me a 3-minute quick-start checklist, including how to launch the app, where to paste osu! API v2 keys, and recommended filter settings for my mode (e.g., osu!mania 4K, 6★+).
>   ```
>
> For full internal architecture, file schemas, and API specifications (for AI assistants or developers), see **[TECHNICAL.md](./TECHNICAL.md)**.

### Feature Reference (v3.5.1)

#### 1. Beatmap Filtering & Sync
| Category | Supported Options |
| :--- | :--- |
| **Game Modes** | `STD` / `TAIKO` / `CATCH` / `MANIA` (multi-select) |
| **Statuses** | `RANKED` / `LOVED` / `QUALIFIED` / `Mapper Graveyard` (optional `WIP` / `Pending`) |
| **Common Filters** | Stars (★), Length (s), BPM, OD, HP, Keywords (artist / title / mapper / tags) |
| **Mode-Specific Filters** | **Mania**: Key counts (`All` / `4K`–`9K` / `Other` multi-select), LN Ratio (%); **STD / Catch**: CS, AR |
| **Scope & Sort** | Range: `Today+` / `Since Last Open` / `Since Date (YYYY-MM-DD)` / `All Past`; Sort: `Newest / Ranked` / `Difficulty High→Low` / `Most Favourited` / `Most Played` |
| **Download Controls** | Max downloads (`0` = unlimited), Max scan pages, `No Video`, `Skip Owned`, `Auto Retry` |

- **Preview Only & Pick Maps**: Scan without downloading, then select specific beatmapsets in a picker window.
- **Remaining Map Count Analysis**: Estimates remaining matching unowned maps using Official API v2 `total`.
- **Read-Only Live Logs & Export**: Streams logs live into `Logs/` (`latest_feedback.txt` + timestamped files) with one-click Copy, Save Log, and Export Map List `.txt`.

#### 2. Preset Manager
- **3 Built-in Templates**: `Daily Catch-up`, `Last 30 Days`, `Full Archive` (updates time range, sort & page depth while preserving active modes and star rating).
- **Unlimited Custom Named Presets**: Save As New, Overwrite, Rename, and Delete.
- **Decoupled & Auto-Saved**: Stores filter fields only—never overwrites subscribed mappers, API credentials, or folder paths; auto-saves on change and exit.

#### 3. Subscribed Mappers & Popular / Newcomer Mapper Radar
- **Standalone Mapper Store (`subscribed_mappers.txt`)**: Decoupled from main config with automatic `.bak` backup on every write; supports comma/multiline batch add with deduplication, notes, per-run enable `[x]` / pause `[ ]`, search, `.txt` import/export, and `.bak` restore.
- **Popular / Newcomer Mapper Radar (Official API v2)**:

| Area | Details |
| :--- | :--- |
| **Filters** | All 4 game modes, Min~Max follower range (max optional, e.g., `30~150` for newcomers or `90+` for popular mappers), optional Min Stars & Mania Keys |
| **Sources & Sorts** | Sources: `Ranked + Loved + Qualified`, optional `Popular Graveyard`; Sorts: `Most Favourited`, `Most Played`, `Newest / Updated` (custom pages per query) |
| **Cache & Speed** | 7-day persistent local cache (`mapper_radar_cache.json`, periodic auto-flush + Clear Cache button) and optional "Skip already subscribed mappers" |
| **Results & Actions** | Live `Stop & View (N)` button to inspect results anytime; double-click any row to open `osu.ppy.sh/users/{id}`; one-click deduplicated import (Enabled or Paused) or `.txt` link export |

#### 4. Tools Menu
- **Batch URL / ID Download**: Extracts and deduplicates beatmapset URLs/IDs from arbitrary text, skipping owned maps.
- **Player Top Plays (PP)**: Queries top 100 plays per mode (PP / Accuracy / Mods / Stars / Owned status) with one-click Download Missing and `.txt` export.
- **Daily Auto Schedule (`--auto`)**: One-click copy of the Windows Task Scheduler silent command.

#### 5. Network Engine, Mirror Fallback & System Safeguards
- **osu! Official API v2 Read-Only**: Server-side filtering, `cursor_string` pagination, HTTP 429 cooldown retry, and transient timeout/disconnect auto-retry (up to 3 retries).
- **Multi-Mirror Benchmarking & Failover**: 2 search mirrors (`osu.direct`, `catboy.best`) + 5 download mirrors (`osu.direct`, `mirror.nekoha.moe`, `osudl.org`, `SayoBot`, `beatconnect.io`); parallel latency ranking, stall demotion/failover, automatic Windows `curl.exe` (`HTTP/2` + `-L` redirects) fallback on Cloudflare 403/503, `PK\x03\x04` ZIP header verification, and immediate Stop with `.osz.tmp` cleanup.
- **Enforced Minimum Delay**: Download interval is strictly locked to `>= 1.5s` across UI, config loader, and `--auto`.
- **Windows Anti-Sleep**: Automatically calls `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` during sync, preview, and radar scans (display still turns off normally), restoring normal sleep on completion, stop, or exit (configurable in Settings).

#### 6. Ledger Audit & Pruning (`downloaded_ids.txt`)
- Automatic deduplicated writes; optional "Check actual folders only" toggle to re-fetch previously deleted maps.
- Disk reconciliation scanner + 3 one-click cleanups (all auto-backed up to `.bak`): **Deduplicate & Sort**, **Prune Deleted Maps**, and **Prune Owned Redundancy**.

#### 7. Language & Inline Help
- Live Traditional Chinese / English switching and inline `[?]` hover tooltips across all fields.

---

### Requirements & Quick Start
1. **Requirements**: Windows 10/11 + **Python 3.10+** (keep `Add Python to PATH` and `tcl/tk` enabled during installation).
2. **Launch**: Double-click **`launch_osu_sync.bat`** (no console window), or run `python osu_map_sync.py`.

### Obtaining Free osu! Official API v2 Read-Only Keys (No Login Required)
1. Sign in on the osu! website and open **Account Settings ➔ OAuth** (`https://osu.ppy.sh/home/account/edit#oauth`).
2. Click **New OAuth Application**: set any `Application Name` and `http://localhost` as `Application Callback URLs` (uses public read-only `client_credentials` scope only).
3. Paste your **Client ID** and **Client Secret** into **Settings & Ledger** and click **Test Official API**.

> [!CAUTION]
> Never share your `Client Secret` or upload your local `osu_map_sync_config.json` to public repositories.

### Windows Daily Auto Schedule (`--auto`)
Create a daily task in Windows Task Scheduler using (logs written to `osu_map_sync.log` and `Logs/`):
```bat
pythonw "C:\YourFolder\osu_map_sync.py" --auto
```

### Mirror Policy & Disclaimer
- **Polite Mirror Usage**: A minimum **`1.5s`** download delay is strictly enforced to protect free community mirrors.
- **Disclaimer (As-Is)**: This AI-generated open-source software is provided **"AS IS"** under the MIT License without warranty of any kind. Continued availability of third-party APIs or mirrors is not guaranteed; please back up important files before use.
