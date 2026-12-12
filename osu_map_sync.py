# -*- coding: utf-8 -*-
"""
譜面下載器（by Lzchi）v3.5.1 / Beatmap Downloader (by Lzchi) v3.5.1
- 純 Python 標準函式庫 + tkinter（免安裝任何第三方套件）
- 自訂多個命名設定方案（Preset Manager：新增、覆蓋更新、重命名、刪除，與譜師庫及環境設定解耦）
- 低認知負荷介面：精簡 2 主分頁 + 右上角「工具箱 ▾」選單 + 情境連動顯示 + 可摺疊進階篩選與白話任務摘要列
- 訂閱譜師獨立永久存檔（subscribed_mappers.txt + .bak 備份 + 展開管理視窗 + 備註/單次勾選/去重）+ 熱門／新人譜師雷達（7 天持久快取 + 訂閱區間 + 中途即時檢視）
- osu! 官方 API v2 伺服器端篩選 + HTTP 429 自動冷卻重試 + 暫時性逾時重試 + Cloudflare HTTP/2 自動備援
- 每次預覽／下載後「可能剩餘譜面數量分析」、downloaded_ids.txt 寫入去重與帳本掃描瘦身
- 鏡像站並行測速自動排序 + Cloudflare curl.exe HTTP/2 備援 + 強制 ≥1.5 秒下載間隔 + 任務期間自動防休眠 + 完整中英雙語與 [?] 教學
"""

from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import datetime
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

# 強制 Windows 終端機 UTF-8 輸出，避免中文/日文亂碼
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

APP_VERSION = "v3.5.1"
MIN_DOWNLOAD_DELAY = 1.5
MAX_DOWNLOAD_DELAY = 60.0
MAPPER_RADAR_USER_DELAY = 0.7
MAPPER_CACHE_TTL_DAYS = 7
BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "osu_map_sync_config.json"
STATE_FILE = BASE_DIR / "osu_map_sync_state.json"
HISTORY_FILE = BASE_DIR / "downloaded_ids.txt"
MAPPERS_FILE = BASE_DIR / "subscribed_mappers.txt"
MAPPER_CACHE_FILE = BASE_DIR / "mapper_radar_cache.json"
AUTO_LOG_FILE = BASE_DIR / "osu_map_sync.log"
LOGS_DIR = BASE_DIR / "Logs"
DEFAULT_DOWNLOAD_DIR = BASE_DIR / "New_Maps"

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
OFFICIAL_API_UA = f"BeatmapDownloaderLzchi/{APP_VERSION} (Python)"

MODE_INT_TO_NAME = {0: "osu", 1: "taiko", 2: "fruits", 3: "mania"}
MODE_INT_TO_LABEL = {0: "STD", 1: "TAIKO", 2: "CATCH", 3: "MANIA"}
MODE_NAME_TO_INT = {"osu": 0, "taiko": 1, "fruits": 2, "mania": 3}

STATUS_TO_INT = {
    "ranked": 1,
    "qualified": 3,
    "loved": 4,
    "graveyard": -2,
    "wip": -1,
    "pending": 0,
}

INT_TO_STATUS_LABEL = {
    1: "RANKED",
    2: "APPROVED",
    3: "QUALIFIED",
    4: "LOVED",
    0: "PENDING",
    -1: "WIP",
    -2: "GRAVEYARD",
}

DEFAULT_SEARCH_MIRRORS = ["osu.direct", "catboy.best"]
DEFAULT_DOWNLOAD_MIRRORS = [
    "osu.direct",
    "mirror.nekoha.moe",
    "osudl.org",
    "SayoBot",
    "beatconnect.io",
]
# 鏡像下載探針使用全站普遍收錄的經典 Ranked 譜面 ID（避免個別鏡像未收錄造成誤判）
MIRROR_TEST_SET_ID = 320118

SORT_OPTIONS = [
    ("ranked_desc", "最新上架", "Newest / Ranked"),
    ("difficulty_desc", "難度高 → 低", "Difficulty High → Low"),
    ("favourites_desc", "最多收藏", "Most Favourited"),
    ("plays_desc", "最多遊玩", "Most Played"),
]

MANIA_KEY_OPTIONS = ["all", "4", "5", "6", "7", "8", "9", "other"]

# 每個自訂方案所涵蓋的篩選欄位（刻意排除譜師名單、API 金鑰、路徑與下載偏好）
PRESET_FIELDS = [
    "modes",
    "mania_keys",
    "statuses",
    "include_wip_pending",
    "min_stars",
    "max_stars",
    "min_length",
    "max_length",
    "min_bpm",
    "max_bpm",
    "min_cs",
    "max_cs",
    "min_ar",
    "max_ar",
    "min_od",
    "max_od",
    "min_hp",
    "max_hp",
    "min_ln_ratio",
    "max_ln_ratio",
    "keyword",
    "time_range",
    "since_date",
    "sort_by",
    "max_downloads",
    "max_pages",
]

BUILTIN_PRESETS = [
    ("builtin_daily", "[內建] 日常追新", "[Built-in] Daily Catch-up"),
    ("builtin_30d", "[內建] 近 30 天補圖", "[Built-in] Last 30 Days"),
    ("builtin_full", "[內建] 歷史全站補齊", "[Built-in] Full Archive"),
]

# ============================ 完整中英雙語字典 ============================

I18N: dict[str, tuple[str, str]] = {
    "app_title": (f"譜面下載器（by Lzchi）{APP_VERSION}", f"Beatmap Downloader (by Lzchi) {APP_VERSION}"),
    "btn_tools": ("工具箱 ▾", "Tools ▾"),
    "tool_batch": ("批次 ID / 網址下載", "Batch URL / ID Download"),
    "tool_pp": ("玩家 PP 榜查詢", "Player Top Plays (PP)"),
    "tool_mappers": ("管理訂閱譜師庫", "Subscribed Mappers"),
    "tool_sched": ("每日自動排程說明 (--auto)", "Daily Auto Schedule (--auto)"),
    "tab_sync": ("譜面下載", "Beatmap Sync"),
    "tab_settings": ("設定與帳本", "Settings & Ledger"),
    # Preset Manager
    "lbl_presets": ("常用設定方案：", "Presets:"),
    "btn_preset_apply": ("套用", "Apply"),
    "btn_preset_new": ("另存新方案", "Save As New"),
    "btn_preset_manage": ("管理方案 ▾", "Manage ▾"),
    "pm_overwrite": ("以目前條件覆蓋更新此方案", "Overwrite Selected Preset"),
    "pm_rename": ("重新命名此方案", "Rename Selected Preset"),
    "pm_delete": ("刪除此方案", "Delete Selected Preset"),
    "preset_clear": ("清空數值", "Clear Numbers"),
    # Main sync tab
    "sec_core": ("01 / 核心篩選", "01 / Core Criteria"),
    "lbl_mode": ("遊戲模式", "Game Mode"),
    "lbl_keys": ("Mania 鍵數", "Mania Keys"),
    "key_all": ("全部", "All"),
    "key_other": ("其他", "Other"),
    "lbl_status": ("譜面狀態", "Status"),
    "st_graveyard": ("訂閱譜師拋棄圖", "Mapper Graveyard"),
    "lbl_mappers": ("訂閱譜師", "Mappers"),
    "chk_wip": ("含 WIP/Pending", "Incl. WIP/Pending"),
    "lbl_stars": ("星數 ★", "Stars ★"),
    "adv_collapsed": ("進階篩選 ▸", "Advanced Filters ▸"),
    "adv_expanded": ("進階篩選 ▾", "Advanced Filters ▾"),
    "lbl_length": ("曲長 (秒)", "Length (s)"),
    "lbl_bpm": ("BPM", "BPM"),
    "lbl_ln": ("Mania LN%", "Mania LN%"),
    "lbl_cs": ("STD CS", "STD CS"),
    "lbl_ar": ("STD AR", "STD AR"),
    "lbl_od": ("OD 判定", "OD"),
    "lbl_hp": ("HP 掉血", "HP Drain"),
    "lbl_keyword": ("關鍵字", "Keyword"),
    # Right column
    "sec_scope": ("02 / 掃描範圍與排序", "02 / Scope & Sort"),
    "tr_today": ("今天以後", "Today+"),
    "tr_last_open": ("上次開啟後", "Since Last Open"),
    "tr_since_date": ("指定日期", "Since Date"),
    "tr_all_past": ("過往全部", "All Past"),
    "lbl_sort": ("排序方式", "Sort Order"),
    "lbl_max_dl": ("單次上限(0不限)", "Max DL (0=All)"),
    "lbl_max_pages": ("最多掃描頁數", "Max Pages"),
    "btn_open_dl": ("開啟下載資料夾", "Open Save Dir"),
    # Action bar
    "btn_preview": ("僅掃描預覽", "Preview Only"),
    "btn_pick_preview": ("勾選挑歌 ({n})", "Pick Maps ({n})"),
    "btn_start": ("開始下載", "Start Download"),
    "btn_stop": ("停止", "Stop"),
    # Feedback bar
    "lbl_feedback": ("執行回饋訊息（唯讀防誤刪・即時存檔）", "Live Feedback Log (Read-Only · Live-Saved)"),
    "btn_copy_log": ("複製全部", "Copy All"),
    "btn_export_menu": ("匯出 ▾", "Export ▾"),
    "exp_save_log": ("另存回饋檔 (.txt)", "Save Feedback (.txt)"),
    "exp_maps_list": ("匯出本次歌單 (.txt)", "Export Map List (.txt)"),
    "exp_open_logs": ("開啟 Logs 資料夾", "Open Logs Folder"),
    "btn_clear_log": ("清空畫面", "Clear"),
    # Settings tab
    "sec_env": ("01 / 路徑與下載偏好（變更、切換分頁或關閉視窗皆自動保存）", "01 / Paths & Download Preferences (Auto-Saved)"),
    "lbl_songs": ("Songs 路徑", "Songs Dir"),
    "lbl_dl_dir": ("下載位置", "Save Dir"),
    "btn_browse": ("瀏覽", "Browse"),
    "btn_open": ("開啟", "Open"),
    "lbl_delay": ("下載間隔(≥1.5秒)", "Delay(≥1.5s)"),
    "chk_no_video": ("不含背景影片", "No Video"),
    "chk_skip_owned": ("略過本機已有", "Skip Owned"),
    "chk_auto_retry": ("失敗自動重試", "Auto Retry"),
    "chk_auto_save_fb": ("即時寫入 Logs 回饋檔", "Auto-Save Live Logs"),
    "chk_prevent_sleep": ("掃描／下載期間防止電腦自動休眠", "Prevent PC sleep while running"),
    "sec_api": ("02 / osu! 官方 API v2 唯讀直連（最完整且支援剩餘數量分析）", "02 / osu! Official API v2 (Full Search & Remaining Analysis)"),
    "lbl_cid": ("Client ID", "Client ID"),
    "lbl_csec": ("Client Secret", "Client Secret"),
    "chk_show_sec": ("顯示", "Show"),
    "btn_test_api": ("測試官網 API 連線", "Test Official API"),
    "btn_open_oauth": ("前往官網建立 OAuth", "Open osu! OAuth Page"),
    "sec_mirror": ("03 / 鏡像站可用性檢測與自動優先順位", "03 / Mirror Health Check & Priority"),
    "btn_test_mirrors": ("檢測所有鏡像站並套用優先順位", "Test All Mirrors & Apply Priority"),
    "btn_testing_mirrors": ("正在實測各大鏡像站...", "Testing mirrors..."),
    "btn_reset_mirrors": ("重設預設順位", "Reset Order"),
    "chk_use_mirror_prio": ("優先使用最快可用鏡像，略過失效站點", "Prioritize fastest working mirrors & skip dead ones"),
    "sec_ledger": ("04 / downloaded_ids.txt 帳本掃描與瘦身 ＋ 歷史紀錄", "04 / downloaded_ids.txt Ledger Scanner & History"),
    "chk_ignore_hist": (
        "僅比對實際資料夾（暫時略過 downloaded_ids.txt，可補抓曾刪除的圖）",
        "Check actual folders only (ignore downloaded_ids.txt to re-fetch deleted maps)",
    ),
    "btn_scan_ledger": ("掃描帳本狀態", "Scan Ledger"),
    "btn_dedup_ledger": ("整理去重排序", "Deduplicate & Sort"),
    "btn_prune_missing": ("刪減硬碟已不存在紀錄", "Prune Deleted Maps"),
    "btn_prune_owned": ("刪減 Songs 已有冗餘", "Prune Owned Redundancy"),
    "btn_clear_hist": ("清空帳本", "Clear Ledger"),
    "btn_open_logs": ("開啟 Logs", "Open Logs"),
    # Header meta
    "meta_first": ("首次開啟", "First launch"),
    "meta_none": ("尚無紀錄", "None yet"),
    "meta_tpl": (
        "上次開啟：{prev}   |   上次下載：{dl}   |   搜尋來源：{src}",
        "Last Open: {prev}   |   Last Download: {dl}   |   Source: {src}",
    ),
    "src_official": ("官方 API v2", "Official API v2"),
    "src_mirror": ("鏡像優先 ({m})", "Mirror ({m})"),
}

TOOLTIPS: dict[str, tuple[str, str]] = {
    "presets": (
        "管理你常用的篩選方案（自動永久存檔）：\n"
        "• 內建範本（日常追新 / 近 30 天 / 歷史全站）：只調整時間、排序與頁數，保留你目前選的模式與星數。\n"
        "• 自訂命名方案：按「另存新方案」可建立不限數量的個人配置（如「4K 練切鍵」、「7★+ Mania」），\n"
        "  完整儲存所有篩選欄位；切換方案絕不覆蓋訂閱譜師庫、API 金鑰與資料夾路徑！\n"
        "• 點選「管理方案 ▾」可對自訂方案執行覆蓋更新、重新命名或刪除。",
        "Manage reusable filter presets (permanently auto-saved):\n"
        "• Built-in templates adjust Time Range, Sort & Depth while keeping your Mode/Stars.\n"
        "• Custom Named Presets store all filter fields (Mode, Keys, Stars, Attributes, Time, Sort, Limits)\n"
        "  WITHOUT overwriting Subscribed Mappers, API keys, or folder paths.\n"
        "• Use 'Manage ▾' to Overwrite, Rename, or Delete custom presets.",
    ),
    "mode": (
        "選擇要抓取的 osu! 遊戲模式（可複選，黑底白字＝啟用）。\n"
        "介面會自動隱藏未選模式的專屬欄位，保持畫面清爽！",
        "Select osu! game modes (black = active).\n"
        "Mode-specific fields (Mania Keys/LN%, STD CS/AR) show/hide automatically!",
    ),
    "keys": (
        "僅在勾選 MANIA 時出現，可複選（例如同時勾 4K 與 7K）。\n"
        "只勾單一鍵數（如 4K）時會直接由官網伺服器端過濾，速度更快。",
        "Shown when MANIA is active. Multi-select supported.\n"
        "Selecting a single key count (e.g., 4K) filters server-side on Official API.",
    ),
    "status": (
        "可複選譜面狀態：\n"
        "• RANKED：官方計分譜面。\n"
        "• LOVED：社群精選譜面（高星神圖常在這裡）。\n"
        "• QUALIFIED：即將上架的審核通過圖。\n"
        "• 訂閱譜師拋棄圖：抓取獨立譜師庫（subscribed_mappers.txt）中已勾選譜師的未上架圖。",
        "Multi-select beatmap statuses:\n"
        "• RANKED / LOVED / QUALIFIED.\n"
        "• Mapper Graveyard: Fetches unranked maps from enabled mappers in subscribed_mappers.txt.",
    ),
    "mappers": (
        "訂閱譜師獨立保存在同資料夾的 subscribed_mappers.txt，永遠不會被重設設定或切換方案覆蓋！\n"
        "點擊「管理訂閱譜師」可開啟展開視窗進行搜尋、單次勾選、加註備註、批次貼上、去重與還原備份。",
        "Mappers are permanently stored in subscribed_mappers.txt (decoupled from config & presets).\n"
        "Click Manage Mappers to search, toggle per-run, add notes, batch-add, and restore .bak.",
    ),
    "stars": (
        "難度星數區間（左格最低、右格最高，留空＝不限）。\n"
        "例：只抓 7 星以上請填「7.0 ~ 空白」。綁定官網 API 後由伺服器直接過濾。",
        "Star rating range (min ~ max; blank = no limit).\n"
        "Filtered server-side when Official API v2 is enabled.",
    ),
    "advanced": (
        "收納曲長、BPM、Mania LN%、STD CS/AR、OD、HP 與關鍵字篩選。\n"
        "收合時若有任一條件生效，標題旁會直接亮出「生效中摘要」，絕不怕忘記！",
        "Holds Length, BPM, Mania LN%, STD CS/AR, OD, HP, and Keyword filters.\n"
        "When collapsed, active filters are summarized next to the header so nothing is hidden blindly.",
    ),
    "length": ("歌曲長度區間（秒，留空＝不限）。例：填「120 ~ 空白」略過短曲。", "Song duration in seconds (blank = no limit)."),
    "bpm": ("BPM 速度區間（留空＝不限）。例：「200 ~ 空白」專抓高速譜。", "BPM range (blank = no limit)."),
    "ln": (
        "Mania 長條音符（Hold / LN）佔比（0 ~ 100%）：長條數 ÷ 總音符數 × 100%。\n"
        "• 切鍵 (Rice)：0 ~ 20   • 混合：20 ~ 50   • 麵條 (LN)：50 ~ 100",
        "Mania Long Note ratio (0 ~ 100%): holds / (taps + holds) × 100%.\n"
        "• Rice: 0~20  • Hybrid: 20~50  • Heavy LN: 50~100",
    ),
    "cs": ("STD/Catch 圓圈大小（0 ~ 10，越大圈越小）。自動避開 Mania 鍵數。", "Circle Size (0 ~ 10). Automatically ignored for Mania."),
    "ar": ("STD/Catch 縮圈速度（0 ~ 11，越大越快）。自動避開 Mania。", "Approach Rate (0 ~ 11). Applies to STD & Catch only."),
    "od": ("判定嚴格度（0 ~ 11，全模式適用）。", "Overall Difficulty (0 ~ 11, all modes)."),
    "hp": ("掉血嚴格度（0 ~ 11，全模式適用）。", "HP Drain rate (0 ~ 11, all modes)."),
    "keyword": ("以空白分隔的關鍵字（搜曲師、歌名、譜師、標籤）；全站掃圖請留空。", "Space-separated keywords (artist, title, mapper, tags)."),
    "time_range": (
        "控制篩選哪段時間之後上架的譜面：\n"
        "• 指定日期：僅點選此項時解鎖右側 YYYY-MM-DD 日期框。\n"
        "• 過往全部：不限日期全面掃描（日期框自動鎖定防誤填）。",
        "Filter beatmaps by date:\n"
        "• Since Date: Unlocks the YYYY-MM-DD box.\n"
        "• All Past: No date limit (date box locked).",
    ),
    "sort": (
        "決定從哪些譜面優先往回掃：\n"
        "• 最新上架：搭配日期條件時會提早見底收工，最快省時。\n"
        "• 難度高→低 / 最多收藏 / 最多遊玩：優先抓頂尖高星或熱門神圖。",
        "Controls scan priority:\n"
        "• Newest / Ranked stops early at date cutoff.\n"
        "• Difficulty / Favourites / Plays prioritize hardest or popular maps.",
    ),
    "limits": (
        "• 單次上限：0 代表完全不限張數。\n"
        "• 最多掃描頁數：官方 API 每頁 50 組、鏡像每頁 100 組；全站補圖建議設 300~500。",
        "• Max DL: 0 = unlimited.\n"
        "• Max Pages: 50 sets/page on Official API, 100 on mirrors.",
    ),
    "env_sec": (
        "設好一次幾乎不必常改的環境偏好，變更、切分頁或關閉視窗都會自動存檔。\n"
        "• Songs 路徑：osu!stable 請填遊戲 Songs 資料夾；osu!lazer 留空即可。\n"
        "• 下載間隔：每首抓完暫停的秒數（系統強制下限 1.5 秒，保護免費社群鏡像站不被過度請求）。",
        "One-time environment preferences (auto-saved on change, tab switch & exit).\n"
        "• Songs Dir: Set for osu!stable; leave blank for osu!lazer.\n"
        "• Delay(s): Polite pause between downloads (enforced minimum 1.5s to protect free community mirrors).",
    ),
    "mapper_radar": (
        "透過 osu! 官方 API v2 自動發掘熱門或潛力新人譜師並一鍵加入訂閱譜師庫：\n"
        "• 訂閱區間與排序：支援填寫「最低 ~ 最高（選填）」篩出潛力新秀（例 30~150），並可勾選「最新上架/更新」挖掘近期活躍新人。\n"
        "• 持久化快取：自動保存至 mapper_radar_cache.json，預設略過 7 天內已查過與已在訂閱名單內的譜師，重開軟體免重查。\n"
        "• 隨時停止檢視：掃描中按鈕即時顯示已達標人數，隨時按「停止並檢視結果」即可直接開表勾選匯入或匯出。",
        "Discover popular or rising newcomer mappers via osu! Official API v2:\n"
        "• Range & Sort: Set Min ~ Max followers (optional, e.g. 30~150) and enable 'Newest/Updated' to spot active newcomers.\n"
        "• Persistent Cache: Saved to mapper_radar_cache.json (7-day TTL) + optional skip of already-subscribed mappers.\n"
        "• Stop & View Anytime: The Stop button shows live match count; stop anytime to immediately inspect, import, or export found mappers.",
    ),
    "prevent_sleep": (
        "在 Windows 上呼叫系統原生 SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)：\n"
        "• 主視窗下載、預覽或譜師雷達掃描期間防止電腦進入睡眠，避免長時間掛機中斷。\n"
        "• 允許螢幕正常熄滅省電；任務結束、中止或關閉視窗時自動恢復系統原本休眠設定。",
        "Uses Windows native SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED):\n"
        "• Keeps the PC awake during downloads, previews, and Mapper Radar scans while still allowing the display to turn off.\n"
        "• Automatically restores normal sleep behavior when tasks finish, stop, or the app closes.",
    ),
    "api_sec": (
        "免費官網 API v2 唯讀金鑰（免帳密）。啟用後由官網伺服器直接篩選星數與屬性，\n"
        "並能取得全站總數（total）以產出每次預覽／下載後的「可能剩餘譜面數量分析」！\n"
        "內建 HTTP 429 限流自動冷卻重試與 Cloudflare HTTP/2 備援通道。",
        "Free Official API v2 read-only keys (no password needed).\n"
        "Enables server-side filtering, total counts for remaining-map analysis,\n"
        "HTTP 429 auto-cooldown retry, and Cloudflare HTTP/2 fallback.",
    ),
    "mirror_sec": (
        "並行實測各鏡像站延遲並自動排序；下載若單站超過 12 秒無回應或 45 秒未載完，\n"
        "會自動切下一個站並把慢速鏡像降級，不再卡死。",
        "Tests all mirrors in parallel and ranks working ones by latency.\n"
        "Download stall protection (12s chunk / 45s total) auto-switches & demotes slow mirrors.",
    ),
    "ledger_sec": (
        "掃描 downloaded_ids.txt 與硬碟資料夾的差異：\n"
        "• 整理去重排序：清除重複 ID 與空白行。\n"
        "• 刪減硬碟已不存在紀錄：清掉曾刪除的譜面紀錄，下次就能重新補抓。\n"
        "• 刪減 Songs 已有冗餘：適合 osu!stable，讓帳本保持極簡（操作前皆自動備份 .bak）。",
        "Audit & prune downloaded_ids.txt against your actual folders (auto-backs up .bak):\n"
        "• Deduplicate & Sort: Clean duplicate/blank lines.\n"
        "• Prune Deleted Maps: Remove IDs missing from disk so they can be re-downloaded.\n"
        "• Prune Owned Redundancy: Remove IDs already present in Songs folder.",
    ),
}


def format_status_label(raw_status) -> str:
    if isinstance(raw_status, int):
        return INT_TO_STATUS_LABEL.get(raw_status, str(raw_status))
    s = str(raw_status or "").strip()
    if s.lstrip("-").isdigit():
        return INT_TO_STATUS_LABEL.get(int(s), s)
    return s.upper() or "UNKNOWN"


def enable_windows_hidpi() -> None:
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


class SleepInhibitor:
    """Windows 任務期間防休眠控制器（僅阻止系統睡眠，允許螢幕正常熄滅；非 Windows 自動靜默略過）"""

    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001

    def __init__(self):
        self._lock = threading.Lock()
        self._count = 0

    def _set_state(self, flags: int) -> bool:
        if not sys.platform.startswith("win"):
            return False
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(flags)
            return True
        except Exception:
            return False

    def acquire(self) -> bool:
        with self._lock:
            self._count += 1
            if self._count == 1:
                return self._set_state(self.ES_CONTINUOUS | self.ES_SYSTEM_REQUIRED)
            return True

    def release(self) -> None:
        with self._lock:
            if self._count > 0:
                self._count -= 1
            if self._count == 0:
                self._set_state(self.ES_CONTINUOUS)

    def reset_all(self) -> None:
        with self._lock:
            self._count = 0
            self._set_state(self.ES_CONTINUOUS)


def detect_default_songs_dir() -> str:
    candidates = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "osu!" / "Songs")
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        candidates.append(Path(user_profile) / "AppData" / "Local" / "osu!" / "Songs")
    for p in candidates:
        if p.exists() and p.is_dir():
            return str(p)
    return ""


def safe_unlink(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass


def backup_file(path: Path) -> Path | None:
    if not path.exists():
        return None
    bak = path.with_name(path.name + ".bak")
    try:
        shutil.copy2(path, bak)
        return bak
    except Exception:
        return None


# ============================ 獨立訂閱譜師庫 (subscribed_mappers.txt) ============================

def load_subscribed_mappers(legacy_csv: str = "") -> list[dict]:
    """讀取獨立永久存檔 subscribed_mappers.txt；若首次升級且尚未建檔，自動從舊設定遷移並去重"""
    entries: list[dict] = []
    seen_lower: set[str] = set()

    if MAPPERS_FILE.exists():
        raw_lines = MAPPERS_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
        for line in raw_lines:
            s = line.strip()
            if not s or s.startswith(";") or s.startswith("#"):
                continue
            enabled = True
            if s.startswith("[x]") or s.startswith("[X]"):
                enabled = True
                s = s[3:].strip()
            elif s.startswith("[ ]"):
                enabled = False
                s = s[3:].strip()
            note = ""
            if " # " in s:
                name_part, note = s.split(" # ", 1)
                name, note = name_part.strip(), note.strip()
            elif "#" in s and not s.startswith("#"):
                name_part, note = s.split("#", 1)
                name, note = name_part.strip(), note.strip()
            else:
                name = s.strip()
            if not name:
                continue
            low = name.lower()
            if low in seen_lower:
                continue
            seen_lower.add(low)
            entries.append({"name": name, "enabled": enabled, "note": note})
        return entries

    if legacy_csv.strip():
        for token in re.split(r"[,，\n]+", legacy_csv):
            name = token.strip()
            if name and name.lower() not in seen_lower:
                seen_lower.add(name.lower())
                entries.append({"name": name, "enabled": True, "note": ""})
        if entries:
            save_subscribed_mappers(entries)
    return entries


def save_subscribed_mappers(entries: list[dict]) -> list[dict]:
    """去重後寫入獨立檔案 subscribed_mappers.txt，寫入前自動保留 .bak 防誤刪備份"""
    deduped: list[dict] = []
    seen_lower: set[str] = set()
    for item in entries:
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        low = name.lower()
        if low in seen_lower:
            continue
        seen_lower.add(low)
        deduped.append(
            {
                "name": name,
                "enabled": bool(item.get("enabled", True)),
                "note": str(item.get("note", "")).strip(),
            }
        )
    backup_file(MAPPERS_FILE)
    lines = [
        "# 訂閱譜師獨立永久名單 (subscribed_mappers.txt)",
        "# 格式：[x] 譜師名稱 # 選填備註   （[ ] 代表保留收藏但本次暫時不掃描）",
    ]
    for it in deduped:
        mark = "[x]" if it["enabled"] else "[ ]"
        lines.append(f"{mark} {it['name']} # {it['note']}" if it["note"] else f"{mark} {it['name']}")
    MAPPERS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return deduped


def merge_mappers_from_text(existing: list[dict], raw_text: str) -> tuple[list[dict], int, int]:
    """從混合文字（逗號或換行分隔，支援 [x]/[ ] 與 # 備註）批次匯入並忽略大小寫去重"""
    out = [dict(x) for x in existing]
    seen = {x["name"].lower() for x in out}
    added = 0
    skipped = 0
    for line in raw_text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith(("[x]", "[X]", "[ ]")) or "#" in s:
            enabled = not s.startswith("[ ]")
            if s.startswith(("[x]", "[X]", "[ ]")):
                s = s[3:].strip()
            note = ""
            if "#" in s:
                name_part, note = s.split("#", 1)
                name, note = name_part.strip(), note.strip()
            else:
                name = s.strip()
            if name:
                if name.lower() in seen:
                    skipped += 1
                else:
                    seen.add(name.lower())
                    out.append({"name": name, "enabled": enabled, "note": note})
                    added += 1
        else:
            for token in re.split(r"[,，]+", s):
                name = token.strip()
                if not name:
                    continue
                if name.lower() in seen:
                    skipped += 1
                else:
                    seen.add(name.lower())
                    out.append({"name": name, "enabled": True, "note": ""})
                    added += 1
    return out, added, skipped


def merge_mappers_entries(existing: list[dict], new_entries: list[dict]) -> tuple[list[dict], int, int]:
    """合併結構化譜師清單（忽略大小寫自動去重），回傳 (新清單, 新增數, 略過重複數)"""
    out = [dict(x) for x in existing]
    seen = {str(x.get("name", "")).strip().lower() for x in out if str(x.get("name", "")).strip()}
    added = 0
    skipped = 0
    for item in new_entries:
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        low = name.lower()
        if low in seen:
            skipped += 1
            continue
        seen.add(low)
        out.append(
            {
                "name": name,
                "enabled": bool(item.get("enabled", True)),
                "note": str(item.get("note", "")).strip(),
            }
        )
        added += 1
    return out, added, skipped


def clamp_download_delay(raw) -> tuple[float, str, bool]:
    """強制鎖定下載間隔於 [MIN_DOWNLOAD_DELAY, MAX_DOWNLOAD_DELAY]（保護免費社群鏡像站）"""
    s = str(raw if raw is not None else "").strip()
    if not s:
        return MIN_DOWNLOAD_DELAY, f"{MIN_DOWNLOAD_DELAY:g}", False
    try:
        val = float(s)
    except ValueError:
        return MIN_DOWNLOAD_DELAY, f"{MIN_DOWNLOAD_DELAY:g}", True
    clamped = False
    if val < MIN_DOWNLOAD_DELAY:
        val = MIN_DOWNLOAD_DELAY
        clamped = True
    elif val > MAX_DOWNLOAD_DELAY:
        val = MAX_DOWNLOAD_DELAY
        clamped = True
    val_str = f"{val:g}"
    return val, val_str, clamped


def _interruptible_sleep(seconds: float, stop_event: threading.Event | None = None, step: float = 0.05) -> bool:
    """分段等待，期間若觸發 stop_event 立即返回 True；完整等完返回 False"""
    if seconds <= 0:
        return bool(stop_event and stop_event.is_set())
    end_t = time.monotonic() + seconds
    while time.monotonic() < end_t:
        if stop_event and stop_event.is_set():
            return True
        rem = end_t - time.monotonic()
        if rem <= 0:
            break
        time.sleep(min(step, rem))
    return bool(stop_event and stop_event.is_set())


# ============================ 譜師雷達持久化快取 (mapper_radar_cache.json) ============================

def _parse_cache_timestamp(val) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val or "").strip()
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        try:
            dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt.timestamp()
        except Exception:
            return 0.0


def is_mapper_cache_fresh(entry: dict | None, ttl_days: int = MAPPER_CACHE_TTL_DAYS, now_ts: float | None = None) -> bool:
    if not isinstance(entry, dict):
        return False
    ts = _parse_cache_timestamp(entry.get("updated_at"))
    if ts <= 0:
        return False
    cur = time.time() if now_ts is None else now_ts
    return (cur - ts) <= (ttl_days * 86400.0)


def load_mapper_radar_cache(cache_path: Path | None = None) -> dict[int, dict]:
    path = cache_path or MAPPER_CACHE_FILE
    out: dict[int, dict] = {}
    if not path.exists():
        return out
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for k, v in raw.items():
                if not isinstance(v, dict):
                    continue
                try:
                    uid = int(v.get("id", k))
                except (TypeError, ValueError):
                    continue
                if uid <= 0:
                    continue
                try:
                    mfc = int(v.get("mapping_follower_count", 0) or 0)
                except (TypeError, ValueError):
                    mfc = 0
                out[uid] = {
                    "id": uid,
                    "username": str(v.get("username") or uid),
                    "mapping_follower_count": mfc,
                    "is_bot": bool(v.get("is_bot", False)),
                    "is_deleted": bool(v.get("is_deleted", False)),
                    "updated_at": _parse_cache_timestamp(v.get("updated_at")),
                }
    except Exception:
        pass
    return out


def save_mapper_radar_cache(cache: dict[int, dict], cache_path: Path | None = None) -> None:
    path = cache_path or MAPPER_CACHE_FILE
    serializable = {}
    for uid, v in cache.items():
        if not isinstance(v, dict):
            continue
        serializable[str(uid)] = {
            "id": int(v.get("id", uid)),
            "username": str(v.get("username") or uid),
            "mapping_follower_count": int(v.get("mapping_follower_count", 0) or 0),
            "is_bot": bool(v.get("is_bot", False)),
            "is_deleted": bool(v.get("is_deleted", False)),
            "updated_at": _parse_cache_timestamp(v.get("updated_at")) or time.time(),
        }
    tmp = path.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        safe_unlink(tmp)
        try:
            path.write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass


def clear_mapper_radar_cache(cache_path: Path | None = None) -> None:
    safe_unlink(cache_path or MAPPER_CACHE_FILE)


# ============================ downloaded_ids.txt 掃描與瘦身 ============================

def collect_disk_owned_ids(songs_dir: str, download_dir: Path) -> set[int]:
    owned: set[int] = set()
    folders = [download_dir]
    if songs_dir.strip():
        sp = Path(songs_dir.strip())
        if sp.exists() and sp.is_dir():
            folders.append(sp)
    id_re = re.compile(r"^(\d+)")
    for folder in folders:
        if not folder.exists():
            continue
        try:
            for item in folder.iterdir():
                m = id_re.match(item.name)
                if m:
                    owned.add(int(m.group(1)))
        except Exception:
            continue
    return owned


def collect_owned_ids(songs_dir: str, download_dir: Path, ignore_history_txt: bool = False) -> set[int]:
    owned = collect_disk_owned_ids(songs_dir, download_dir)
    if not ignore_history_txt and HISTORY_FILE.exists():
        for line in HISTORY_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.isdigit():
                owned.add(int(s))
    return owned


def append_downloaded_id(set_id: int) -> None:
    """寫入帳本前自動檢查去重，避免重複堆疊相同 ID"""
    existing: set[int] = set()
    if HISTORY_FILE.exists():
        for line in HISTORY_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.isdigit():
                existing.add(int(s))
    if set_id in existing:
        return
    with open(HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(f"{set_id}\n")


def scan_ledger_status(songs_dir: str, download_dir: Path) -> dict:
    disk_ids = collect_disk_owned_ids(songs_dir, download_dir)
    if not HISTORY_FILE.exists():
        return {
            "exists": False,
            "total_lines": 0,
            "unique_ids": set(),
            "duplicate_or_invalid": 0,
            "on_disk_ids": set(),
            "missing_from_disk_ids": set(),
            "disk_total": len(disk_ids),
        }
    raw_lines = HISTORY_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
    unique_ids: set[int] = set()
    dup_or_bad = 0
    for line in raw_lines:
        s = line.strip()
        if not s or not s.isdigit():
            dup_or_bad += 1
            continue
        sid = int(s)
        if sid in unique_ids:
            dup_or_bad += 1
        else:
            unique_ids.add(sid)
    return {
        "exists": True,
        "total_lines": len(raw_lines),
        "unique_ids": unique_ids,
        "duplicate_or_invalid": dup_or_bad,
        "on_disk_ids": unique_ids & disk_ids,
        "missing_from_disk_ids": unique_ids - disk_ids,
        "disk_total": len(disk_ids),
    }


def prune_ledger_file(mode: str, songs_dir: str, download_dir: Path) -> tuple[int, int]:
    """整理或刪減 downloaded_ids.txt（寫入前自動備份 .bak），回傳 (原行數, 新筆數)"""
    info = scan_ledger_status(songs_dir, download_dir)
    if not info["exists"]:
        return 0, 0
    old_total = info["total_lines"]
    if mode == "dedup":
        kept = sorted(info["unique_ids"])
    elif mode == "prune_missing":
        kept = sorted(info["on_disk_ids"])
    elif mode == "prune_owned":
        kept = sorted(info["missing_from_disk_ids"])
    else:
        raise ValueError(f"Unknown prune mode: {mode}")
    backup_file(HISTORY_FILE)
    HISTORY_FILE.write_text(("\n".join(str(x) for x in kept) + "\n") if kept else "", encoding="utf-8")
    return old_total, len(kept)


# ============================ 設定與多組方案管理 ============================

def default_config() -> dict:
    return {
        "lang": "zh",
        "modes": [3],
        "mania_keys": ["all"],
        "statuses": ["ranked", "loved"],
        "include_wip_pending": False,
        "min_stars": "6.5",
        "max_stars": "",
        "min_length": "",
        "max_length": "",
        "min_bpm": "",
        "max_bpm": "",
        "min_cs": "",
        "max_cs": "",
        "min_ar": "",
        "max_ar": "",
        "min_od": "",
        "max_od": "",
        "min_hp": "",
        "max_hp": "",
        "min_ln_ratio": "",
        "max_ln_ratio": "",
        "keyword": "",
        "advanced_expanded": False,
        "time_range": "all_past",
        "since_date": datetime.date.today().isoformat(),
        "sort_by": "ranked_desc",
        "max_downloads": "0",
        "max_pages": "300",
        "download_delay": "1.5",
        "no_video": True,
        "skip_owned": True,
        "ignore_history_txt": False,
        "auto_retry_failed": True,
        "auto_save_feedback": True,
        "prevent_sleep": True,
        "songs_dir": detect_default_songs_dir(),
        "download_dir": str(DEFAULT_DOWNLOAD_DIR),
        "oauth_client_id": "",
        "oauth_client_secret": "",
        "use_tested_mirror_priority": True,
        "search_mirror_order": list(DEFAULT_SEARCH_MIRRORS),
        "download_mirror_order": list(DEFAULT_DOWNLOAD_MIRRORS),
        "disabled_search_mirrors": [],
        "disabled_download_mirrors": [],
        "mirror_test_results": {},
        "named_presets": {},
        "active_preset": "builtin_daily",
    }


def _normalize_modes(raw) -> list[int]:
    out = []
    if isinstance(raw, dict):
        items = [k for k, v in raw.items() if v]
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    elif raw is not None:
        items = [raw]
    else:
        items = []
    label_map = {"std": 0, "osu": 0, "taiko": 1, "catch": 2, "fruits": 2, "ctb": 2, "mania": 3}
    for x in items:
        if isinstance(x, bool):
            continue
        if isinstance(x, int) and x in (0, 1, 2, 3):
            if x not in out:
                out.append(x)
            continue
        s = str(x).strip().lower()
        if s.isdigit() and int(s) in (0, 1, 2, 3):
            v = int(s)
            if v not in out:
                out.append(v)
        elif s in label_map and label_map[s] not in out:
            out.append(label_map[s])
    return out or [3]


def _normalize_statuses(raw) -> list[str]:
    valid = {"ranked", "loved", "qualified", "graveyard"}
    if isinstance(raw, dict):
        items = [k for k, v in raw.items() if v]
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    elif isinstance(raw, str):
        items = [raw]
    else:
        items = []
    out = []
    for x in items:
        s = str(x).strip().lower()
        if s in valid and s not in out:
            out.append(s)
    return out or ["ranked", "loved"]


def _normalize_mania_keys(raw) -> list[str]:
    if isinstance(raw, dict):
        items = [k for k, v in raw.items() if v]
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    elif raw is not None:
        items = [raw]
    else:
        items = []
    out = []
    for x in items:
        s = str(x).strip().lower().replace("k", "")
        if s in ("all", "全部"):
            s = "all"
        elif s in ("other", "其他"):
            s = "other"
        if s in MANIA_KEY_OPTIONS and s not in out:
            out.append(s)
    return out or ["all"]


def _sanitize_preset_dict(raw: dict) -> dict:
    """只保留方案專屬的篩選欄位，絕不混入譜師、API 金鑰或路徑"""
    base = default_config()
    out = {}
    for k in PRESET_FIELDS:
        out[k] = raw.get(k, base[k])
    out["modes"] = _normalize_modes(out["modes"])
    out["statuses"] = _normalize_statuses(out["statuses"])
    out["mania_keys"] = _normalize_mania_keys(out["mania_keys"])
    out["include_wip_pending"] = bool(out["include_wip_pending"])
    return out


def _format_history_entry(entry) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        parts = []
        for k in ("time", "timestamp", "date", "action", "type", "event", "summary", "message"):
            if entry.get(k) not in (None, ""):
                parts.append(str(entry[k]))
        if not parts:
            return json.dumps(entry, ensure_ascii=False)
        extra = []
        if entry.get("downloaded") is not None:
            extra.append(f"下載 {entry['downloaded']} 張")
        if entry.get("count") is not None:
            extra.append(f"{entry['count']} 張")
        return " | ".join(parts + extra)
    return str(entry)


def load_config() -> dict:
    cfg = default_config()
    legacy_mappers = ""
    legacy_single_preset = None
    if CONFIG_FILE.exists():
        try:
            loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                if "client_id" in loaded and not loaded.get("oauth_client_id"):
                    loaded["oauth_client_id"] = str(loaded["client_id"])
                if "client_secret" in loaded and not loaded.get("oauth_client_secret"):
                    loaded["oauth_client_secret"] = str(loaded["client_secret"])
                if "subscribed_mappers" in loaded:
                    legacy_mappers = str(loaded.pop("subscribed_mappers") or "")
                if "custom_preset" in loaded:
                    cp = loaded.pop("custom_preset")
                    if isinstance(cp, dict) and cp:
                        legacy_single_preset = cp
                loaded.pop("bulk_warn_threshold", None)
                if "modes" in loaded:
                    loaded["modes"] = _normalize_modes(loaded["modes"])
                if "statuses" in loaded:
                    loaded["statuses"] = _normalize_statuses(loaded["statuses"])
                if "mania_keys" in loaded:
                    loaded["mania_keys"] = _normalize_mania_keys(loaded["mania_keys"])
                cfg.update(loaded)
        except Exception:
            pass

    # 自動遷移舊版譜師清單至獨立檔
    load_subscribed_mappers(legacy_csv=legacy_mappers)

    # 正規化並遷移舊版單一 custom_preset 至 named_presets
    raw_presets = cfg.get("named_presets")
    clean_presets: dict[str, dict] = {}
    if isinstance(raw_presets, dict):
        for pname, pdata in raw_presets.items():
            pn = str(pname).strip()
            if pn and isinstance(pdata, dict):
                clean_presets[pn] = _sanitize_preset_dict(pdata)
    if legacy_single_preset and not clean_presets:
        clean_presets["自訂方案 1"] = _sanitize_preset_dict(legacy_single_preset)
    cfg["named_presets"] = clean_presets

    cfg["modes"] = _normalize_modes(cfg.get("modes"))
    cfg["statuses"] = _normalize_statuses(cfg.get("statuses"))
    cfg["mania_keys"] = _normalize_mania_keys(cfg.get("mania_keys"))
    _, delay_str, _ = clamp_download_delay(cfg.get("download_delay", str(MIN_DOWNLOAD_DELAY)))
    cfg["download_delay"] = delay_str
    if not isinstance(cfg.get("mirror_test_results"), dict):
        cfg["mirror_test_results"] = {}
    if not isinstance(cfg.get("disabled_search_mirrors"), list):
        cfg["disabled_search_mirrors"] = []
    else:
        cfg["disabled_search_mirrors"] = [m for m in cfg["disabled_search_mirrors"] if m in DEFAULT_SEARCH_MIRRORS]
    if not isinstance(cfg.get("disabled_download_mirrors"), list):
        cfg["disabled_download_mirrors"] = []
    else:
        cfg["disabled_download_mirrors"] = [m for m in cfg["disabled_download_mirrors"] if m in DEFAULT_DOWNLOAD_MIRRORS]
    for key, defaults in (
        ("search_mirror_order", DEFAULT_SEARCH_MIRRORS),
        ("download_mirror_order", DEFAULT_DOWNLOAD_MIRRORS),
    ):
        raw_list = cfg.get(key, [])
        if not isinstance(raw_list, list):
            raw_list = []
        cur = [m for m in raw_list if m in defaults]
        for d in defaults:
            if d not in cur:
                cur.append(d)
        cfg[key] = cur
    return cfg


def save_config(cfg: dict) -> None:
    clean = dict(cfg)
    _, delay_str, _ = clamp_download_delay(clean.get("download_delay", str(MIN_DOWNLOAD_DELAY)))
    clean["download_delay"] = delay_str
    clean.pop("subscribed_mappers", None)
    clean.pop("custom_preset", None)
    clean.pop("bulk_warn_threshold", None)
    CONFIG_FILE.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")


def load_state() -> dict:
    base = {"last_open": "", "prev_open": "", "last_download": "", "history": []}
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                base.update(data)
        except Exception:
            pass
    for k in ("last_open", "prev_open", "last_download"):
        if base.get(k) is None:
            base[k] = ""
        elif not isinstance(base[k], str):
            base[k] = str(base[k])
    raw_hist = base.get("history")
    if isinstance(raw_hist, list):
        base["history"] = [_format_history_entry(item) for item in raw_hist]
    else:
        base["history"] = []
    return base


def save_state(state: dict) -> None:
    if isinstance(state.get("history"), list) and len(state["history"]) > 80:
        state["history"] = state["history"][-80:]
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


# ============================ 篩選與解析工具 ============================

def safe_filename(text: str, max_len: int = 120) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(text)).strip(" .")
    return (cleaned or "beatmap")[:max_len]


def parse_optional_float(val: str, name: str, lo=None, hi=None):
    s = str(val or "").strip()
    if not s:
        return None
    try:
        num = float(s)
    except ValueError:
        raise ValueError(f"{name} 必須是數字（目前為：{s}）")
    if lo is not None and num < lo:
        raise ValueError(f"{name} 不可小於 {lo}")
    if hi is not None and num > hi:
        raise ValueError(f"{name} 不可大於 {hi}")
    return num


def parse_optional_int(val: str, name: str, lo=None, hi=None):
    s = str(val or "").strip()
    if not s:
        return None
    try:
        num = int(s)
    except ValueError:
        raise ValueError(f"{name} 必須是整數（目前為：{s}）")
    if lo is not None and num < lo:
        raise ValueError(f"{name} 不可小於 {lo}")
    if hi is not None and num > hi:
        raise ValueError(f"{name} 不可大於 {hi}")
    return num


def extract_beatmapset_ids_from_text(text: str) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    url_patterns = [
        re.compile(r"beatmapsets/(\d+)", re.IGNORECASE),
        re.compile(r"osu\.ppy\.sh/s/(\d+)", re.IGNORECASE),
        re.compile(r"/d/(\d+)", re.IGNORECASE),
    ]
    for pat in url_patterns:
        for m in pat.finditer(text):
            sid = int(m.group(1))
            if sid not in seen:
                seen.add(sid)
                ids.append(sid)
    for line in text.splitlines():
        clean_line = re.sub(r"https?://\S+", " ", line)
        for token in re.findall(r"\b(\d{1,9})\b", clean_line):
            sid = int(token)
            if sid > 0 and sid not in seen:
                seen.add(sid)
                ids.append(sid)
    return ids


def parse_beatmapset_date(bset: dict) -> datetime.datetime | None:
    for field in ("ranked_date", "approved_date", "last_updated", "submitted_date"):
        val = bset.get(field)
        if not val:
            continue
        if isinstance(val, (int, float)):
            try:
                return datetime.datetime.utcfromtimestamp(val)
            except Exception:
                continue
        s = str(val).strip()
        if not s:
            continue
        try:
            s_norm = s.replace("Z", "+00:00")
            dt = datetime.datetime.fromisoformat(s_norm)
            if dt.tzinfo is not None:
                dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
            return dt
        except Exception:
            try:
                return datetime.datetime.strptime(s[:10], "%Y-%m-%d")
            except Exception:
                continue
    return None


def compute_mania_ln_ratio(bm: dict) -> float | None:
    c_raw = bm.get("count_circles")
    s_raw = bm.get("count_sliders")
    if c_raw is None or s_raw is None:
        return None
    try:
        circles = int(c_raw)
        sliders = int(s_raw)
    except (TypeError, ValueError):
        return None
    total = circles + sliders
    if total <= 0:
        return None
    return (sliders / total) * 100.0


def get_bm_mode_int(bm: dict) -> int:
    if bm.get("mode_int") is not None:
        try:
            return int(bm["mode_int"])
        except (TypeError, ValueError):
            pass
    m = str(bm.get("mode", "")).lower()
    return MODE_NAME_TO_INT.get(m, 0)


def check_mania_keys_match(cs_val: float, selected_keys: list[str]) -> bool:
    if not selected_keys or "all" in selected_keys:
        return True
    key_int = int(round(cs_val))
    if str(key_int) in selected_keys:
        return True
    if "other" in selected_keys and (key_int < 4 or key_int > 9):
        return True
    return False


def match_beatmap_difficulty(bm: dict, filters: dict) -> tuple[bool, dict]:
    mode_int = get_bm_mode_int(bm)
    if mode_int not in filters["modes"]:
        return False, {}

    try:
        star = float(bm.get("difficulty_rating", 0.0) or 0.0)
    except (TypeError, ValueError):
        star = 0.0
    if filters["min_stars"] is not None and star < filters["min_stars"]:
        return False, {}
    if filters["max_stars"] is not None and star > filters["max_stars"]:
        return False, {}

    length = bm.get("total_length")
    if length is None:
        length = bm.get("hit_length")
    try:
        length_val = float(length) if length is not None else None
    except (TypeError, ValueError):
        length_val = None
    if filters["min_length"] is not None and (length_val is None or length_val < filters["min_length"]):
        return False, {}
    if filters["max_length"] is not None and (length_val is None or length_val > filters["max_length"]):
        return False, {}

    bpm_raw = bm.get("bpm")
    try:
        bpm_val = float(bpm_raw) if bpm_raw is not None else None
    except (TypeError, ValueError):
        bpm_val = None
    if filters["min_bpm"] is not None and (bpm_val is None or bpm_val < filters["min_bpm"]):
        return False, {}
    if filters["max_bpm"] is not None and (bpm_val is None or bpm_val > filters["max_bpm"]):
        return False, {}

    def _num(key):
        v = bm.get(key)
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    cs_val = _num("cs")
    ar_val = _num("ar")
    od_val = _num("accuracy") if bm.get("accuracy") is not None else _num("od")
    hp_val = _num("drain") if bm.get("drain") is not None else _num("hp")

    ln_ratio = None
    if mode_int == 3:
        if cs_val is not None and not check_mania_keys_match(cs_val, filters["mania_keys"]):
            return False, {}
        ln_ratio = compute_mania_ln_ratio(bm)
        if filters["min_ln_ratio"] is not None and (ln_ratio is None or ln_ratio < filters["min_ln_ratio"]):
            return False, {}
        if filters["max_ln_ratio"] is not None and (ln_ratio is None or ln_ratio > filters["max_ln_ratio"]):
            return False, {}
    else:
        if filters["min_cs"] is not None and (cs_val is None or cs_val < filters["min_cs"]):
            return False, {}
        if filters["max_cs"] is not None and (cs_val is None or cs_val > filters["max_cs"]):
            return False, {}

    if mode_int in (0, 2):
        if filters["min_ar"] is not None and (ar_val is None or ar_val < filters["min_ar"]):
            return False, {}
        if filters["max_ar"] is not None and (ar_val is None or ar_val > filters["max_ar"]):
            return False, {}

    if filters["min_od"] is not None and (od_val is None or od_val < filters["min_od"]):
        return False, {}
    if filters["max_od"] is not None and (od_val is None or od_val > filters["max_od"]):
        return False, {}
    if filters["min_hp"] is not None and (hp_val is None or hp_val < filters["min_hp"]):
        return False, {}
    if filters["max_hp"] is not None and (hp_val is None or hp_val > filters["max_hp"]):
        return False, {}

    return True, {
        "mode_int": mode_int,
        "star": star,
        "cs": cs_val,
        "ar": ar_val,
        "od": od_val,
        "hp": hp_val,
        "bpm": bpm_val,
        "length": length_val,
        "ln_ratio": ln_ratio,
        "version": str(bm.get("version", "")),
    }


def evaluate_beatmapset(bset: dict, filters: dict) -> dict | None:
    parent_bpm = bset.get("bpm")
    best_match = None
    for bm in bset.get("beatmaps") or []:
        bm_copy = bm if bm.get("bpm") is not None else {**bm, "bpm": parent_bpm}
        ok, info = match_beatmap_difficulty(bm_copy, filters)
        if ok and (best_match is None or info["star"] > best_match["star"]):
            best_match = info
    if best_match is None:
        return None

    kw = filters.get("keyword", "").strip().lower()
    if kw:
        haystack = " ".join(
            str(bset.get(k, "") or "")
            for k in ("artist", "artist_unicode", "title", "title_unicode", "creator", "tags", "source")
        ).lower()
        for token in kw.split():
            if token not in haystack:
                return None

    dt = parse_beatmapset_date(bset)
    return {
        "id": int(bset["id"]),
        "artist": str(bset.get("artist", "Unknown")),
        "title": str(bset.get("title", "Unknown")),
        "creator": str(bset.get("creator", "Unknown")),
        "status": format_status_label(bset.get("status", "")),
        "date_str": dt.strftime("%Y-%m-%d") if dt else "----",
        "dt": dt,
        "best": best_match,
    }


def build_official_search_query(filters: dict, mode_int: int, creator: str = "") -> str:
    tokens = []
    if creator:
        tokens.append(f'creator="{creator}"')
    if filters.get("keyword"):
        tokens.append(filters["keyword"].strip())
    if filters["min_stars"] is not None:
        tokens.append(f"stars>={filters['min_stars']:g}")
    if filters["max_stars"] is not None:
        tokens.append(f"stars<={filters['max_stars']:g}")
    if filters["min_bpm"] is not None:
        tokens.append(f"bpm>={filters['min_bpm']:g}")
    if filters["max_bpm"] is not None:
        tokens.append(f"bpm<={filters['max_bpm']:g}")
    if filters["min_length"] is not None:
        tokens.append(f"length>={filters['min_length']:g}")
    if filters["max_length"] is not None:
        tokens.append(f"length<={filters['max_length']:g}")
    if filters["min_od"] is not None:
        tokens.append(f"od>={filters['min_od']:g}")
    if filters["max_od"] is not None:
        tokens.append(f"od<={filters['max_od']:g}")
    if filters["min_hp"] is not None:
        tokens.append(f"hp>={filters['min_hp']:g}")
    if filters["max_hp"] is not None:
        tokens.append(f"hp<={filters['max_hp']:g}")

    if mode_int == 3:
        keys = [k for k in filters["mania_keys"] if k not in ("all", "other")]
        if "all" not in filters["mania_keys"] and "other" not in filters["mania_keys"] and len(keys) == 1:
            tokens.append(f"keys={keys[0]}")
    else:
        if filters["min_cs"] is not None:
            tokens.append(f"cs>={filters['min_cs']:g}")
        if filters["max_cs"] is not None:
            tokens.append(f"cs<={filters['max_cs']:g}")
    if mode_int in (0, 2):
        if filters["min_ar"] is not None:
            tokens.append(f"ar>={filters['min_ar']:g}")
        if filters["max_ar"] is not None:
            tokens.append(f"ar<={filters['max_ar']:g}")

    return " ".join(tokens).strip()


def _is_cloudflare_html(text: str) -> bool:
    low = (text or "").lower()
    return (
        "<title>just a moment" in low
        or "cf-browser-verification" in low
        or "challenge-platform" in low
        or ("<html" in low and "cloudflare" in low)
        or low.lstrip().startswith("<!doctype html")
        or low.lstrip().startswith("<html")
    )


def _summarize_api_error(code: int, reason: str, body: str) -> str:
    if _is_cloudflare_html(body):
        return f"HTTP {code}（被 Cloudflare 防護攔截；若使用 VPN/代理請暫時關閉，或改用下方鏡像站搜尋）"
    if body:
        try:
            j = json.loads(body)
            if isinstance(j, dict):
                detail = j.get("message") or j.get("error_description") or j.get("error") or ""
                if detail:
                    if code == 401:
                        return f"HTTP 401（金鑰驗證失敗：{detail}，請確認 Client ID / Secret 沒貼錯）"
                    return f"HTTP {code}（{detail}）"
        except Exception:
            pass
    if code == 401:
        return "HTTP 401（Client ID 或 Client Secret 錯誤，請回官網檢查或重置 Secret）"
    snippet = re.sub(r"\s+", " ", (body or "")).strip()[:120]
    return f"HTTP {code} {reason} {snippet}".strip()


# ============================ 網路核心（API v2 + 429 重試 + 智慧防卡死鏡像） ============================

class OsuApiClient:
    DOWNLOAD_CHUNK_TIMEOUT = 12.0
    DOWNLOAD_TOTAL_TIMEOUT = 45.0
    MIRROR_TEST_TIMEOUT = 15

    def __init__(self, cfg: dict, log_fn=None):
        self.cfg = cfg
        self.log = log_fn or (lambda msg: None)
        self._token = None
        self._token_expire = 0.0
        self._use_curl_official = False
        self._curl_search_mirrors: set[str] = set()
        self._curl_download_mirrors: set[str] = set()
        self.session_dead_search: set[str] = set()
        self.session_dead_download: set[str] = set()
        self.session_demoted_download: list[str] = []
        self._stall_counts: dict[str, int] = {}
        self._active_lock = threading.Lock()
        self._active_resp = None
        self._active_proc: subprocess.Popen | None = None

    @staticmethod
    def _win_no_window_flags() -> int:
        if sys.platform.startswith("win") and hasattr(subprocess, "CREATE_NO_WINDOW"):
            return subprocess.CREATE_NO_WINDOW
        return 0

    @staticmethod
    def _terminate_proc(proc: subprocess.Popen | None) -> None:
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        pass
            else:
                try:
                    proc.wait(timeout=1)
                except Exception:
                    pass
        except Exception:
            pass
        for pipe in (getattr(proc, "stdout", None), getattr(proc, "stderr", None)):
            if pipe is not None:
                try:
                    pipe.close()
                except Exception:
                    pass

    def abort_active_transfer(self) -> None:
        with self._active_lock:
            resp = self._active_resp
            self._active_resp = None
            proc = self._active_proc
            self._active_proc = None
        if resp is not None:
            try:
                raw_fp = getattr(resp, "fp", None)
                if raw_fp is not None:
                    raw_sock = getattr(raw_fp, "raw", None)
                    sock = getattr(raw_sock, "_sock", None) if raw_sock is not None else None
                    if sock is not None:
                        try:
                            sock.close()
                        except Exception:
                            pass
                resp.close()
            except Exception:
                pass
        if proc is not None:
            self._terminate_proc(proc)

    def _headers(self, extra: dict | None = None) -> dict:
        h = {"User-Agent": BROWSER_UA, "Accept": "application/json, */*;q=0.8"}
        if extra:
            h.update(extra)
        return h

    def _official_headers(self, extra: dict | None = None) -> dict:
        h = {
            "User-Agent": OFFICIAL_API_UA,
            "Accept": "application/json",
            "x-api-version": "20220705",
        }
        if extra:
            h.update(extra)
        return h

    def _curl_request(
        self,
        url: str,
        method: str = "GET",
        headers: dict | None = None,
        body_bytes: bytes | None = None,
        timeout: int = 20,
        follow_redirects: bool = True,
    ) -> tuple[int, str]:
        curl_exe = shutil.which("curl.exe") or shutil.which("curl")
        if not curl_exe:
            raise RuntimeError("系統找不到 curl 工具")
        cmd = [curl_exe, "-sS"]
        if follow_redirects:
            cmd.append("-L")
        cmd.extend(["--connect-timeout", str(min(timeout, 12)), "--max-time", str(timeout), "-X", method, "-w", "\n%{http_code}"])
        for k, v in (headers or {}).items():
            cmd.extend(["-H", f"{k}: {v}"])
        if body_bytes is not None:
            cmd.extend(["--data-binary", "@-"])
        cmd.append(url)
        run_kwargs = {"input": body_bytes, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": timeout + 5}
        flags = self._win_no_window_flags()
        if flags:
            run_kwargs["creationflags"] = flags
        proc = subprocess.run(cmd, **run_kwargs)
        out = proc.stdout.decode("utf-8", errors="replace")
        if proc.returncode != 0 and not out.strip():
            err_txt = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"curl 連線失敗：{err_txt or proc.returncode}")
        lines = out.rsplit("\n", 1)
        if len(lines) == 2 and lines[1].strip().isdigit():
            return int(lines[1].strip()), lines[0]
        return 0, out

    @staticmethod
    def _curl_read_http_headers(
        stream, stop_event: threading.Event | None = None, deadline: float | None = None
    ) -> tuple[int, bytes]:
        """解析 curl -sSL -D - 的回應標頭（自動跳過 1xx / 3xx 轉址與代理 CONNECT 標頭），回傳 (status_code, 剩餘 body bytes)"""
        buf = b""
        while True:
            if stop_event and stop_event.is_set():
                return 0, b""
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("讀取回應標頭逾時")
            sep_idx = buf.find(b"\r\n\r\n")
            if sep_idx == -1:
                if len(buf) > 65536:
                    return 0, buf
                chunk = stream.read(512)
                if not chunk:
                    return 0, buf
                buf += chunk
                continue
            hdr_block = buf[:sep_idx]
            rest = buf[sep_idx + 4 :]
            first_line = hdr_block.split(b"\r\n", 1)[0].decode("ascii", errors="ignore").strip()
            parts = first_line.split()
            code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
            is_proxy_connect = "connection established" in first_line.lower()
            if is_proxy_connect or (100 <= code < 200) or code in (301, 302, 303, 307, 308):
                buf = rest
                continue
            return code, rest

    def _curl_probe_download(self, url: str, headers: dict, timeout: int = 15) -> tuple[int, bytes, str]:
        """使用 curl.exe (-L) 串流讀前 64 bytes 驗證 OSZ 檔頭後立即關閉連線"""
        curl_exe = shutil.which("curl.exe") or shutil.which("curl")
        if not curl_exe:
            raise RuntimeError("系統找不到 curl 工具")
        cmd = [
            curl_exe,
            "-sSL",
            "-D",
            "-",
            "--connect-timeout",
            str(min(timeout, 12)),
            "--max-time",
            str(timeout),
        ]
        for k, v in (headers or {}).items():
            cmd.extend(["-H", f"{k}: {v}"])
        cmd.append(url)
        popen_kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        flags = self._win_no_window_flags()
        if flags:
            popen_kwargs["creationflags"] = flags
        proc = subprocess.Popen(cmd, **popen_kwargs)
        code = 0
        sample = b""
        err_txt = ""
        try:
            deadline = time.monotonic() + timeout
            code, leftover = self._curl_read_http_headers(proc.stdout, deadline=deadline)
            sample = leftover[:64]
            while len(sample) < 64 and time.monotonic() < deadline:
                chunk = proc.stdout.read(64 - len(sample))
                if not chunk:
                    break
                sample += chunk
            if code == 0 and proc.stderr is not None:
                try:
                    err_txt = proc.stderr.read(200).decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
        finally:
            self._terminate_proc(proc)
        return code, sample, err_txt

    def _request_official_json(
        self,
        url: str,
        method: str = "GET",
        headers: dict | None = None,
        body_bytes: bytes | None = None,
        timeout: int = 20,
        stop_event: threading.Event | None = None,
    ) -> tuple[int, dict | list | None, str]:
        """向官方 API 送出請求；支援 Cloudflare HTTP/2 自動備援、HTTP 429 冷卻重試與暫時性網路逾時自動重試（最多 3 次）"""
        req_headers = self._official_headers(headers)
        allow_redir = method.upper() == "GET"
        transient_excs = (
            TimeoutError,
            socket.timeout,
            urllib.error.URLError,
            http.client.HTTPException,
            ConnectionError,
            OSError,
            subprocess.TimeoutExpired,
        )

        def _single_attempt() -> tuple[int, str, str]:
            if not self._use_curl_official:
                req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method=method)
                try:
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        return resp.getcode(), "OK", resp.read().decode("utf-8", errors="replace")
                except urllib.error.HTTPError as e:
                    ebody = ""
                    try:
                        ebody = e.read().decode("utf-8", errors="replace")
                    except Exception:
                        pass
                    if e.code in (403, 503) and _is_cloudflare_html(ebody):
                        try:
                            c_code, c_raw = self._curl_request(
                                url, method, req_headers, body_bytes, timeout, follow_redirects=allow_redir
                            )
                            if 200 <= c_code < 300:
                                self._use_curl_official = True
                                self.log("[官網 API] 已自動切換為系統原生 HTTP/2 通道連線成功。")
                            return c_code, "", c_raw
                        except Exception:
                            return e.code, str(e.reason), ebody
                    return e.code, str(e.reason), ebody
            else:
                c_code, c_raw = self._curl_request(
                    url, method, req_headers, body_bytes, timeout, follow_redirects=allow_redir
                )
                return c_code, "", c_raw

        last_err = ""
        for attempt in range(4):
            if stop_event and stop_event.is_set():
                return 0, None, "使用者中止"
            try:
                code, reason, raw = _single_attempt()
            except transient_excs as net_err:
                if stop_event and stop_event.is_set():
                    return 0, None, "使用者中止"
                last_err = str(net_err)
                if attempt < 3:
                    wait_sec = 2 + attempt  # 2s, 3s, 4s
                    self.log(
                        f"[連線重試] 官網 API 暫時逾時或連線中斷（{last_err[:60]}），"
                        f"等待 {wait_sec} 秒後自動重試（第 {attempt + 1}/3 次）..."
                    )
                    if _interruptible_sleep(wait_sec, stop_event):
                        return 0, None, "使用者中止"
                    continue
                return 0, None, f"網路連線逾時或中斷（已重試 3 次仍失敗：{last_err}）"
            except RuntimeError as rt_err:
                if stop_event and stop_event.is_set():
                    return 0, None, "使用者中止"
                last_err = str(rt_err)
                if attempt < 3 and "curl" in last_err.lower():
                    wait_sec = 2 + attempt
                    self.log(
                        f"[連線重試] curl 請求暫時失敗（{last_err[:60]}），"
                        f"等待 {wait_sec} 秒後自動重試（第 {attempt + 1}/3 次）..."
                    )
                    if _interruptible_sleep(wait_sec, stop_event):
                        return 0, None, "使用者中止"
                    continue
                return 0, None, last_err

            if 200 <= code < 300:
                try:
                    return code, json.loads(raw), ""
                except Exception:
                    return code, None, _summarize_api_error(code, reason, raw)
            if code == 429 and attempt < 3:
                wait_sec = 5 * (attempt + 1)
                self.log(f"[頻率冷卻] 官網 API 觸發限流 (HTTP 429)，等待 {wait_sec} 秒後自動重試（第 {attempt + 1}/3 次）...")
                if _interruptible_sleep(wait_sec, stop_event):
                    return 0, None, "使用者中止"
                continue
            if code in (502, 503, 504) and attempt < 3:
                wait_sec = 2 + attempt
                self.log(f"[連線重試] 官網 API 暫時回傳 HTTP {code}，等待 {wait_sec} 秒後自動重試（第 {attempt + 1}/3 次）...")
                if _interruptible_sleep(wait_sec, stop_event):
                    return 0, None, "使用者中止"
                continue
            return code, None, _summarize_api_error(code, reason, raw)
        return 0, None, last_err or "HTTP 429（請求過於頻繁，請稍候再試）"

    def has_oauth_keys(self) -> bool:
        return bool(str(self.cfg.get("oauth_client_id", "")).strip() and str(self.cfg.get("oauth_client_secret", "")).strip())

    def get_oauth_token(self, force_refresh: bool = False) -> tuple[str | None, str]:
        cid = str(self.cfg.get("oauth_client_id", "")).strip()
        sec = str(self.cfg.get("oauth_client_secret", "")).strip()
        if not cid or not sec:
            return None, "未填寫 Client ID 或 Client Secret"
        if not force_refresh and self._token and time.time() < self._token_expire - 60:
            return self._token, "OK"
        cid_val = int(cid) if cid.isdigit() else cid
        payload_bytes = json.dumps(
            {"client_id": cid_val, "client_secret": sec, "grant_type": "client_credentials", "scope": "public"}
        ).encode("utf-8")
        try:
            code, data, err = self._request_official_json(
                "https://osu.ppy.sh/oauth/token",
                method="POST",
                headers={"Content-Type": "application/json"},
                body_bytes=payload_bytes,
                timeout=15,
            )
            if err or not isinstance(data, dict):
                return None, err or f"HTTP {code} 驗證失敗"
            tok = data.get("access_token")
            exp = int(data.get("expires_in", 3600))
            if not tok:
                return None, "回傳資料缺少 access_token"
            self._token = tok
            self._token_expire = time.time() + exp
            return tok, "OK"
        except Exception as e:
            return None, str(e)

    def search_official_page(
        self,
        mode_int: int,
        status_str: str,
        query: str,
        sort_by: str,
        cursor_string: str | None = None,
        stop_event: threading.Event | None = None,
    ) -> tuple[list[dict], str | None, int | None]:
        """回傳 (beatmapsets, next_cursor, server_total)"""
        tok, err = self.get_oauth_token()
        if not tok:
            raise RuntimeError(f"官方 API 驗證失敗：{err}")
        params = {"m": str(mode_int), "s": status_str, "sort": sort_by}
        if query:
            params["q"] = query
        if cursor_string:
            params["cursor_string"] = cursor_string
        url = "https://osu.ppy.sh/api/v2/beatmapsets/search?" + urllib.parse.urlencode(params)
        code, data, err = self._request_official_json(
            url, method="GET", headers={"Authorization": f"Bearer {tok}"}, timeout=20, stop_event=stop_event
        )
        if err or not isinstance(data, dict):
            raise RuntimeError(err or f"官方 API 查詢失敗 (HTTP {code})")
        total_raw = data.get("total")
        total_int = int(total_raw) if isinstance(total_raw, int) else None
        return data.get("beatmapsets") or [], data.get("cursor_string"), total_int

    def get_active_search_mirrors(self) -> list[str]:
        order = list(self.cfg.get("search_mirror_order", DEFAULT_SEARCH_MIRRORS))
        use_prio = bool(self.cfg.get("use_tested_mirror_priority", True))
        disabled = set(self.cfg.get("disabled_search_mirrors", [])) if use_prio else set()
        active = [m for m in order if m not in disabled and m not in self.session_dead_search]
        if not active:
            active = [m for m in order if m not in self.session_dead_search]
        return active

    def get_active_download_mirrors(self) -> list[str]:
        order = list(self.cfg.get("download_mirror_order", DEFAULT_DOWNLOAD_MIRRORS))
        use_prio = bool(self.cfg.get("use_tested_mirror_priority", True))
        disabled = set(self.cfg.get("disabled_download_mirrors", [])) if use_prio else set()
        normal = [
            m
            for m in order
            if m not in disabled and m not in self.session_dead_download and m not in self.session_demoted_download
        ]
        demoted = [
            m
            for m in self.session_demoted_download
            if m in order and m not in disabled and m not in self.session_dead_download
        ]
        active = normal + demoted
        if not active:
            active = [m for m in order if m not in self.session_dead_download]
        return active

    def _demote_or_skip_download_mirror(self, mirror: str, reason: str) -> None:
        self._stall_counts[mirror] = self._stall_counts.get(mirror, 0) + 1
        cnt = self._stall_counts[mirror]
        if cnt >= 2:
            self.session_dead_download.add(mirror)
            self.log(f"  [鏡像停用] {mirror} 已連續卡頓/失敗 {cnt} 次（{reason}），本次剩餘下載將自動跳過它。")
        else:
            if mirror not in self.session_demoted_download:
                self.session_demoted_download.append(mirror)
            self.log(f"  [鏡像降級] {mirror} 回應過慢或異常（{reason}），已自動移至備援順位並立即切換下一個站點。")

    def _build_mirror_search_url(
        self, mirror: str, mode_int: int, status_str: str, page: int, query: str, sort_by: str
    ) -> str:
        status_int = STATUS_TO_INT.get(status_str, 1)
        offset = page * 100
        sort_map_mino = {
            "ranked_desc": "ranked_date:desc",
            "difficulty_desc": "difficulty_rating:desc",
            "favourites_desc": "favourite_count:desc",
            "plays_desc": "play_count:desc",
        }
        if mirror == "osu.direct":
            params = {"amount": "100", "offset": str(offset), "status": str(status_int), "mode": str(mode_int)}
            if query:
                params["query"] = query
            return "https://osu.direct/api/v2/search?" + urllib.parse.urlencode(params)
        if mirror == "catboy.best":
            params = {
                "limit": "100",
                "offset": str(offset),
                "status": str(status_int),
                "mode": str(mode_int),
                "sort": sort_map_mino.get(sort_by, "ranked_date:desc"),
            }
            if query:
                params["query"] = query
            return "https://catboy.best/api/v2/search?" + urllib.parse.urlencode(params)
        raise ValueError(f"Unknown mirror: {mirror}")

    @staticmethod
    def _parse_mirror_search_json(raw: str) -> list[dict]:
        data = json.loads(raw)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for k in ("beatmapsets", "data", "sets"):
                if isinstance(data.get(k), list):
                    return data[k]
        return []

    def search_mirror_page(
        self, mode_int: int, status_str: str, page: int, query: str, sort_by: str
    ) -> tuple[list[dict], str]:
        mirrors = self.get_active_search_mirrors()
        if not mirrors:
            raise RuntimeError("所有搜尋鏡像站目前皆不可用，請到「設定與帳本」檢測鏡像或綁定官網 API v2。")
        last_err = None
        dead_codes = (403, 404, 429, 500, 502, 503, 504, 520, 521, 522, 525, 530)
        for mirror in mirrors:
            url = self._build_mirror_search_url(mirror, mode_int, status_str, page, query, sort_by)
            req_headers = self._headers()
            if mirror in self._curl_search_mirrors:
                try:
                    c_code, c_raw = self._curl_request(
                        url, method="GET", headers=req_headers, timeout=15, follow_redirects=True
                    )
                    if 200 <= c_code < 300:
                        return self._parse_mirror_search_json(c_raw), mirror
                    last_err = f"{mirror}: HTTP {c_code}"
                    if c_code in dead_codes:
                        self.session_dead_search.add(mirror)
                        self.log(f"[鏡像略過] {mirror} (HTTP/2) 回傳 HTTP {c_code}，本次執行將自動跳過它，改用下一個可用站點。")
                    else:
                        self.log(f"[警告] {last_err}")
                except Exception as e:
                    last_err = f"{mirror}: {e}"
                    self.session_dead_search.add(mirror)
                    self.log(f"[鏡像略過] {mirror} (HTTP/2) 連線異常（{e}），本次執行將自動跳過它。")
                continue
            try:
                req = urllib.request.Request(url, headers=req_headers)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    return self._parse_mirror_search_json(raw), mirror
            except urllib.error.HTTPError as e:
                ebody = ""
                try:
                    ebody = e.read().decode("utf-8", errors="replace")
                except Exception:
                    pass
                if e.code in (403, 503) and (e.code == 403 or _is_cloudflare_html(ebody)):
                    try:
                        c_code, c_raw = self._curl_request(
                            url, method="GET", headers=req_headers, timeout=15, follow_redirects=True
                        )
                        if 200 <= c_code < 300:
                            items = self._parse_mirror_search_json(c_raw)
                            self._curl_search_mirrors.add(mirror)
                            self.log(f"[鏡像搜尋] {mirror} 遇 HTTP {e.code}，已自動切換系統 curl (HTTP/2) 通道成功。")
                            return items, mirror
                        last_err = f"{mirror}: HTTP {c_code}"
                        if c_code in dead_codes:
                            self.session_dead_search.add(mirror)
                            self.log(f"[鏡像略過] {mirror} 切換 curl 後仍回傳 HTTP {c_code}，本次將自動跳過它。")
                        continue
                    except Exception:
                        pass
                last_err = f"{mirror}: HTTP {e.code} {e.reason}"
                if e.code in dead_codes:
                    self.session_dead_search.add(mirror)
                    self.log(f"[鏡像略過] {mirror} 回傳 HTTP {e.code}，本次執行將自動跳過它，改用下一個可用站點。")
                else:
                    self.log(f"[警告] {last_err}")
            except Exception as e:
                last_err = f"{mirror}: {e}"
                self.session_dead_search.add(mirror)
                self.log(f"[鏡像略過] {mirror} 連線異常（{e}），本次執行將自動跳過它。")
        raise RuntimeError(f"所有可用鏡像站搜尋皆失敗（最後錯誤：{last_err}）")

    def _build_download_url(self, mirror: str, set_id: int, no_video: bool) -> str:
        if mirror == "beatconnect.io":
            return f"https://beatconnect.io/b/{set_id}/"
        if mirror == "osu.direct":
            return f"https://osu.direct/api/d/{set_id}n" if no_video else f"https://osu.direct/api/d/{set_id}"
        if mirror == "mirror.nekoha.moe":
            return f"https://mirror.nekoha.moe/d/{set_id}n" if no_video else f"https://mirror.nekoha.moe/d/{set_id}"
        if mirror == "osudl.org":
            return f"https://osudl.org/s/{set_id}"
        if mirror == "SayoBot":
            return (
                f"https://dl.sayobot.cn/beatmaps/download/novideo/{set_id}"
                if no_video
                else f"https://dl.sayobot.cn/beatmaps/download/full/{set_id}"
            )
        raise ValueError(f"Unknown download mirror: {mirror}")

    def _download_osz_via_curl(
        self,
        mirror: str,
        url: str,
        save_path: Path,
        tmp_path: Path,
        stop_event: threading.Event | None = None,
    ) -> tuple[bool, str, int]:
        """透過 Windows 內建 curl.exe (HTTP/2 + -L + 防卡死逾時) 串流下載 .osz，支援即時中斷並釋放檔案鎖後清除 .tmp"""
        curl_exe = shutil.which("curl.exe") or shutil.which("curl")
        if not curl_exe:
            return False, f"{mirror}: 系統找不到 curl 工具", 0

        cmd = [
            curl_exe,
            "-sSL",
            "-D",
            "-",
            "--connect-timeout",
            str(int(self.DOWNLOAD_CHUNK_TIMEOUT)),
            "--speed-time",
            str(int(self.DOWNLOAD_CHUNK_TIMEOUT)),
            "--speed-limit",
            "1024",
            "--max-time",
            str(int(self.DOWNLOAD_TOTAL_TIMEOUT)),
        ]
        for k, v in self._headers().items():
            cmd.extend(["-H", f"{k}: {v}"])
        cmd.append(url)

        popen_kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        flags = self._win_no_window_flags()
        if flags:
            popen_kwargs["creationflags"] = flags

        proc: subprocess.Popen | None = None
        t_start = time.monotonic()
        deadline = t_start + self.DOWNLOAD_TOTAL_TIMEOUT
        code = 0
        need_cleanup_tmp = True
        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)
            with self._active_lock:
                self._active_proc = proc

            code, leftover = self._curl_read_http_headers(proc.stdout, stop_event=stop_event, deadline=deadline)
            if stop_event and stop_event.is_set():
                return False, "使用者中止", 0
            if code == 0:
                err_txt = ""
                try:
                    proc.wait(timeout=2)
                    if proc.stderr is not None:
                        err_txt = proc.stderr.read(200).decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
                return False, f"{mirror}: curl 連線異常（{err_txt or '無回應'}）", 0
            if not (200 <= code < 300):
                return False, f"{mirror}: HTTP {code}", code

            first = leftover
            while len(first) < 4:
                if stop_event and stop_event.is_set():
                    return False, "使用者中止", 0
                if time.monotonic() > deadline:
                    raise TimeoutError(f"超過 {int(self.DOWNLOAD_TOTAL_TIMEOUT)} 秒仍未收到檔頭")
                more = proc.stdout.read(8192)
                if not more:
                    break
                first += more

            if stop_event and stop_event.is_set():
                return False, "使用者中止", 0
            if len(first) < 4 or first[:4] != b"PK\x03\x04":
                return False, f"{mirror} 非有效 OSZ 檔（可能尚未收錄此譜或回傳錯誤頁）", code

            total_bytes = len(first)
            with open(tmp_path, "wb") as f:
                f.write(first)
                while True:
                    if stop_event and stop_event.is_set():
                        break
                    if time.monotonic() > deadline:
                        raise TimeoutError(
                            f"超過 {int(self.DOWNLOAD_TOTAL_TIMEOUT)} 秒仍未載完（已載 {total_bytes / 1048576:.1f} MB）"
                        )
                    chunk = proc.stdout.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    total_bytes += len(chunk)

            # 檔案控制代碼已於 with 區塊結束時釋放；接著等待或終止子程序後再處理 tmp_path
            if stop_event and stop_event.is_set():
                self._terminate_proc(proc)
                return False, "使用者中止", 0

            try:
                rc = proc.wait(timeout=3)
            except Exception:
                self._terminate_proc(proc)
                rc = -1

            if rc != 0:
                err_txt = ""
                try:
                    if proc.stderr is not None:
                        err_txt = proc.stderr.read(200).decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
                return False, f"{mirror}: curl 下載中斷（{err_txt or f'exit {rc}'}）", 0

            if tmp_path.exists() and tmp_path.stat().st_size > 4096:
                size_mb = tmp_path.stat().st_size / 1048576.0
                tmp_path.replace(save_path)
                need_cleanup_tmp = False
                return True, f"{mirror} (HTTP/2), {size_mb:.1f} MB", code
            return False, f"{mirror} 檔案過小", code
        except Exception as e:
            if stop_event and stop_event.is_set():
                return False, "使用者中止", 0
            return False, f"{mirror}: {e}", 0
        finally:
            with self._active_lock:
                if self._active_proc is proc:
                    self._active_proc = None
            self._terminate_proc(proc)
            if need_cleanup_tmp:
                safe_unlink(tmp_path)

    def _handle_curl_download_failure(self, mirror: str, msg: str, c_code: int) -> None:
        if c_code == 404:
            self.log(f"  [載點未收錄] {mirror} 回傳 HTTP 404，改試下一個鏡像...")
        elif c_code in (403, 502, 503, 520, 521, 522, 525, 530):
            self.session_dead_download.add(mirror)
            self.log(f"  [下載鏡像略過] {mirror} (HTTP/2) 回傳 HTTP {c_code}，後續下載將跳過它。")
        elif c_code == 0:
            self._demote_or_skip_download_mirror(mirror, msg[:80])
        else:
            self.log(f"  [略過載點] {msg}")

    def download_osz(
        self, set_id: int, save_path: Path, no_video: bool, stop_event: threading.Event | None = None
    ) -> tuple[bool, str]:
        mirrors = self.get_active_download_mirrors()
        if not mirrors:
            return False, "無可用下載鏡像"

        tmp_path = save_path.with_suffix(".osz.tmp")
        last_err = "未知錯誤"
        for mirror in mirrors:
            if stop_event and stop_event.is_set():
                safe_unlink(tmp_path)
                return False, "使用者中止"
            url = self._build_download_url(mirror, set_id, no_video)
            self.log(f"  嘗試載點：{mirror}...")

            if mirror in self._curl_download_mirrors:
                ok, c_msg, c_code = self._download_osz_via_curl(mirror, url, save_path, tmp_path, stop_event)
                if ok:
                    return True, c_msg
                if stop_event and stop_event.is_set():
                    return False, "使用者中止"
                last_err = c_msg
                self._handle_curl_download_failure(mirror, c_msg, c_code)
                continue

            t_start = time.monotonic()
            resp = None
            try:
                req = urllib.request.Request(url, headers=self._headers())
                resp = urllib.request.urlopen(req, timeout=self.DOWNLOAD_CHUNK_TIMEOUT)
                with self._active_lock:
                    self._active_resp = resp
                first = resp.read(8192)
                if stop_event and stop_event.is_set():
                    safe_unlink(tmp_path)
                    return False, "使用者中止"
                if len(first) < 4 or first[:4] != b"PK\x03\x04":
                    last_err = f"{mirror} 非有效 OSZ 檔（可能尚未收錄此譜或回傳錯誤頁）"
                    self.log(f"  [略過載點] {last_err}")
                    continue

                total_bytes = len(first)
                with open(tmp_path, "wb") as f:
                    f.write(first)
                    while True:
                        if stop_event and stop_event.is_set():
                            break
                        if time.monotonic() - t_start > self.DOWNLOAD_TOTAL_TIMEOUT:
                            raise TimeoutError(
                                f"超過 {int(self.DOWNLOAD_TOTAL_TIMEOUT)} 秒仍未載完（已載 {total_bytes / 1048576:.1f} MB）"
                            )
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)
                        total_bytes += len(chunk)

                if stop_event and stop_event.is_set():
                    safe_unlink(tmp_path)
                    return False, "使用者中止"
                if tmp_path.exists() and tmp_path.stat().st_size > 4096:
                    size_mb = tmp_path.stat().st_size / 1048576.0
                    tmp_path.replace(save_path)
                    return True, f"{mirror}, {size_mb:.1f} MB"
                safe_unlink(tmp_path)
                last_err = f"{mirror} 檔案過小"
            except urllib.error.HTTPError as e:
                safe_unlink(tmp_path)
                ebody = ""
                try:
                    ebody = e.read(512).decode("utf-8", errors="replace")
                except Exception:
                    pass
                if e.code in (403, 503) and (e.code == 403 or _is_cloudflare_html(ebody)):
                    self.log(f"  [HTTP/2 備援] {mirror} 遇 HTTP {e.code}，嘗試切換系統 curl (HTTP/2) 下載...")
                    ok, c_msg, c_code = self._download_osz_via_curl(mirror, url, save_path, tmp_path, stop_event)
                    if ok:
                        self._curl_download_mirrors.add(mirror)
                        return True, c_msg
                    if stop_event and stop_event.is_set():
                        return False, "使用者中止"
                    last_err = c_msg
                    self._handle_curl_download_failure(mirror, c_msg, c_code)
                    continue
                last_err = f"{mirror}: HTTP {e.code}"
                if e.code == 404:
                    self.log(f"  [載點未收錄] {mirror} 回傳 HTTP 404，改試下一個鏡像...")
                elif e.code in (403, 502, 503, 520, 521, 522, 525, 530):
                    self.session_dead_download.add(mirror)
                    self.log(f"  [下載鏡像略過] {mirror} 回傳 HTTP {e.code}，後續下載將跳過它。")
                else:
                    self.log(f"  [載點錯誤] {last_err}，嘗試下一個鏡像...")
            except Exception as e:
                safe_unlink(tmp_path)
                if stop_event and stop_event.is_set():
                    return False, "使用者中止"
                last_err = f"{mirror}: {e}"
                self._demote_or_skip_download_mirror(mirror, str(e)[:80])
            finally:
                with self._active_lock:
                    if self._active_resp is resp:
                        self._active_resp = None
                if resp is not None:
                    try:
                        resp.close()
                    except Exception:
                        pass
        return False, last_err

    def fetch_user_detail(self, user_id: int, stop_event: threading.Event | None = None) -> dict | None:
        """透過官方 API v2 單人端點查詢 UserExtended（含 mapping_follower_count），逾時 25 秒並支援 stop_event 與自動重試"""
        if stop_event and stop_event.is_set():
            return None
        tok, err = self.get_oauth_token()
        if not tok:
            raise RuntimeError(f"官方 API 驗證失敗：{err}")
        url = f"https://osu.ppy.sh/api/v2/users/{int(user_id)}?key=id"
        code, data, err = self._request_official_json(
            url, method="GET", headers={"Authorization": f"Bearer {tok}"}, timeout=25, stop_event=stop_event
        )
        if stop_event and stop_event.is_set():
            return None
        if code == 404:
            return None
        if code == 401:
            raise RuntimeError(err or "官方 API 驗證失效（HTTP 401）")
        if err or not isinstance(data, dict):
            raise TimeoutError(err or f"查詢譜師 ID {user_id} 失敗（HTTP {code}）")
        return data

    def fetch_player_best(self, user_input: str, mode_int: int, limit: int = 50) -> tuple[dict, list[dict]]:
        tok, err = self.get_oauth_token()
        if not tok:
            raise RuntimeError(f"查詢玩家 PP 榜需要先在「設定與帳本」綁定官網 API v2 金鑰（{err}）")
        mode_name = MODE_INT_TO_NAME[mode_int]
        key_type = "id" if user_input.strip().isdigit() else "username"
        user_encoded = urllib.parse.quote(user_input.strip())
        u_url = f"https://osu.ppy.sh/api/v2/users/{user_encoded}/{mode_name}?key={key_type}"
        code, user_data, err = self._request_official_json(
            u_url, method="GET", headers={"Authorization": f"Bearer {tok}"}, timeout=15
        )
        if err or not isinstance(user_data, dict):
            raise RuntimeError(err or f"找不到玩家（HTTP {code}）")
        uid = user_data["id"]
        s_url = (
            f"https://osu.ppy.sh/api/v2/users/{uid}/scores/best?"
            + urllib.parse.urlencode({"mode": mode_name, "limit": str(min(max(limit, 1), 100))})
        )
        code2, scores, err2 = self._request_official_json(
            s_url, method="GET", headers={"Authorization": f"Bearer {tok}"}, timeout=15
        )
        if err2:
            raise RuntimeError(err2)
        return user_data, scores if isinstance(scores, list) else []

    def test_single_mirror(self, role: str, mirror: str) -> dict:
        t0 = time.perf_counter()
        timeout = self.MIRROR_TEST_TIMEOUT
        headers = self._headers()
        if role == "search":
            url = self._build_mirror_search_url(mirror, 3, "ranked", 0, "", "ranked_desc")
        else:
            # 不帶 Range 標頭，改用串流讀前 64 bytes 後立即關閉連線，避免 SayoBot 等站點變慢或拒收 Range 被誤判
            url = self._build_download_url(mirror, MIRROR_TEST_SET_ID, True)
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = resp.getcode()
                sample = resp.read(64)
                ms = int((time.perf_counter() - t0) * 1000)
                if role == "search":
                    stripped = sample.lstrip()
                    ok = stripped.startswith(b"[") or stripped.startswith(b"{")
                    return {"ok": ok, "ms": ms, "status": f"HTTP {code}" if ok else "非 JSON 回應"}
                ok = len(sample) >= 4 and sample[:4] == b"PK\x03\x04"
                return {
                    "ok": ok,
                    "ms": ms,
                    "status": f"HTTP {code} (OSZ OK)" if ok else f"HTTP {code} (非 OSZ 檔頭)",
                }
        except urllib.error.HTTPError as e:
            ebody = ""
            try:
                ebody = e.read(512).decode("utf-8", errors="replace")
            except Exception:
                pass
            if e.code in (403, 503) and (e.code == 403 or _is_cloudflare_html(ebody)):
                try:
                    t_cf = time.perf_counter()
                    if role == "search":
                        c_code, c_raw = self._curl_request(
                            url, method="GET", headers=headers, timeout=timeout, follow_redirects=True
                        )
                        ms = int((time.perf_counter() - t_cf) * 1000)
                        stripped = c_raw.lstrip()
                        ok = (200 <= c_code < 300) and (stripped.startswith("[") or stripped.startswith("{"))
                        if ok:
                            return {"ok": True, "ms": ms, "status": f"HTTP {c_code} (HTTP/2 備援)"}
                        return {"ok": False, "ms": ms, "status": f"HTTP {c_code} (curl 備援失敗)"}
                    c_code, sample, err_txt = self._curl_probe_download(url, headers, timeout=timeout)
                    ms = int((time.perf_counter() - t_cf) * 1000)
                    ok = (200 <= c_code < 300) and len(sample) >= 4 and sample[:4] == b"PK\x03\x04"
                    if ok:
                        return {"ok": True, "ms": ms, "status": f"HTTP {c_code} (OSZ OK / HTTP/2)"}
                    detail = f"HTTP {c_code}" if c_code else (err_txt[:40] or "curl 失敗")
                    return {"ok": False, "ms": ms, "status": f"{detail} (HTTP/2 備援失敗)"}
                except Exception:
                    pass
            ms = int((time.perf_counter() - t0) * 1000)
            return {"ok": False, "ms": ms, "status": f"HTTP {e.code} {e.reason}"}
        except Exception as e:
            ms = int((time.perf_counter() - t0) * 1000)
            return {"ok": False, "ms": ms, "status": str(e)[:60]}

    def test_all_mirrors_and_rank(self) -> dict:
        tasks = [("search", m) for m in DEFAULT_SEARCH_MIRRORS] + [
            ("download", m) for m in DEFAULT_DOWNLOAD_MIRRORS
        ]
        results = {"search": {}, "download": {}}
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            future_map = {ex.submit(self.test_single_mirror, role, m): (role, m) for role, m in tasks}
            for fut in concurrent.futures.as_completed(future_map):
                role, m = future_map[fut]
                try:
                    results[role][m] = fut.result()
                except Exception as e:
                    results[role][m] = {"ok": False, "ms": 9999, "status": str(e)[:60]}

        def _rank(role: str, defaults: list[str]) -> tuple[list[str], list[str]]:
            alive = [m for m in defaults if results[role][m]["ok"]]
            dead = [m for m in defaults if not results[role][m]["ok"]]
            alive.sort(key=lambda m: results[role][m]["ms"])
            return alive + dead, dead

        s_order, s_dead = _rank("search", DEFAULT_SEARCH_MIRRORS)
        d_order, d_dead = _rank("download", DEFAULT_DOWNLOAD_MIRRORS)
        return {
            "results": results,
            "search_order": s_order,
            "search_dead": s_dead,
            "download_order": d_order,
            "download_dead": d_dead,
            "tested_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }


# ============================ 回饋格式化、剩餘譜面分析與同步引擎 ============================

def format_item_line(item: dict, prefix: str = "[預覽]") -> str:
    b = item["best"]
    mode_lbl = MODE_INT_TO_LABEL.get(b["mode_int"], "STD")
    extra_tags = []
    if b["mode_int"] == 3:
        if b["cs"] is not None:
            mode_lbl = f"MANIA {int(round(b['cs']))}K"
        if b["ln_ratio"] is not None:
            extra_tags.append(f"LN:{b['ln_ratio']:.0f}%")
    else:
        if b["cs"] is not None:
            extra_tags.append(f"CS:{b['cs']:g}")
        if b["ar"] is not None and b["mode_int"] in (0, 2):
            extra_tags.append(f"AR:{b['ar']:g}")
    if b["od"] is not None:
        extra_tags.append(f"OD:{b['od']:g}")
    if b["hp"] is not None:
        extra_tags.append(f"HP:{b['hp']:g}")
    if b["bpm"] is not None:
        extra_tags.append(f"{b['bpm']:.0f}BPM")
    tag_str = " ".join(extra_tags)
    return (
        f"{prefix} ({b['star']:.2f}★ | {mode_lbl} | {tag_str} | {item['status']} | {item['date_str']}) "
        f"{item['artist']} - {item['title']} // {item['creator']} [ID:{item['id']}]"
    )


class LiveFeedbackWriter:
    def __init__(self, label: str = "run", enabled: bool = True):
        self.enabled = enabled
        self.path: Path | None = None
        self.latest_path: Path | None = None
        if enabled:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            ts = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
            self.path = LOGS_DIR / f"{label}_{ts}.txt"
            self.latest_path = LOGS_DIR / "latest_feedback.txt"
            self.path.write_text("", encoding="utf-8")
            self.latest_path.write_text("", encoding="utf-8")

    def write(self, msg: str) -> None:
        if not self.enabled or not self.path or not self.latest_path:
            return
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
            with open(self.latest_path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception:
            pass


def compute_remaining_analysis(
    scan_stats: list[dict],
    total_candidates: int,
    downloaded_count: int,
    failed_count: int,
    dry_run: bool = False,
) -> str:
    """根據官網回傳 total 與實際掃描進度，計算精準或統計推估的「可能剩餘譜面數」"""
    if not scan_stats:
        if dry_run:
            return f"[剩餘分析] 預覽共 {total_candidates} 張待下載譜面。"
        return f"[剩餘分析] 本次指定清單剩餘未下載：{failed_count} 張。"

    all_finished = all(st.get("completed", False) for st in scan_stats)
    known_totals = [st["server_total"] for st in scan_stats if st.get("server_total") is not None]
    sum_scanned = sum(st.get("scanned", 0) for st in scan_stats)

    if all_finished:
        rem_exact = (total_candidates if dry_run else 0) + failed_count
        detail = f"（下載失敗 {failed_count} 張）" if failed_count > 0 else ("（尚未下載）" if dry_run and total_candidates else "（全部已收齊！）")
        return f"[剩餘分析] 所有查詢條件皆已完整掃描到底！確定剩餘未下載：{rem_exact} 張{detail}"

    if known_totals:
        sum_server_total = sum(st["server_total"] for st in scan_stats if st.get("server_total") is not None)
        unscanned_pool = 0
        est_unscanned_matches = 0.0
        for st in scan_stats:
            if st.get("completed") or st.get("server_total") is None:
                continue
            rem_pool = max(0, st["server_total"] - st.get("scanned", 0))
            unscanned_pool += rem_pool
            scanned_n = max(1, st.get("scanned", 0))
            rate = st.get("matched", 0) / scanned_n
            est_unscanned_matches += rem_pool * rate

        est_extra = int(round(est_unscanned_matches))
        est_total_rem = est_extra + failed_count + (total_candidates if dry_run else 0)
        return (
            f"[剩餘分析] 官方符合總數約 {sum_server_total} 組｜已檢視 {sum_scanned} 組（尚有約 {unscanned_pool} 組未翻頁）｜"
            f"依本次缺圖率推估，可能還剩約 {est_total_rem} 張未下載"
            f"（未翻頁推估 ≈{est_extra} 張 ＋ 失敗 {failed_count} 張"
            + (f" ＋ 本次預覽 {total_candidates} 張" if dry_run else "")
            + "）。"
        )

    return (
        f"[剩餘分析] 尚未掃描到底（已檢視 {sum_scanned} 組），且鏡像站未提供全站總數；"
        f"本次失敗 {failed_count} 張。建議調高頁數／上限，或綁定官網 API v2 以獲得精準剩餘推估。"
    )


def run_sync_engine(
    cfg: dict,
    state: dict,
    dry_run: bool,
    log_fn,
    progress_fn=None,
    stop_event: threading.Event | None = None,
    override_candidates: list[dict] | None = None,
    api_client: OsuApiClient | None = None,
) -> dict:
    """核心掃描與下載引擎（含 429 限流自動冷卻重試與剩餘數量分析；無 300 張警告彈窗）"""
    stop_event = stop_event or threading.Event()
    progress_fn = progress_fn or (lambda pct: None)

    modes = [int(m) for m in (cfg.get("modes") or [3])]
    statuses = list(cfg.get("statuses") or ["ranked"])
    mania_keys = list(cfg.get("mania_keys") or ["all"])

    filters = {
        "modes": modes,
        "mania_keys": mania_keys,
        "min_stars": parse_optional_float(cfg.get("min_stars", ""), "最低星數", 0, 100),
        "max_stars": parse_optional_float(cfg.get("max_stars", ""), "最高星數", 0, 100),
        "min_length": parse_optional_float(cfg.get("min_length", ""), "最短曲長", 0, 100000),
        "max_length": parse_optional_float(cfg.get("max_length", ""), "最長曲長", 0, 100000),
        "min_bpm": parse_optional_float(cfg.get("min_bpm", ""), "最低 BPM", 0, 10000),
        "max_bpm": parse_optional_float(cfg.get("max_bpm", ""), "最高 BPM", 0, 10000),
        "min_cs": parse_optional_float(cfg.get("min_cs", ""), "最低 CS", 0, 10),
        "max_cs": parse_optional_float(cfg.get("max_cs", ""), "最高 CS", 0, 10),
        "min_ar": parse_optional_float(cfg.get("min_ar", ""), "最低 AR", 0, 11),
        "max_ar": parse_optional_float(cfg.get("max_ar", ""), "最高 AR", 0, 11),
        "min_od": parse_optional_float(cfg.get("min_od", ""), "最低 OD", 0, 11),
        "max_od": parse_optional_float(cfg.get("max_od", ""), "最高 OD", 0, 11),
        "min_hp": parse_optional_float(cfg.get("min_hp", ""), "最低 HP", 0, 11),
        "max_hp": parse_optional_float(cfg.get("max_hp", ""), "最高 HP", 0, 11),
        "min_ln_ratio": parse_optional_float(cfg.get("min_ln_ratio", ""), "最低 LN 佔比 (%)", 0, 100),
        "max_ln_ratio": parse_optional_float(cfg.get("max_ln_ratio", ""), "最高 LN 佔比 (%)", 0, 100),
        "keyword": str(cfg.get("keyword", "")).strip(),
    }

    max_downloads = parse_optional_int(cfg.get("max_downloads", "0"), "單次下載上限", 0, 100000) or 0
    max_pages = parse_optional_int(cfg.get("max_pages", "300"), "最多掃描頁數", 1, 5000) or 300
    delay_sec, delay_str, delay_clamped = clamp_download_delay(cfg.get("download_delay", str(MIN_DOWNLOAD_DELAY)))
    cfg["download_delay"] = delay_str
    if delay_clamped:
        log_fn(f"[安全校正] 下載間隔低於下限或格式無效，已自動校正為 {delay_sec:g} 秒（保護免費社群鏡像站）。")

    download_dir = Path(str(cfg.get("download_dir", "")).strip() or DEFAULT_DOWNLOAD_DIR)
    download_dir.mkdir(parents=True, exist_ok=True)
    songs_dir = str(cfg.get("songs_dir", "")).strip()

    skip_owned = bool(cfg.get("skip_owned", True))
    ignore_hist = bool(cfg.get("ignore_history_txt", False))
    no_video = bool(cfg.get("no_video", True))
    auto_retry = bool(cfg.get("auto_retry_failed", True))
    sort_by = str(cfg.get("sort_by", "ranked_desc"))

    api = api_client or OsuApiClient(cfg, log_fn=log_fn)

    cutoff_dt: datetime.datetime | None = None
    tr = str(cfg.get("time_range", "all_past"))
    if tr == "today":
        cutoff_dt = datetime.datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    elif tr == "since_last_open":
        prev = state.get("prev_open") or state.get("last_open")
        if prev:
            try:
                cutoff_dt = datetime.datetime.strptime(prev[:16], "%Y-%m-%d %H:%M") - datetime.timedelta(hours=12)
            except Exception:
                cutoff_dt = None
    elif tr == "since_date":
        sd = str(cfg.get("since_date", "")).strip()
        if sd:
            try:
                cutoff_dt = datetime.datetime.strptime(sd[:10], "%Y-%m-%d")
            except ValueError:
                raise ValueError(f"指定日期格式錯誤（需 YYYY-MM-DD）：{sd}")

    owned_ids: set[int] = set()
    if skip_owned:
        owned_ids = collect_owned_ids(songs_dir, download_dir, ignore_history_txt=ignore_hist)
        src_note = (
            "僅比對 Songs + 下載資料夾（已略過 downloaded_ids.txt）"
            if ignore_hist
            else "Songs 資料夾 + 下載區 + downloaded_ids.txt"
        )
        log_fn(f"[掃描] 本機已記錄譜面共 {len(owned_ids)} 張（{src_note}）。")

    scan_stats: list[dict] = []

    if override_candidates is not None:
        candidates = list(override_candidates)
        log_fn(f"[指定下載] 準備處理共 {len(candidates)} 張指定譜面。")
    else:
        use_official = False
        if api.has_oauth_keys():
            tok, err = api.get_oauth_token()
            if tok:
                use_official = True
                log_fn("[來源] 已啟用 osu! 官方 API v2 直連搜尋（伺服器端精準篩選 + 游標翻頁）。")
            else:
                log_fn(f"[來源警告] 官方 API v2 驗證失敗（{err}），自動退回優先鏡像站搜尋。")
        if not use_official:
            active_m = api.get_active_search_mirrors()
            log_fn(f"[來源] 使用鏡像站搜尋，目前優先順位：{' ➔ '.join(active_m)}")

        if cutoff_dt:
            log_fn(f"[時間] 篩選起始時間：{cutoff_dt.strftime('%Y-%m-%d %H:%M')}（UTC）｜排序：{sort_by}")
        else:
            log_fn(f"[時間] 篩選範圍：過往全部（無日期限制）｜排序：{sort_by}")

        tasks: list[tuple[int, str, str]] = []
        normal_statuses = [s for s in statuses if s in ("ranked", "loved", "qualified")]
        for m in modes:
            for st in normal_statuses:
                tasks.append((m, st, ""))
            if "graveyard" in statuses:
                mappers_entries = load_subscribed_mappers()
                enabled_mappers = [x["name"] for x in mappers_entries if x.get("enabled", True)]
                sub_st = ["graveyard"] + (["wip", "pending"] if cfg.get("include_wip_pending") else [])
                for mp in enabled_mappers:
                    for st in sub_st:
                        tasks.append((m, st, mp))

        if not tasks:
            raise ValueError("請至少勾選一個有效的譜面狀態（若勾選訂閱譜師拋棄圖，請在譜師庫至少啟用 1 位譜師）。")

        seen_ids: set[int] = set()
        candidates = []
        total_scanned_sets = 0
        oldest_dt_seen: datetime.datetime | None = None

        for t_idx, (mode_int, st_str, creator) in enumerate(tasks):
            if stop_event.is_set():
                break
            mode_lbl = MODE_INT_TO_LABEL[mode_int]
            tag = f"{mode_lbl}/{st_str.upper()}" + (f"/@{creator}" if creator else "")
            official_q = build_official_search_query(filters, mode_int, creator=creator)
            mirror_q = " ".join(x for x in (creator, filters.get("keyword", "")) if x).strip()

            t_stat = {"tag": tag, "server_total": None, "scanned": 0, "matched": 0, "completed": False}
            scan_stats.append(t_stat)

            cursor = None
            page = 0
            while page < max_pages and not stop_event.is_set():
                if max_downloads > 0 and len(candidates) >= max_downloads:
                    break
                page += 1
                log_fn(
                    f"[連線] 正在查詢 [{tag}] 第 {page} 頁"
                    + (f" (q={official_q})" if use_official and official_q else "")
                    + "..."
                )
                try:
                    if use_official:
                        sets, cursor, srv_total = api.search_official_page(
                            mode_int, st_str, official_q, sort_by, cursor_string=cursor, stop_event=stop_event
                        )
                        if srv_total is not None and t_stat["server_total"] is None:
                            t_stat["server_total"] = srv_total
                    else:
                        sets, _ = api.search_mirror_page(mode_int, st_str, page - 1, mirror_q, sort_by)
                except Exception as e:
                    log_fn(f"[錯誤] 查詢 [{tag}] 第 {page} 頁失敗：{e}")
                    break

                if not sets:
                    t_stat["completed"] = True
                    log_fn(f"[見底] [{tag}] 第 {page} 頁無更多資料，已掃描完畢。")
                    break

                total_scanned_sets += len(sets)
                t_stat["scanned"] += len(sets)
                hit_older_than_cutoff = False

                for bset in sets:
                    sid = bset.get("id")
                    if not isinstance(sid, int):
                        continue
                    dt = parse_beatmapset_date(bset)
                    if dt and (oldest_dt_seen is None or dt < oldest_dt_seen):
                        oldest_dt_seen = dt
                    if cutoff_dt and dt and sort_by == "ranked_desc" and dt < cutoff_dt:
                        hit_older_than_cutoff = True
                        continue
                    if cutoff_dt and dt and dt < cutoff_dt:
                        continue
                    if sid in seen_ids or (skip_owned and sid in owned_ids):
                        continue
                    ev = evaluate_beatmapset(bset, filters)
                    if ev is not None:
                        seen_ids.add(sid)
                        candidates.append(ev)
                        t_stat["matched"] += 1
                        if max_downloads > 0 and len(candidates) >= max_downloads:
                            break

                base_pct = (t_idx / max(len(tasks), 1)) * 100.0
                step_pct = (1.0 / max(len(tasks), 1)) * (min(page, max_pages) / max(max_pages, 1)) * 100.0
                progress_fn(min(95.0, base_pct + step_pct))

                if hit_older_than_cutoff:
                    t_stat["completed"] = True
                    log_fn(f"[時間截止] [{tag}] 已抵達起始時間 {cutoff_dt.strftime('%Y-%m-%d')}，提早結束翻頁。")
                    break
                if use_official and not cursor:
                    t_stat["completed"] = True
                    log_fn(f"[見底] [{tag}] 官方 API 已無下一頁（cursor 結束），已完整掃到底！")
                    break
                if not use_official and len(sets) < 50:
                    t_stat["completed"] = True
                    log_fn(f"[見底] [{tag}] 鏡像站本頁回傳 {len(sets)} 筆，已抵達最後一頁。")
                    break
                time.sleep(0.35)

        oldest_str = oldest_dt_seen.strftime("%Y-%m-%d") if oldest_dt_seen else "無資料"
        log_fn(
            f"[篩選結果] 共檢視 {total_scanned_sets} 組譜面（最舊觸及日期：{oldest_str}），"
            f"符合條件且尚未擁有共 {len(candidates)} 張！"
        )

    if dry_run:
        for item in candidates:
            log_fn(format_item_line(item, "[預覽]"))
        analysis_line = compute_remaining_analysis(scan_stats, len(candidates), 0, 0, dry_run=True)
        log_fn(analysis_line)
        progress_fn(100.0)
        log_fn(f"[預覽完成] 共列出 {len(candidates)} 張待下載譜面（未下載任何檔案）。")
        return {"candidates": candidates, "downloaded": [], "failed": [], "analysis": analysis_line}

    downloaded_items: list[dict] = []
    failed_items: list[dict] = []
    total = len(candidates)
    if total == 0:
        analysis_line = compute_remaining_analysis(scan_stats, 0, 0, 0, dry_run=False)
        log_fn(analysis_line)
        progress_fn(100.0)
        log_fn("[結束] 沒有需要下載的新譜面。")
        return {"candidates": candidates, "downloaded": [], "failed": [], "analysis": analysis_line}

    active_dl = api.get_active_download_mirrors()
    log_fn(f"[下載啟動] 共 {total} 張，下載鏡像優先順位：{' ➔ '.join(active_dl)}（單站 12 秒無回應自動切換）")

    def _download_batch(batch: list[dict], label: str) -> list[dict]:
        still_failed: list[dict] = []
        for idx, item in enumerate(batch, 1):
            if stop_event.is_set():
                log_fn("[中止] 已收到停止訊號，中斷後續下載。")
                still_failed.extend(batch[idx - 1 :])
                break
            sid = item["id"]
            fname = f"{sid} {safe_filename(item['artist'] + ' - ' + item['title'])}.osz"
            save_path = download_dir / fname
            log_fn(format_item_line(item, f"[{label} {idx}/{len(batch)}]"))
            ok, info = api.download_osz(sid, save_path, no_video=no_video, stop_event=stop_event)
            if ok:
                append_downloaded_id(sid)
                downloaded_items.append(item)
                log_fn(f"  -> 成功 ({info})：{save_path.name}")
            else:
                still_failed.append(item)
                log_fn(f"  -> 失敗 ({info}) [ID:{sid}]")
            progress_fn(min(99.0, (idx / max(len(batch), 1)) * 100.0))
            if idx < len(batch) and delay_sec > 0 and not stop_event.is_set():
                end_t = time.monotonic() + delay_sec
                while time.monotonic() < end_t and not stop_event.is_set():
                    time.sleep(min(0.15, end_t - time.monotonic()))
        return still_failed

    failed_items = _download_batch(candidates, "下載")
    if failed_items and auto_retry and not stop_event.is_set():
        log_fn(f"\n[自動重試] 正在針對 {len(failed_items)} 張失敗譜面進行第 1 次重試...")
        failed_items = _download_batch(failed_items, "重試")

    analysis_line = compute_remaining_analysis(
        scan_stats, total, len(downloaded_items), len(failed_items), dry_run=False
    )
    progress_fn(100.0)
    log_fn(
        f"\n[全部完成] 成功下載 {len(downloaded_items)} 張，失敗 {len(failed_items)} 張。"
        f"檔案位置：{download_dir}"
    )
    log_fn(analysis_line)
    return {"candidates": candidates, "downloaded": downloaded_items, "failed": failed_items, "analysis": analysis_line}


def _format_eta_seconds(sec: float, lang: str = "zh") -> str:
    s = max(0, int(round(sec)))
    if s < 60:
        return f"約 {s} 秒" if lang == "zh" else f"~{s}s"
    m, r = divmod(s, 60)
    return f"約 {m} 分 {r} 秒" if lang == "zh" else f"~{m}m {r}s"


def discover_popular_mappers(
    api: OsuApiClient,
    mode_int: int,
    min_followers: int = 90,
    max_followers: int | None = None,
    min_stars: float | None = None,
    mania_keys: list[str] | None = None,
    include_rlq: bool = True,
    include_graveyard: bool = False,
    sorts: list[str] | None = None,
    max_pages: int = 20,
    user_cache: dict[int, dict] | None = None,
    use_disk_cache: bool = True,
    skip_existing_mappers: bool = True,
    existing_mapper_names: set[str] | None = None,
    cache_path: Path | None = None,
    stop_event: threading.Event | None = None,
    progress_cb=None,
) -> dict:
    """透過官網 API v2 批量掃描譜面集並查詢單人 mapping_follower_count，支援挖掘新人、7 天持久快取與略過已訂閱"""
    stop_ev = stop_event or threading.Event()
    cache = user_cache if user_cache is not None else {}
    cb = progress_cb or (lambda _pct, _msg: None)
    existing_lower = {str(n).strip().lower() for n in (existing_mapper_names or set()) if str(n).strip()}

    if not api.has_oauth_keys():
        raise RuntimeError("發掘熱門譜師需要先在「設定與帳本」綁定 osu! 官方 API v2 金鑰。")
    tok, err = api.get_oauth_token()
    if not tok:
        raise RuntimeError(f"官方 API 驗證失敗：{err}")

    statuses: list[str] = []
    if include_rlq:
        statuses.extend(["ranked", "loved", "qualified"])
    if include_graveyard:
        statuses.append("graveyard")
    if not statuses:
        raise ValueError("請至少勾選一種採集來源（Ranked/Loved/Qualified 或 熱門 Graveyard）。")

    allowed_sorts = ("favourites_desc", "plays_desc", "newest", "ranked_desc", "updated_desc")
    sort_list = [s for s in (sorts or ["favourites_desc"]) if s in allowed_sorts]
    if not sort_list:
        raise ValueError("請至少勾選一種排序方式（最多收藏、最多遊玩 或 最新上架/更新）。")
    if max_followers is not None and max_followers < min_followers:
        raise ValueError("最高訂閱人數不可小於最低訂閱人數。")

    keys_norm = _normalize_mania_keys(mania_keys or ["all"])
    q_tokens: list[str] = []
    if min_stars is not None:
        q_tokens.append(f"stars>={min_stars:g}")
    if mode_int == 3:
        specific_keys = [k for k in keys_norm if k not in ("all", "other")]
        if "all" not in keys_norm and "other" not in keys_norm and len(specific_keys) == 1:
            q_tokens.append(f"keys={specific_keys[0]}")
    query_str = " ".join(q_tokens).strip()

    tasks: list[tuple[str, str]] = []
    for st in statuses:
        for sb in sort_list:
            actual_sort = ("updated_desc" if st == "graveyard" else "ranked_desc") if sb == "newest" else sb
            if (st, actual_sort) not in tasks:
                tasks.append((st, actual_sort))

    total_pages_cap = max(1, len(tasks) * max_pages)
    pages_done = 0
    scanned_sets = 0
    uid_stats: dict[int, dict] = {}
    skipped_existing = 0

    def _bset_matches_filter(bset: dict) -> bool:
        bms = bset.get("beatmaps") or []
        if not bms:
            return min_stars is None and (mode_int != 3 or "all" in keys_norm)
        for bm in bms:
            if get_bm_mode_int(bm) != mode_int:
                continue
            if min_stars is not None:
                try:
                    st_val = float(bm.get("difficulty_rating", 0.0) or 0.0)
                except (TypeError, ValueError):
                    st_val = 0.0
                if st_val < min_stars:
                    continue
            if mode_int == 3 and "all" not in keys_norm:
                cs_raw = bm.get("cs")
                try:
                    cs_val = float(cs_raw) if cs_raw is not None else None
                except (TypeError, ValueError):
                    cs_val = None
                if cs_val is None or not check_mania_keys_match(cs_val, keys_norm):
                    continue
            return True
        return False

    found: list[dict] = []
    queried = 0
    cache_hits = 0
    skipped_errors = 0
    total_uids = 0
    unexpected_err = ""
    dirty_cache = 0
    skipped_existing_uids: set[int] = set()

    try:
        # 階段 1：掃描譜面集萃取不重複譜師 user_id（佔進度條 0% ~ 35%）
        for t_idx, (st_str, sort_by) in enumerate(tasks, 1):
            if stop_ev.is_set():
                break
            cursor_str = None
            for page in range(max_pages):
                if stop_ev.is_set():
                    break
                pct = min(35.0, (pages_done / total_pages_cap) * 35.0)
                cb(
                    pct,
                    ("scan", t_idx, len(tasks), st_str.upper(), sort_by, page + 1, max_pages, scanned_sets, len(uid_stats), len(found)),
                )
                try:
                    sets, next_cursor, _total = api.search_official_page(
                        mode_int, st_str, query_str, sort_by, cursor_string=cursor_str, stop_event=stop_ev
                    )
                except Exception as page_exc:
                    if stop_ev.is_set():
                        break
                    api.log(f"[略過分頁] 掃描 {st_str.upper()}/{sort_by} 第 {page + 1} 頁失敗，改繼續下一組：{str(page_exc)[:80]}")
                    break
                pages_done += 1
                if stop_ev.is_set() or not sets:
                    break
                scanned_sets += len(sets)
                for bset in sets:
                    if not _bset_matches_filter(bset):
                        continue
                    uid_raw = bset.get("user_id")
                    try:
                        uid = int(uid_raw)
                    except (TypeError, ValueError):
                        continue
                    if uid <= 0 or uid == 3:  # 略過 BanchoBot
                        continue
                    creator = str(bset.get("creator") or "").strip()
                    if skip_existing_mappers and creator and creator.lower() in existing_lower:
                        skipped_existing_uids.add(uid)
                        continue
                    fav = int(bset.get("favourite_count") or 0)
                    st_rec = uid_stats.get(uid)
                    if st_rec is None:
                        uid_stats[uid] = {"hits": 1, "max_fav": fav, "creator": creator}
                    else:
                        st_rec["hits"] += 1
                        if fav > st_rec["max_fav"]:
                            st_rec["max_fav"] = fav
                        if creator and not st_rec["creator"]:
                            st_rec["creator"] = creator
                cursor_str = next_cursor
                if not cursor_str:
                    break
                if _interruptible_sleep(0.25, stop_ev):
                    break

        skipped_existing = len(skipped_existing_uids)

        # 依譜面出現次數與最高收藏數排序，讓最熱門的譜師最先被查詢
        ordered_uids = sorted(
            uid_stats.keys(),
            key=lambda u: (uid_stats[u]["hits"], uid_stats[u]["max_fav"]),
            reverse=True,
        )

        # 階段 2：逐一查詢單人端點取得 mapping_follower_count（佔進度條 35% ~ 100%）
        total_uids = len(ordered_uids)
        now_ts = time.time()

        def _is_cached_usable(u: int) -> bool:
            return use_disk_cache and (u in cache) and is_mapper_cache_fresh(cache[u], MAPPER_CACHE_TTL_DAYS, now_ts)

        uncached_remaining = sum(1 for u in ordered_uids if not _is_cached_usable(u))

        for idx, uid in enumerate(ordered_uids, 1):
            if stop_ev.is_set():
                break
            eta_sec = uncached_remaining * (MAPPER_RADAR_USER_DELAY + 0.42)
            pct = 35.0 + ((idx - 1) / max(1, total_uids)) * 65.0
            cb(pct, ("users", idx, total_uids, len(found), eta_sec, uid_stats[uid]["creator"], skipped_errors, cache_hits))

            if _is_cached_usable(uid):
                uinfo = cache[uid]
                cache_hits += 1
            else:
                try:
                    raw_user = api.fetch_user_detail(uid, stop_event=stop_ev)
                except Exception as u_exc:
                    if stop_ev.is_set():
                        break
                    skipped_errors += 1
                    uncached_remaining = max(0, uncached_remaining - 1)
                    api.log(
                        f"[略過譜師] 查詢 {uid_stats[uid]['creator'] or uid} (ID:{uid}) 失敗（累計略過 {skipped_errors} 位），"
                        f"繼續下一位：{str(u_exc)[:80]}"
                    )
                    if idx < total_uids and _interruptible_sleep(MAPPER_RADAR_USER_DELAY, stop_ev):
                        break
                    continue

                if stop_ev.is_set():
                    break
                if raw_user is not None:
                    mfc_raw = raw_user.get("mapping_follower_count")
                    try:
                        mfc_val = int(mfc_raw) if mfc_raw is not None else 0
                    except (TypeError, ValueError):
                        mfc_val = 0
                    uinfo = {
                        "id": int(raw_user.get("id", uid)),
                        "username": str(raw_user.get("username") or uid_stats[uid]["creator"] or uid),
                        "mapping_follower_count": mfc_val,
                        "is_bot": bool(raw_user.get("is_bot", False)),
                        "is_deleted": bool(raw_user.get("is_deleted", False)),
                        "updated_at": time.time(),
                    }
                    cache[uid] = uinfo
                    dirty_cache += 1
                    if dirty_cache >= 10:
                        save_mapper_radar_cache(cache, cache_path=cache_path)
                        dirty_cache = 0
                else:
                    uinfo = None
                uncached_remaining = max(0, uncached_remaining - 1)
                queried += 1
                if idx < total_uids and _interruptible_sleep(MAPPER_RADAR_USER_DELAY, stop_ev):
                    break

            if uinfo and not uinfo.get("is_bot") and not uinfo.get("is_deleted"):
                if skip_existing_mappers and uinfo["username"].strip().lower() in existing_lower:
                    skipped_existing += 1
                    continue
                mfc = int(uinfo.get("mapping_follower_count", 0))
                if mfc >= min_followers and (max_followers is None or mfc <= max_followers):
                    found.append(
                        {
                            "id": uinfo["id"],
                            "username": uinfo["username"],
                            "mapping_follower_count": mfc,
                            "url": f"https://osu.ppy.sh/users/{uinfo['id']}",
                            "hits": uid_stats[uid]["hits"],
                        }
                    )
                    cb(pct, ("users", idx, total_uids, len(found), eta_sec, uinfo["username"], skipped_errors, cache_hits))
    except Exception as exc:
        if found:
            unexpected_err = str(exc)
            api.log(f"[異常保留結果] 掃描過程發生未預期錯誤（{unexpected_err[:80]}），已保留先前找到的 {len(found)} 位達標譜師。")
        else:
            raise
    finally:
        if dirty_cache > 0:
            save_mapper_radar_cache(cache, cache_path=cache_path)

    found.sort(key=lambda x: (-x["mapping_follower_count"], x["username"].lower()))
    cb(100.0, ("done", len(found), total_uids, scanned_sets, stop_ev.is_set(), skipped_errors, unexpected_err, cache_hits, skipped_existing))
    return {
        "mappers": found,
        "scanned_sets": scanned_sets,
        "unique_uids": total_uids,
        "queried_live": queried,
        "cache_hits": cache_hits,
        "skipped_existing": skipped_existing,
        "skipped_errors": skipped_errors,
        "stopped": stop_ev.is_set(),
        "error": unexpected_err,
    }


# ============================ 極簡白底無框 GUI 元件 ============================

class HoverTooltip:
    def __init__(self, widget: tk.Widget, get_text_fn):
        self.widget = widget
        self.get_text_fn = get_text_fn
        self.tip_win: tk.Toplevel | None = None
        self._after_id = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self._after_id = self.widget.after(180, self._show)

    def _cancel(self):
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self):
        text = self.get_text_fn()
        if not text:
            return
        self._hide()
        x = self.widget.winfo_rootx() + 18
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.configure(bg="#111111", padx=1, pady=1)
        lbl = tk.Label(
            tw,
            text=text,
            justify="left",
            bg="#FFFFF8",
            fg="#111111",
            font=("Microsoft JhengHei UI", 8),
            padx=10,
            pady=7,
            wraplength=370,
        )
        lbl.pack()
        tw.update_idletasks()
        sw, sh = tw.winfo_screenwidth(), tw.winfo_screenheight()
        w, h = tw.winfo_width(), tw.winfo_height()
        if x + w > sw - 12:
            x = max(10, sw - w - 12)
        if y + h > sh - 12:
            y = max(10, self.widget.winfo_rooty() - h - 6)
        tw.wm_geometry(f"+{x}+{y}")
        self.tip_win = tw

    def _hide(self, _event=None):
        self._cancel()
        if self.tip_win is not None:
            try:
                self.tip_win.destroy()
            except Exception:
                pass
            self.tip_win = None


class HelpBadge(tk.Label):
    def __init__(self, master, tip_key: str, app: BeatmapDownloaderApp):
        super().__init__(
            master,
            text="?",
            bg="#EAEAEA",
            fg="#333333",
            font=("Consolas", 8, "bold"),
            width=2,
            relief="flat",
            cursor="question_arrow",
        )
        self.bind("<Enter>", lambda _e: self.configure(bg="#111111", fg="#FFFFFF"), add="+")
        self.bind("<Leave>", lambda _e: self.configure(bg="#EAEAEA", fg="#333333"), add="+")
        self.tooltip = HoverTooltip(self, lambda: app._tip(tip_key))


class MinimalToggle(tk.Button):
    def __init__(self, master, text: str, active: bool = False, command=None, **kwargs):
        self._active = bool(active)
        self._user_cmd = command
        super().__init__(
            master,
            text=text,
            relief="solid",
            bd=1,
            cursor="hand2",
            font=("Microsoft JhengHei UI", 9),
            padx=9,
            pady=3,
            command=self._on_click,
            **kwargs,
        )
        self._refresh()

    def _on_click(self):
        self._active = not self._active
        self._refresh()
        if self._user_cmd:
            self._user_cmd()

    def set_active(self, val: bool):
        self._active = bool(val)
        self._refresh()

    def is_active(self) -> bool:
        return self._active

    def _refresh(self):
        if self._active:
            self.configure(bg="#111111", fg="#FFFFFF", activebackground="#222222", activeforeground="#FFFFFF")
        else:
            self.configure(bg="#FFFFFF", fg="#222222", activebackground="#EFEFEF", activeforeground="#111111")


class BeatmapDownloaderApp(tk.Tk):
    BG = "#FFFFFF"
    SUB_BG = "#F7F7F7"
    FG = "#111111"
    MUTED = "#666666"
    BORDER = "#DCDCDC"
    FONT = ("Microsoft JhengHei UI", 9)
    FONT_B = ("Microsoft JhengHei UI", 9, "bold")
    FONT_TITLE = ("Microsoft JhengHei UI", 14, "bold")
    FONT_MONO = ("Consolas", 9)

    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.state_data = load_state()
        self.mappers_list: list[dict] = load_subscribed_mappers()

        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        self.state_data["prev_open"] = self.state_data.get("last_open", "")
        self.state_data["last_open"] = now_str
        self.state_data.setdefault("history", []).append(f"[開啟] {now_str}")
        save_state(self.state_data)

        self.lang = self.cfg.get("lang", "zh")
        self.stop_event = threading.Event()
        self.worker_thread: threading.Thread | None = None
        self.active_api_client: OsuApiClient | None = None
        self.last_preview_candidates: list[dict] = []
        self.last_downloaded_items: list[dict] = []
        self.mapper_user_cache: dict[int, dict] = load_mapper_radar_cache()
        self.sleep_inhibitor = SleepInhibitor()
        self._sync_sleep_held = False
        self.log_buffer: list[str] = []
        self._i18n_widgets: list[tuple[tk.Widget, str]] = []
        self.advanced_expanded = bool(self.cfg.get("advanced_expanded", False))
        self._preset_display_to_id: dict[str, str] = {}
        self._ui_ready = False

        self.configure(bg=self.BG)
        self.geometry("1040x780")
        self.minsize(920, 660)
        self._configure_ttk_styles()
        self._build_ui()
        self._load_values_into_ui()
        self._ui_ready = True
        self._apply_language()
        self._refresh_dynamic_visibility()
        self._update_time_range_ui()
        self._update_summary_bar()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _tr(self, key: str, **kwargs) -> str:
        zh, en = I18N[key]
        raw = zh if self.lang == "zh" else en
        return raw.format(**kwargs) if kwargs else raw

    def _tip(self, key: str) -> str:
        zh, en = TOOLTIPS.get(key, ("", ""))
        return zh if self.lang == "zh" else en

    def _t(self, zh: str, en: str) -> str:
        return zh if self.lang == "zh" else en

    def _reg(self, widget: tk.Widget, i18n_key: str):
        self._i18n_widgets.append((widget, i18n_key))
        return widget

    def _help(self, parent, tip_key: str, side="left", padx=(2, 6)):
        b = HelpBadge(parent, tip_key, self)
        b.pack(side=side, padx=padx)
        return b

    def _configure_ttk_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TProgressbar", troughcolor="#EEEEEE", background="#111111", bordercolor="#EEEEEE", lightcolor="#111111", darkcolor="#111111")
        style.configure("Treeview", background="#FFFFFF", foreground="#111111", fieldbackground="#FFFFFF", rowheight=24, font=self.FONT)
        style.configure("Treeview.Heading", background="#F2F2F2", foreground="#111111", font=self.FONT_B, relief="flat")

    def _btn(self, parent, text, cmd, primary=False, padx=10, pady=4, i18n_key: str | None = None):
        bg = "#111111" if primary else "#FFFFFF"
        fg = "#FFFFFF" if primary else "#111111"
        abg = "#333333" if primary else "#EFEFEF"
        b = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg=fg,
            activebackground=abg,
            activeforeground=fg,
            relief="solid",
            bd=1,
            cursor="hand2",
            font=self.FONT_B if primary else self.FONT,
            padx=padx,
            pady=pady,
        )
        if i18n_key:
            self._reg(b, i18n_key)
        return b

    def _entry(self, parent, width=10, show="", on_change=None):
        e = tk.Entry(
            parent,
            width=width,
            bg="#FFFFFF",
            fg="#111111",
            insertbackground="#111111",
            disabledbackground="#EFEFEF",
            disabledforeground="#999999",
            relief="solid",
            bd=1,
            font=self.FONT,
            show=show,
        )
        if on_change:
            e.bind("<KeyRelease>", lambda _ev: on_change(), add="+")
        return e

    def _popup_menu(self, anchor_widget: tk.Widget, items: list[tuple[str, object]]):
        m = tk.Menu(self, tearoff=0, bg="#FFFFFF", fg="#111111", activebackground="#111111", activeforeground="#FFFFFF", font=self.FONT)
        for label, cmd in items:
            if label == "---":
                m.add_separator()
            else:
                m.add_command(label=label, command=cmd)
        x = anchor_widget.winfo_rootx()
        y = anchor_widget.winfo_rooty() + anchor_widget.winfo_height()
        m.tk_popup(x, y)

    def _build_ui(self):
        # 頂部標題列
        header = tk.Frame(self, bg=self.BG, padx=18, pady=10)
        header.pack(fill="x")

        left_h = tk.Frame(header, bg=self.BG)
        left_h.pack(side="left", fill="x", expand=True)
        self.lbl_title = self._reg(tk.Label(left_h, text="", bg=self.BG, fg=self.FG, font=self.FONT_TITLE), "app_title")
        self.lbl_title.pack(anchor="w")
        self.lbl_meta = tk.Label(left_h, text="", bg=self.BG, fg=self.MUTED, font=("Microsoft JhengHei UI", 8))
        self.lbl_meta.pack(anchor="w", pady=(2, 0))

        right_h = tk.Frame(header, bg=self.BG)
        right_h.pack(side="right")
        self.btn_tools = self._btn(right_h, "", self._open_tools_menu, padx=12, pady=4, i18n_key="btn_tools")
        self.btn_tools.pack(side="left", padx=(0, 6))
        self.btn_lang = self._btn(right_h, "EN / 中文", self._toggle_lang, padx=10, pady=4)
        self.btn_lang.pack(side="left")

        # 精簡 2 核心分頁列
        nav = tk.Frame(self, bg=self.BG, padx=18)
        nav.pack(fill="x")
        self.tab_buttons: dict[str, tk.Button] = {}
        self.tab_frames: dict[str, tk.Frame] = {}
        for key, ikey in (("sync", "tab_sync"), ("settings", "tab_settings")):
            b = tk.Button(
                nav,
                text="",
                command=lambda k=key: self._switch_tab(k),
                bg=self.BG,
                fg=self.MUTED,
                relief="flat",
                cursor="hand2",
                font=self.FONT_B,
                padx=16,
                pady=7,
            )
            self._reg(b, ikey)
            b.pack(side="left", padx=(0, 4))
            self.tab_buttons[key] = b

        tk.Frame(self, bg=self.BORDER, height=1).pack(fill="x")

        self.content_area = tk.Frame(self, bg=self.BG)
        self.content_area.pack(fill="both", expand=True)
        for key in ("sync", "settings"):
            self.tab_frames[key] = tk.Frame(self.content_area, bg=self.BG)

        self._build_sync_tab(self.tab_frames["sync"])
        self._build_settings_tab(self.tab_frames["settings"])
        self._switch_tab("sync")

    def _switch_tab(self, key: str):
        if self._ui_ready:
            self._auto_save_config()
        for k, frame in self.tab_frames.items():
            frame.pack_forget()
            btn = self.tab_buttons[k]
            btn.configure(fg="#FFFFFF", bg="#111111") if k == key else btn.configure(fg="#333333", bg="#FFFFFF")
        self.tab_frames[key].pack(fill="both", expand=True)
        if key == "settings" and self._ui_ready:
            self._refresh_ledger_display(silent=True)

    def _open_tools_menu(self):
        self._popup_menu(
            self.btn_tools,
            [
                (self._tr("tool_batch"), self._open_batch_window),
                (self._tr("tool_pp"), self._open_pp_window),
                (self._tr("tool_mappers"), self._open_mappers_manager),
                ("---", None),
                (self._tr("tool_sched"), self._show_schedule_help),
            ],
        )

    # ---------- 主分頁一：精簡高效率譜面下載 ----------
    def _build_sync_tab(self, parent):
        # 常用設定方案列（Preset Manager）
        preset_bar = tk.Frame(parent, bg=self.SUB_BG, padx=18, pady=7)
        preset_bar.pack(fill="x")
        self._reg(tk.Label(preset_bar, text="", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT_B), "lbl_presets").pack(side="left")
        self._help(preset_bar, "presets", padx=(3, 8))

        self.var_preset_display = tk.StringVar(value="")
        self.cmb_preset = ttk.Combobox(preset_bar, textvariable=self.var_preset_display, state="readonly", width=26)
        self.cmb_preset.bind("<<ComboboxSelected>>", lambda _e: self._apply_selected_preset())
        self.cmb_preset.pack(side="left", padx=(0, 6))

        self._btn(preset_bar, "", self._apply_selected_preset, padx=8, pady=2, i18n_key="btn_preset_apply").pack(side="left", padx=(0, 5))
        self._btn(preset_bar, "", self._preset_save_as_new, primary=True, padx=9, pady=2, i18n_key="btn_preset_new").pack(side="left", padx=(0, 5))
        self.btn_preset_manage = self._btn(preset_bar, "", self._open_preset_manage_menu, padx=9, pady=2, i18n_key="btn_preset_manage")
        self.btn_preset_manage.pack(side="left", padx=(0, 10))
        self._btn(preset_bar, "", self._clear_numeric_filters, padx=8, pady=2, i18n_key="preset_clear").pack(side="right")

        # 核心設定兩欄
        cols = tk.Frame(parent, bg=self.BG, padx=18, pady=8)
        cols.pack(fill="x")
        left = tk.Frame(cols, bg=self.BG)
        left.pack(side="left", fill="both", expand=True, padx=(0, 18))
        right = tk.Frame(cols, bg=self.BG)
        right.pack(side="left", fill="both", expand=True)

        # --- 左欄：核心篩選 ---
        self._reg(tk.Label(left, text="", bg=self.BG, fg=self.FG, font=self.FONT_B), "sec_core").pack(anchor="w", pady=(0, 4))

        # 遊戲模式
        r_mode = tk.Frame(left, bg=self.BG)
        r_mode.pack(fill="x", pady=2)
        self._reg(tk.Label(r_mode, text="", width=9, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_mode").pack(side="left")
        self._help(r_mode, "mode", padx=(0, 6))
        self.mode_toggles: dict[int, MinimalToggle] = {}
        for m_int, m_lbl in MODE_INT_TO_LABEL.items():
            t = MinimalToggle(r_mode, m_lbl, active=(m_int == 3), command=self._on_filter_changed)
            t.pack(side="left", padx=(0, 4))
            self.mode_toggles[m_int] = t

        # Mania 鍵數（情境連動：僅勾選 MANIA 時顯示）
        self.row_mania_keys = tk.Frame(left, bg=self.BG)
        self._reg(tk.Label(self.row_mania_keys, text="", width=9, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_keys").pack(side="left")
        self._help(self.row_mania_keys, "keys", padx=(0, 6))
        self.key_toggles: dict[str, MinimalToggle] = {}
        for k in MANIA_KEY_OPTIONS:
            lbl = "" if k in ("all", "other") else f"{k}K"
            t = MinimalToggle(self.row_mania_keys, lbl, active=(k == "all"), command=lambda kk=k: self._on_key_toggle(kk))
            t.configure(padx=6)
            if k == "all":
                self._reg(t, "key_all")
            elif k == "other":
                self._reg(t, "key_other")
            t.pack(side="left", padx=(0, 3))
            self.key_toggles[k] = t

        # 譜面狀態
        r_st = tk.Frame(left, bg=self.BG)
        r_st.pack(fill="x", pady=2)
        self._reg(tk.Label(r_st, text="", width=9, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_status").pack(side="left")
        self._help(r_st, "status", padx=(0, 6))
        self.status_toggles: dict[str, MinimalToggle] = {}
        for s_key, s_lbl in (("ranked", "RANKED"), ("loved", "LOVED"), ("qualified", "QUALIFIED"), ("graveyard", "")):
            t = MinimalToggle(r_st, s_lbl, active=(s_key in ("ranked", "loved")), command=self._on_filter_changed)
            if s_key == "graveyard":
                self._reg(t, "st_graveyard")
            t.pack(side="left", padx=(0, 4))
            self.status_toggles[s_key] = t

        # 訂閱譜師精簡入口（情境連動：僅勾選訂閱譜師拋棄圖時顯示）
        self.row_mappers = tk.Frame(left, bg=self.BG)
        self._reg(tk.Label(self.row_mappers, text="", width=9, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_mappers").pack(side="left")
        self._help(self.row_mappers, "mappers", padx=(0, 6))
        self.btn_manage_mappers = self._btn(self.row_mappers, "", self._open_mappers_manager, padx=10, pady=2)
        self.btn_manage_mappers.pack(side="left", padx=(0, 8))
        self.var_wip = tk.BooleanVar(value=False)
        self._reg(
            tk.Checkbutton(
                self.row_mappers,
                text="",
                variable=self.var_wip,
                command=self._update_summary_bar,
                bg=self.BG,
                fg=self.FG,
                activebackground=self.BG,
                font=self.FONT,
            ),
            "chk_wip",
        ).pack(side="left")

        # 星數 ★
        self.row_stars = tk.Frame(left, bg=self.BG)
        self.row_stars.pack(fill="x", pady=(4, 2))
        self._reg(tk.Label(self.row_stars, text="", width=9, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_stars").pack(side="left")
        self._help(self.row_stars, "stars", padx=(0, 6))
        self.num_entries: dict[str, tk.Entry] = {}
        e_smin = self._entry(self.row_stars, width=7, on_change=self._update_summary_bar)
        e_smin.pack(side="left")
        tk.Label(self.row_stars, text="~", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left", padx=4)
        e_smax = self._entry(self.row_stars, width=7, on_change=self._update_summary_bar)
        e_smax.pack(side="left")
        self.num_entries["min_stars"] = e_smin
        self.num_entries["max_stars"] = e_smax

        # --- 右欄：掃描範圍與排序 ---
        sec_r_hdr = tk.Frame(right, bg=self.BG)
        sec_r_hdr.pack(fill="x", pady=(0, 4))
        self._reg(tk.Label(sec_r_hdr, text="", bg=self.BG, fg=self.FG, font=self.FONT_B), "sec_scope").pack(side="left")
        self._help(sec_r_hdr, "time_range", padx=(6, 0))

        # 時間範圍
        r_tr = tk.Frame(right, bg=self.BG)
        r_tr.pack(fill="x", pady=2)
        self.var_time_range = tk.StringVar(value="all_past")
        for val, ikey in (
            ("today", "tr_today"),
            ("since_last_open", "tr_last_open"),
            ("since_date", "tr_since_date"),
            ("all_past", "tr_all_past"),
        ):
            rb = tk.Radiobutton(
                r_tr,
                text="",
                value=val,
                variable=self.var_time_range,
                command=lambda: (self._update_time_range_ui(), self._update_summary_bar()),
                bg=self.BG,
                fg=self.FG,
                activebackground=self.BG,
                font=self.FONT,
            )
            self._reg(rb, ikey)
            rb.pack(side="left", padx=(0, 4))
        self.ent_since_date = self._entry(r_tr, width=11, on_change=self._update_summary_bar)
        self.ent_since_date.pack(side="left")

        # 排序
        r_sort = tk.Frame(right, bg=self.BG)
        r_sort.pack(fill="x", pady=3)
        self._reg(tk.Label(r_sort, text="", width=9, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_sort").pack(side="left")
        self._help(r_sort, "sort", padx=(0, 6))
        self.var_sort_label = tk.StringVar(value=SORT_OPTIONS[0][1])
        self.cmb_sort = ttk.Combobox(r_sort, textvariable=self.var_sort_label, state="readonly", width=18)
        self.cmb_sort.bind("<<ComboboxSelected>>", lambda _e: self._update_summary_bar())
        self.cmb_sort.pack(side="left")

        # 上限與頁數
        r_lim = tk.Frame(right, bg=self.BG)
        r_lim.pack(fill="x", pady=3)
        self._help(r_lim, "limits", padx=(0, 5))
        self._reg(tk.Label(r_lim, text="", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_max_dl").pack(side="left")
        self.ent_max_dl = self._entry(r_lim, width=6, on_change=self._update_summary_bar)
        self.ent_max_dl.pack(side="left", padx=(4, 14))
        self._reg(tk.Label(r_lim, text="", bg=self.BG, fg=self.MUTED, font=self.FONT), "lbl_max_pages").pack(side="left")
        self.ent_max_pages = self._entry(r_lim, width=6, on_change=self._update_summary_bar)
        self.ent_max_pages.pack(side="left", padx=(4, 0))

        # --- 可摺疊「進階篩選」抽屜（含生效中摘要防呆） ---
        adv_outer = tk.Frame(parent, bg=self.BG, padx=18)
        adv_outer.pack(fill="x", pady=(2, 4))

        adv_hdr = tk.Frame(adv_outer, bg=self.SUB_BG, padx=10, pady=5)
        adv_hdr.pack(fill="x")
        self.btn_adv_toggle = tk.Button(
            adv_hdr,
            text="",
            command=self._toggle_advanced_drawer,
            bg=self.SUB_BG,
            fg=self.FG,
            activebackground="#EAEAEA",
            relief="flat",
            cursor="hand2",
            font=self.FONT_B,
        )
        self.btn_adv_toggle.pack(side="left")
        self._help(adv_hdr, "advanced", padx=(4, 8))
        self.lbl_adv_summary = tk.Label(adv_hdr, text="", bg=self.SUB_BG, fg="#137333", font=("Microsoft JhengHei UI", 8, "bold"))
        self.lbl_adv_summary.pack(side="left", fill="x", expand=True, anchor="w")

        self.adv_body = tk.Frame(adv_outer, bg=self.SUB_BG, padx=10, pady=6)
        self.adv_cells: dict[str, tk.Frame] = {}

        adv_specs = [
            ("length", "lbl_length", "length", "min_length", "max_length"),
            ("bpm", "lbl_bpm", "bpm", "min_bpm", "max_bpm"),
            ("ln", "lbl_ln", "ln", "min_ln_ratio", "max_ln_ratio"),
            ("cs", "lbl_cs", "cs", "min_cs", "max_cs"),
            ("ar", "lbl_ar", "ar", "min_ar", "max_ar"),
            ("od", "lbl_od", "od", "min_od", "max_od"),
            ("hp", "lbl_hp", "hp", "min_hp", "max_hp"),
        ]
        self.adv_grid_wrap = tk.Frame(self.adv_body, bg=self.SUB_BG)
        self.adv_grid_wrap.pack(fill="x")
        for key_id, ikey, tip_k, k_min, k_max in adv_specs:
            cell = tk.Frame(self.adv_grid_wrap, bg=self.SUB_BG)
            self._reg(tk.Label(cell, text="", width=9, anchor="w", bg=self.SUB_BG, fg=self.FG, font=self.FONT), ikey).pack(side="left")
            self._help(cell, tip_k, padx=(0, 4))
            e1 = self._entry(cell, width=6, on_change=self._update_summary_bar)
            e1.pack(side="left")
            tk.Label(cell, text="~", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT).pack(side="left", padx=3)
            e2 = self._entry(cell, width=6, on_change=self._update_summary_bar)
            e2.pack(side="left")
            self.num_entries[k_min] = e1
            self.num_entries[k_max] = e2
            self.adv_cells[key_id] = cell

        r_kw = tk.Frame(self.adv_body, bg=self.SUB_BG)
        r_kw.pack(fill="x", pady=(6, 0))
        self._reg(tk.Label(r_kw, text="", width=9, anchor="w", bg=self.SUB_BG, fg=self.FG, font=self.FONT), "lbl_keyword").pack(side="left")
        self._help(r_kw, "keyword", padx=(0, 4))
        self.ent_keyword = self._entry(r_kw, width=40, on_change=self._update_summary_bar)
        self.ent_keyword.pack(side="left", fill="x", expand=True)

        # --- 白話任務預覽列 ---
        sum_wrap = tk.Frame(parent, bg=self.BG, padx=18)
        sum_wrap.pack(fill="x", pady=(4, 2))
        self.lbl_summary = tk.Label(
            sum_wrap,
            text="",
            bg="#F2F4F7",
            fg="#111111",
            font=("Microsoft JhengHei UI", 9),
            anchor="w",
            justify="left",
            padx=10,
            pady=5,
        )
        self.lbl_summary.pack(fill="x")

        # --- 精簡主操作按鈕列 ---
        act = tk.Frame(parent, bg=self.BG, padx=18, pady=6)
        act.pack(fill="x")
        self.btn_preview = self._btn(act, "", lambda: self._start_sync(dry_run=True), padx=14, pady=6, i18n_key="btn_preview")
        self.btn_preview.pack(side="left", padx=(0, 6))
        self.btn_start = self._btn(act, "", lambda: self._start_sync(dry_run=False), primary=True, padx=18, pady=6, i18n_key="btn_start")
        self.btn_start.pack(side="left", padx=(0, 6))
        self.btn_stop = self._btn(act, "", self._stop_worker, padx=12, pady=6, i18n_key="btn_stop")
        self.btn_stop.configure(state="disabled")
        self.btn_stop.pack(side="left", padx=(0, 10))
        self.btn_pick_preview = self._btn(act, "", self._open_preview_picker, padx=12, pady=6)
        self._btn(act, "", self._open_dl_dir, padx=10, pady=6, i18n_key="btn_open_dl").pack(side="right")

        prog_f = tk.Frame(parent, bg=self.BG, padx=18)
        prog_f.pack(fill="x", pady=(2, 4))
        self.progress_var = tk.DoubleVar(value=0.0)
        ttk.Progressbar(prog_f, variable=self.progress_var, maximum=100.0).pack(fill="x")

        # 回饋工具列（收斂為 複製全部 + 匯出 ▾ + 清空）
        log_bar = tk.Frame(parent, bg=self.BG, padx=18, pady=2)
        log_bar.pack(fill="x")
        self._reg(tk.Label(log_bar, text="", bg=self.BG, fg=self.FG, font=self.FONT_B), "lbl_feedback").pack(side="left")
        self._btn(log_bar, "", self._clear_log, padx=8, pady=2, i18n_key="btn_clear_log").pack(side="right")
        self.btn_export_menu = self._btn(log_bar, "", self._open_export_menu, padx=8, pady=2, i18n_key="btn_export_menu")
        self.btn_export_menu.pack(side="right", padx=(0, 5))
        self._btn(log_bar, "", self._copy_all_log, padx=8, pady=2, i18n_key="btn_copy_log").pack(side="right", padx=(0, 5))

        log_wrap = tk.Frame(parent, bg=self.BG, padx=18)
        log_wrap.pack(fill="both", expand=True, pady=(2, 12))
        self.txt_log = scrolledtext.ScrolledText(
            log_wrap,
            bg="#FAFAFA",
            fg="#111111",
            font=self.FONT_MONO,
            relief="solid",
            bd=1,
            wrap="word",
            height=11,
            state="disabled",
        )
        self.txt_log.bind("<Button-1>", lambda _e: self.txt_log.focus_set())
        self.txt_log.pack(fill="both", expand=True)

    # ---------- 主分頁二：設定與帳本 ----------
    def _build_settings_tab(self, parent):
        canvas = tk.Canvas(parent, bg=self.BG, highlightthickness=0)
        sb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        wrap = tk.Frame(canvas, bg=self.BG, padx=18, pady=12)
        wrap.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=wrap, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # 01 / 路徑與下載偏好
        env_sec = tk.Frame(wrap, bg=self.SUB_BG, padx=12, pady=10)
        env_sec.pack(fill="x", pady=(0, 10))
        env_hdr = tk.Frame(env_sec, bg=self.SUB_BG)
        env_hdr.pack(fill="x", pady=(0, 4))
        self._reg(tk.Label(env_hdr, text="", bg=self.SUB_BG, fg=self.FG, font=self.FONT_B), "sec_env").pack(side="left")
        self._help(env_hdr, "env_sec", padx=(6, 0))

        ep1 = tk.Frame(env_sec, bg=self.SUB_BG, pady=2)
        ep1.pack(fill="x")
        self._reg(tk.Label(ep1, text="", width=11, anchor="w", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT), "lbl_songs").pack(side="left")
        self.ent_songs = self._entry(ep1, width=42)
        self.ent_songs.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self._btn(ep1, "", self._browse_songs, padx=8, pady=2, i18n_key="btn_browse").pack(side="left")

        ep2 = tk.Frame(env_sec, bg=self.SUB_BG, pady=2)
        ep2.pack(fill="x")
        self._reg(tk.Label(ep2, text="", width=11, anchor="w", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT), "lbl_dl_dir").pack(side="left")
        self.ent_dl_dir = self._entry(ep2, width=36)
        self.ent_dl_dir.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self._btn(ep2, "", self._browse_dl_dir, padx=8, pady=2, i18n_key="btn_browse").pack(side="left", padx=(0, 4))
        self._btn(ep2, "", self._open_dl_dir, padx=8, pady=2, i18n_key="btn_open").pack(side="left")

        ep3 = tk.Frame(env_sec, bg=self.SUB_BG, pady=4)
        ep3.pack(fill="x")
        self._reg(tk.Label(ep3, text="", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT), "lbl_delay").pack(side="left")
        self.ent_delay = self._entry(ep3, width=6)
        self.ent_delay.pack(side="left", padx=(4, 18))
        self.ent_delay.bind("<FocusOut>", lambda _e: self._enforce_delay_entry(), add="+")
        self.ent_delay.bind("<Return>", lambda _e: self._enforce_delay_entry(), add="+")
        self.var_no_video = tk.BooleanVar(value=True)
        self.var_skip_owned = tk.BooleanVar(value=True)
        self.var_auto_retry = tk.BooleanVar(value=True)
        self.var_auto_save_fb = tk.BooleanVar(value=True)
        for var, ikey in (
            (self.var_no_video, "chk_no_video"),
            (self.var_skip_owned, "chk_skip_owned"),
            (self.var_auto_retry, "chk_auto_retry"),
            (self.var_auto_save_fb, "chk_auto_save_fb"),
        ):
            self._reg(
                tk.Checkbutton(ep3, text="", variable=var, command=self._auto_save_config, bg=self.SUB_BG, fg=self.FG, activebackground=self.SUB_BG, font=self.FONT),
                ikey,
            ).pack(side="left", padx=(0, 10))

        ep4 = tk.Frame(env_sec, bg=self.SUB_BG, pady=2)
        ep4.pack(fill="x")
        self.var_prevent_sleep = tk.BooleanVar(value=True)
        self._reg(
            tk.Checkbutton(
                ep4,
                text="",
                variable=self.var_prevent_sleep,
                command=self._auto_save_config,
                bg=self.SUB_BG,
                fg=self.FG,
                activebackground=self.SUB_BG,
                font=self.FONT,
            ),
            "chk_prevent_sleep",
        ).pack(side="left")
        self._help(ep4, "prevent_sleep", side="left", padx=(4, 0))

        # 02 / 官網 API v2
        api_sec = tk.Frame(wrap, bg=self.SUB_BG, padx=12, pady=10)
        api_sec.pack(fill="x", pady=(0, 10))
        api_hdr = tk.Frame(api_sec, bg=self.SUB_BG)
        api_hdr.pack(fill="x")
        self._reg(tk.Label(api_hdr, text="", bg=self.SUB_BG, fg=self.FG, font=self.FONT_B), "sec_api").pack(side="left")
        self._help(api_hdr, "api_sec", padx=(6, 0))

        r1 = tk.Frame(api_sec, bg=self.SUB_BG, pady=4)
        r1.pack(fill="x")
        self._reg(tk.Label(r1, text="", width=11, anchor="w", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT), "lbl_cid").pack(side="left")
        self.ent_cid = self._entry(r1, width=16)
        self.ent_cid.pack(side="left", padx=(0, 14))
        self._reg(tk.Label(r1, text="", width=12, anchor="w", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT), "lbl_csec").pack(side="left")
        self.ent_csec = self._entry(r1, width=38, show="*")
        self.ent_csec.pack(side="left", padx=(0, 6))
        self.var_show_sec = tk.BooleanVar(value=False)
        self._reg(
            tk.Checkbutton(
                r1,
                text="",
                variable=self.var_show_sec,
                command=lambda: self.ent_csec.configure(show="" if self.var_show_sec.get() else "*"),
                bg=self.SUB_BG,
                fg=self.FG,
                activebackground=self.SUB_BG,
                font=self.FONT,
            ),
            "chk_show_sec",
        ).pack(side="left")

        r2 = tk.Frame(api_sec, bg=self.SUB_BG, pady=4)
        r2.pack(fill="x")
        self._btn(r2, "", self._test_official_api, primary=True, padx=12, pady=4, i18n_key="btn_test_api").pack(side="left", padx=(0, 6))
        self._btn(r2, "", lambda: webbrowser.open("https://osu.ppy.sh/home/account/edit#oauth"), padx=10, pady=4, i18n_key="btn_open_oauth").pack(side="left")
        self.lbl_api_status = tk.Label(api_sec, text="", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT_B, anchor="w", justify="left", wraplength=880)
        self.lbl_api_status.pack(fill="x", anchor="w", pady=(3, 0))

        # 03 / 鏡像站可用性檢測
        mir_sec = tk.Frame(wrap, bg=self.SUB_BG, padx=12, pady=10)
        mir_sec.pack(fill="x", pady=(0, 10))
        mir_hdr = tk.Frame(mir_sec, bg=self.SUB_BG)
        mir_hdr.pack(fill="x")
        self._reg(tk.Label(mir_hdr, text="", bg=self.SUB_BG, fg=self.FG, font=self.FONT_B), "sec_mirror").pack(side="left")
        self._help(mir_hdr, "mirror_sec", padx=(6, 0))

        mr = tk.Frame(mir_sec, bg=self.SUB_BG, pady=5)
        mr.pack(fill="x")
        self.btn_test_mirrors = self._btn(mr, "", self._run_mirror_health_test, primary=True, padx=12, pady=4, i18n_key="btn_test_mirrors")
        self.btn_test_mirrors.pack(side="left", padx=(0, 6))
        self._btn(mr, "", self._reset_mirror_priority, padx=10, pady=4, i18n_key="btn_reset_mirrors").pack(side="left", padx=(0, 10))
        self.var_use_mirror_prio = tk.BooleanVar(value=True)
        self._reg(
            tk.Checkbutton(
                mr, text="", variable=self.var_use_mirror_prio, command=self._auto_save_config, bg=self.SUB_BG, fg=self.FG, activebackground=self.SUB_BG, font=self.FONT
            ),
            "chk_use_mirror_prio",
        ).pack(side="left")

        self.txt_mirror_status = tk.Text(mir_sec, height=6, bg="#FFFFFF", fg="#111111", font=self.FONT_MONO, relief="solid", bd=1)
        self.txt_mirror_status.pack(fill="x", pady=(4, 0))

        # 04 / downloaded_ids.txt 帳本掃描與瘦身 ＋ 歷史紀錄
        led_sec = tk.Frame(wrap, bg=self.SUB_BG, padx=12, pady=10)
        led_sec.pack(fill="x", pady=(0, 10))
        led_hdr = tk.Frame(led_sec, bg=self.SUB_BG)
        led_hdr.pack(fill="x")
        self._reg(tk.Label(led_hdr, text="", bg=self.SUB_BG, fg=self.FG, font=self.FONT_B), "sec_ledger").pack(side="left")
        self._help(led_hdr, "ledger_sec", padx=(6, 0))

        self.var_ignore_hist = tk.BooleanVar(value=False)
        self._reg(
            tk.Checkbutton(
                led_sec, text="", variable=self.var_ignore_hist, command=self._auto_save_config, bg=self.SUB_BG, fg=self.FG, activebackground=self.SUB_BG, font=self.FONT
            ),
            "chk_ignore_hist",
        ).pack(anchor="w", pady=(4, 2))

        lbar = tk.Frame(led_sec, bg=self.SUB_BG, pady=4)
        lbar.pack(fill="x")
        self._btn(lbar, "", self._refresh_ledger_display, primary=True, padx=10, pady=3, i18n_key="btn_scan_ledger").pack(side="left", padx=(0, 5))
        self._btn(lbar, "", lambda: self._run_ledger_prune("dedup"), padx=9, pady=3, i18n_key="btn_dedup_ledger").pack(side="left", padx=(0, 5))
        self._btn(lbar, "", lambda: self._run_ledger_prune("prune_missing"), padx=9, pady=3, i18n_key="btn_prune_missing").pack(side="left", padx=(0, 5))
        self._btn(lbar, "", lambda: self._run_ledger_prune("prune_owned"), padx=9, pady=3, i18n_key="btn_prune_owned").pack(side="left", padx=(0, 5))
        self._btn(lbar, "", self._clear_history_txt, padx=9, pady=3, i18n_key="btn_clear_hist").pack(side="left", padx=(0, 5))
        self._btn(lbar, "", self._open_logs_dir, padx=9, pady=3, i18n_key="btn_open_logs").pack(side="right")

        self.lbl_ledger_status = tk.Label(
            led_sec, text="", bg="#FFFFFF", fg="#111111", font=self.FONT_MONO, anchor="w", justify="left", relief="solid", bd=1, padx=8, pady=6
        )
        self.lbl_ledger_status.pack(fill="x", pady=(2, 6))

        self.txt_history = scrolledtext.ScrolledText(led_sec, bg="#FFFFFF", fg="#111111", font=self.FONT_MONO, relief="solid", bd=1, height=6)
        self.txt_history.pack(fill="x")

    # ---------- 多組常用設定方案（Preset Manager） ----------
    def _refresh_preset_combobox(self, select_id: str | None = None):
        """重建常用設定方案下拉清單（內建範本 + 使用者命名自訂方案）"""
        self._preset_display_to_id.clear()
        values: list[str] = []
        id_to_display: dict[str, str] = {}

        for pid, zh_lbl, en_lbl in BUILTIN_PRESETS:
            disp = zh_lbl if self.lang == "zh" else en_lbl
            values.append(disp)
            self._preset_display_to_id[disp] = pid
            id_to_display[pid] = disp

        named = self.cfg.get("named_presets") or {}
        for pname in sorted(named.keys(), key=lambda x: x.lower()):
            prefix = "[自訂] " if self.lang == "zh" else "[Custom] "
            disp = f"{prefix}{pname}"
            values.append(disp)
            pid = f"custom:{pname}"
            self._preset_display_to_id[disp] = pid
            id_to_display[pid] = disp

        self.cmb_preset.configure(values=values)
        target_id = select_id or self.cfg.get("active_preset") or "builtin_daily"
        if target_id in id_to_display:
            self.var_preset_display.set(id_to_display[target_id])
        elif values:
            self.var_preset_display.set(values[0])

    def _get_selected_preset_id(self) -> str:
        return self._preset_display_to_id.get(self.var_preset_display.get(), "builtin_daily")

    def _apply_selected_preset(self):
        pid = self._get_selected_preset_id()
        self.cfg["active_preset"] = pid

        if pid == "builtin_daily":
            self.var_time_range.set("since_last_open")
            self._update_time_range_ui()
            self._set_sort_by_key("ranked_desc")
            self.ent_max_pages.delete(0, "end")
            self.ent_max_pages.insert(0, "20")
            self.ent_max_dl.delete(0, "end")
            self.ent_max_dl.insert(0, "50")
            self._update_summary_bar()
            self._auto_save_config()
            self._log(self._t("[方案] 已套用內建範本「日常追新」（保留目前模式與星數）。", "[Preset] Applied built-in Daily Catch-up (Mode/Stars kept)."))
            return

        if pid == "builtin_30d":
            d30 = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
            self.var_time_range.set("since_date")
            self._update_time_range_ui()
            self.ent_since_date.delete(0, "end")
            self.ent_since_date.insert(0, d30)
            self._set_sort_by_key("ranked_desc")
            self.ent_max_pages.delete(0, "end")
            self.ent_max_pages.insert(0, "40")
            self.ent_max_dl.delete(0, "end")
            self.ent_max_dl.insert(0, "0")
            self._update_summary_bar()
            self._auto_save_config()
            self._log(self._t(f"[方案] 已套用內建範本「近 30 天補圖」（{d30} 後，保留目前模式與星數）。", f"[Preset] Applied built-in Last 30 Days (since {d30})."))
            return

        if pid == "builtin_full":
            self.var_time_range.set("all_past")
            self._update_time_range_ui()
            self.ent_max_dl.delete(0, "end")
            self.ent_max_dl.insert(0, "0")
            self.ent_max_pages.delete(0, "end")
            self.ent_max_pages.insert(0, "400")
            self._update_summary_bar()
            self._auto_save_config()
            self._log(self._t("[方案] 已套用內建範本「歷史全站補齊」（無上限、400 頁，保留目前模式與星數）。", "[Preset] Applied built-in Full Archive (unlimited, 400 pages)."))
            return

        if pid.startswith("custom:"):
            pname = pid[len("custom:") :]
            pdata = (self.cfg.get("named_presets") or {}).get(pname)
            if not isinstance(pdata, dict):
                return
            # 僅覆寫篩選欄位，不動譜師庫與環境設定
            sanitized = _sanitize_preset_dict(pdata)
            self.cfg.update(sanitized)
            self.cfg["active_preset"] = pid
            self._load_filter_values_into_ui()
            self._refresh_dynamic_visibility()
            self._update_summary_bar()
            save_config(self.cfg)
            self._log(self._t(f"[方案] 已切換至自訂方案「{pname}」（訂閱譜師庫與環境設定保持不變）。", f"[Preset] Loaded custom preset '{pname}' (mappers & environment untouched)."))

    def _snapshot_current_preset(self) -> dict:
        cur = self._collect_cfg_from_ui()
        return _sanitize_preset_dict(cur)

    def _preset_save_as_new(self):
        name = simpledialog.askstring(
            self._t("另存新設定方案", "Save As New Preset"),
            self._t("請輸入新方案名稱（例如：4K 切鍵練手、7★+ 全站掃蕩）：", "Enter a name for the new preset (e.g., 4K Rice, 7★+ Mania):"),
            parent=self,
        )
        if name is None:
            return
        name = name.strip()
        if not name:
            messagebox.showinfo(self._t("提示", "Notice"), self._t("方案名稱不可為空白。", "Preset name cannot be empty."))
            return
        presets = self.cfg.setdefault("named_presets", {})
        if name in presets:
            if not messagebox.askyesno(
                self._t("方案已存在", "Preset Exists"),
                self._t(f"已存在名為「{name}」的方案，要覆蓋更新它嗎？", f"Preset '{name}' already exists. Overwrite it?"),
            ):
                return
        presets[name] = self._snapshot_current_preset()
        new_pid = f"custom:{name}"
        self.cfg["active_preset"] = new_pid
        save_config(self.cfg)
        self._refresh_preset_combobox(select_id=new_pid)
        self._log(self._t(f"[方案] 已儲存新自訂方案「{name}」！", f"[Preset] Saved new custom preset '{name}'!"))

    def _open_preset_manage_menu(self):
        self._popup_menu(
            self.btn_preset_manage,
            [
                (self._tr("pm_overwrite"), self._preset_overwrite_selected),
                (self._tr("pm_rename"), self._preset_rename_selected),
                ("---", None),
                (self._tr("pm_delete"), self._preset_delete_selected),
            ],
        )

    def _require_custom_preset_selected(self) -> str | None:
        pid = self._get_selected_preset_id()
        if not pid.startswith("custom:"):
            messagebox.showinfo(
                self._t("內建範本保護", "Built-in Template"),
                self._t("內建基礎範本無法修改或刪除，請先選擇你自訂的方案，或點「另存新方案」。", "Built-in templates cannot be modified or deleted. Select a custom preset or click 'Save As New'."),
            )
            return None
        return pid[len("custom:") :]

    def _preset_overwrite_selected(self):
        pname = self._require_custom_preset_selected()
        if not pname:
            return
        self.cfg.setdefault("named_presets", {})[pname] = self._snapshot_current_preset()
        save_config(self.cfg)
        self._log(self._t(f"[方案] 已用目前介面條件覆蓋更新「{pname}」。", f"[Preset] Overwrote custom preset '{pname}' with current filters."))

    def _preset_rename_selected(self):
        old_name = self._require_custom_preset_selected()
        if not old_name:
            return
        new_name = simpledialog.askstring(
            self._t("重新命名方案", "Rename Preset"),
            self._t(f"將「{old_name}」重新命名為：", f"Rename '{old_name}' to:"),
            initialvalue=old_name,
            parent=self,
        )
        if new_name is None:
            return
        new_name = new_name.strip()
        if not new_name or new_name == old_name:
            return
        presets = self.cfg.setdefault("named_presets", {})
        if new_name in presets:
            messagebox.showerror(self._t("名稱重複", "Duplicate Name"), self._t(f"已存在名為「{new_name}」的方案。", f"A preset named '{new_name}' already exists."))
            return
        presets[new_name] = presets.pop(old_name)
        new_pid = f"custom:{new_name}"
        self.cfg["active_preset"] = new_pid
        save_config(self.cfg)
        self._refresh_preset_combobox(select_id=new_pid)
        self._log(self._t(f"[方案] 已將「{old_name}」重新命名為「{new_name}」。", f"[Preset] Renamed '{old_name}' to '{new_name}'."))

    def _preset_delete_selected(self):
        pname = self._require_custom_preset_selected()
        if not pname:
            return
        if not messagebox.askyesno(
            self._t("確認刪除方案", "Confirm Delete"),
            self._t(f"確定要刪除自訂方案「{pname}」嗎？", f"Delete custom preset '{pname}'?"),
        ):
            return
        self.cfg.setdefault("named_presets", {}).pop(pname, None)
        self.cfg["active_preset"] = "builtin_daily"
        save_config(self.cfg)
        self._refresh_preset_combobox(select_id="builtin_daily")
        self._log(self._t(f"[方案] 已刪除自訂方案「{pname}」。", f"[Preset] Deleted custom preset '{pname}'."))

    def _clear_numeric_filters(self, silent: bool = False):
        for ent in self.num_entries.values():
            ent.delete(0, "end")
        self.ent_keyword.delete(0, "end")
        self._update_summary_bar()
        if not silent:
            self._log(self._t("[篩選] 已清空所有數值與關鍵字條件。", "[Filter] Cleared all numeric & keyword filters."))

    # ---------- 動態情境連動與摺疊抽屜 ----------
    def _on_filter_changed(self):
        self._refresh_dynamic_visibility()
        self._update_summary_bar()

    def _refresh_dynamic_visibility(self):
        active_modes = [m for m, b in self.mode_toggles.items() if b.is_active()] or [3]
        has_mania = 3 in active_modes
        has_std_catch = (0 in active_modes) or (2 in active_modes)
        has_graveyard = self.status_toggles["graveyard"].is_active()

        if has_mania:
            self.row_mania_keys.pack(fill="x", pady=2, before=self.row_stars)
        else:
            self.row_mania_keys.pack_forget()

        if has_graveyard:
            self.row_mappers.pack(fill="x", pady=2, before=self.row_stars)
            self._update_mappers_button_label()
        else:
            self.row_mappers.pack_forget()

        for cell in self.adv_cells.values():
            cell.grid_forget()
        visible_keys = ["length", "bpm"]
        if has_mania:
            visible_keys.append("ln")
        if has_std_catch:
            visible_keys.extend(["cs", "ar"])
        visible_keys.extend(["od", "hp"])
        for idx, k in enumerate(visible_keys):
            r, c = divmod(idx, 3)
            self.adv_cells[k].grid(row=r, column=c, sticky="w", padx=(0, 14), pady=2)

        if self.advanced_expanded:
            self.adv_body.pack(fill="x")
            self.btn_adv_toggle.configure(text=self._tr("adv_expanded"))
        else:
            self.adv_body.pack_forget()
            self.btn_adv_toggle.configure(text=self._tr("adv_collapsed"))

    def _toggle_advanced_drawer(self):
        self.advanced_expanded = not self.advanced_expanded
        self.cfg["advanced_expanded"] = self.advanced_expanded
        self._refresh_dynamic_visibility()
        self._update_summary_bar()

    def _update_mappers_button_label(self):
        total = len(self.mappers_list)
        enabled = sum(1 for x in self.mappers_list if x.get("enabled", True))
        self.btn_manage_mappers.configure(
            text=self._t(f"管理訂閱譜師（已啟用 {enabled} / 共 {total} 位）", f"Manage Mappers ({enabled} / {total} active)")
        )

    def _update_summary_bar(self):
        active_modes = [m for m, b in self.mode_toggles.items() if b.is_active()] or [3]
        mode_names = []
        for m in active_modes:
            if m == 3:
                ks = [k for k, b in self.key_toggles.items() if b.is_active()]
                if not ks or "all" in ks:
                    mode_names.append("MANIA")
                else:
                    klbl = ",".join(self._tr("key_other") if k == "other" else f"{k}K" for k in ks)
                    mode_names.append(f"MANIA({klbl})")
            else:
                mode_names.append(MODE_INT_TO_LABEL[m])

        sts = [s.upper() for s, b in self.status_toggles.items() if b.is_active()]
        if "GRAVEYARD" in sts:
            en_m = sum(1 for x in self.mappers_list if x.get("enabled", True))
            sts = [self._t(f"譜師拋棄({en_m}位)", f"Graveyard({en_m})") if x == "GRAVEYARD" else x for x in sts]

        def _rng(lbl, k1, k2, unit=""):
            v1 = self.num_entries[k1].get().strip()
            v2 = self.num_entries[k2].get().strip()
            if v1 and v2:
                return f"{lbl} {v1}~{v2}{unit}"
            if v1:
                return f"{lbl} ≥{v1}{unit}"
            if v2:
                return f"{lbl} ≤{v2}{unit}"
            return ""

        star_txt = _rng("★", "min_stars", "max_stars") or self._t("星數不限", "Any ★")

        adv_active = []
        for lbl, k1, k2, u, cond in (
            (self._t("曲長", "Len"), "min_length", "max_length", "s", True),
            ("BPM", "min_bpm", "max_bpm", "", True),
            ("LN", "min_ln_ratio", "max_ln_ratio", "%", 3 in active_modes),
            ("CS", "min_cs", "max_cs", "", (0 in active_modes or 2 in active_modes)),
            ("AR", "min_ar", "max_ar", "", (0 in active_modes or 2 in active_modes)),
            ("OD", "min_od", "max_od", "", True),
            ("HP", "min_hp", "max_hp", "", True),
        ):
            if cond:
                t = _rng(lbl, k1, k2, u)
                if t:
                    adv_active.append(t)
        kw = self.ent_keyword.get().strip()
        if kw:
            adv_active.append(f'"{kw}"')

        if adv_active:
            self.lbl_adv_summary.configure(
                text=self._t(f"生效中：{' · '.join(adv_active)}", f"Active: {' · '.join(adv_active)}")
            )
        else:
            self.lbl_adv_summary.configure(text="")

        tr = self.var_time_range.get()
        if tr == "today":
            tr_txt = self._tr("tr_today")
        elif tr == "since_last_open":
            tr_txt = self._tr("tr_last_open")
        elif tr == "since_date":
            tr_txt = self._t(f"{self.ent_since_date.get().strip()} 後", f"Since {self.ent_since_date.get().strip()}")
        else:
            tr_txt = self._tr("tr_all_past")

        lim = self.ent_max_dl.get().strip()
        lim_txt = self._t("不限張數", "Unlimited") if (not lim or lim == "0") else self._t(f"上限 {lim} 張", f"Max {lim}")

        parts = [
            "+".join(mode_names),
            "+".join(sts) if sts else self._t("未選狀態", "No status"),
            star_txt,
            tr_txt,
            lim_txt,
        ]
        if adv_active:
            parts.append(" · ".join(adv_active))
        self.lbl_summary.configure(text=self._t("即將掃描：", "Target: ") + " ｜ ".join(parts))

    def _update_time_range_ui(self):
        if self.var_time_range.get() == "since_date":
            self.ent_since_date.configure(state="normal", bg="#FFFFFF", fg="#111111")
        else:
            self.ent_since_date.configure(state="disabled")

    def _on_key_toggle(self, clicked: str):
        if clicked == "all" and self.key_toggles["all"].is_active():
            for k, btn in self.key_toggles.items():
                if k != "all":
                    btn.set_active(False)
        elif clicked != "all" and self.key_toggles[clicked].is_active():
            self.key_toggles["all"].set_active(False)
        if not any(b.is_active() for b in self.key_toggles.values()):
            self.key_toggles["all"].set_active(True)
        self._update_summary_bar()

    def _get_current_sort_key(self) -> str:
        chosen = self.var_sort_label.get()
        for k, zh_lbl, en_lbl in SORT_OPTIONS:
            if chosen in (zh_lbl, en_lbl):
                return k
        return str(self.cfg.get("sort_by", "ranked_desc"))

    def _set_sort_by_key(self, sort_key: str):
        for k, zh_lbl, en_lbl in SORT_OPTIONS:
            if k == sort_key:
                self.var_sort_label.set(zh_lbl if self.lang == "zh" else en_lbl)
                return

    # ---------- 載入、收集與自動存檔 ----------
    def _load_filter_values_into_ui(self):
        modes = set(int(x) for x in self.cfg.get("modes", [3]))
        for m, btn in self.mode_toggles.items():
            btn.set_active(m in modes)
        keys = set(self.cfg.get("mania_keys", ["all"]))
        for k, btn in self.key_toggles.items():
            btn.set_active(k in keys)
        sts = set(self.cfg.get("statuses", ["ranked", "loved"]))
        for s, btn in self.status_toggles.items():
            btn.set_active(s in sts)
        self.var_wip.set(bool(self.cfg.get("include_wip_pending", False)))

        for k, ent in self.num_entries.items():
            ent.delete(0, "end")
            ent.insert(0, str(self.cfg.get(k, "")))
        self.ent_keyword.delete(0, "end")
        self.ent_keyword.insert(0, str(self.cfg.get("keyword", "")))

        self.var_time_range.set(str(self.cfg.get("time_range", "all_past")))
        self.ent_since_date.configure(state="normal")
        self.ent_since_date.delete(0, "end")
        self.ent_since_date.insert(0, str(self.cfg.get("since_date", datetime.date.today().isoformat())))
        self._update_time_range_ui()
        self._set_sort_by_key(str(self.cfg.get("sort_by", "ranked_desc")))

        self.ent_max_dl.delete(0, "end")
        self.ent_max_dl.insert(0, str(self.cfg.get("max_downloads", "0")))
        self.ent_max_pages.delete(0, "end")
        self.ent_max_pages.insert(0, str(self.cfg.get("max_pages", "300")))

    def _load_values_into_ui(self):
        self._load_filter_values_into_ui()

        self.ent_delay.delete(0, "end")
        self.ent_delay.insert(0, str(self.cfg.get("download_delay", "1.5")))
        self.var_no_video.set(bool(self.cfg.get("no_video", True)))
        self.var_skip_owned.set(bool(self.cfg.get("skip_owned", True)))
        self.var_ignore_hist.set(bool(self.cfg.get("ignore_history_txt", False)))
        self.var_auto_retry.set(bool(self.cfg.get("auto_retry_failed", True)))
        self.var_auto_save_fb.set(bool(self.cfg.get("auto_save_feedback", True)))
        self.var_prevent_sleep.set(bool(self.cfg.get("prevent_sleep", True)))

        self.ent_songs.delete(0, "end")
        self.ent_songs.insert(0, str(self.cfg.get("songs_dir", "")))
        self.ent_dl_dir.delete(0, "end")
        self.ent_dl_dir.insert(0, str(self.cfg.get("download_dir", str(DEFAULT_DOWNLOAD_DIR))))
        self.ent_cid.delete(0, "end")
        self.ent_cid.insert(0, str(self.cfg.get("oauth_client_id", "")))
        self.ent_csec.delete(0, "end")
        self.ent_csec.insert(0, str(self.cfg.get("oauth_client_secret", "")))
        self.var_use_mirror_prio.set(bool(self.cfg.get("use_tested_mirror_priority", True)))

        self._render_mirror_status_box()
        self._render_history_box()
        self._refresh_ledger_display(silent=True)

    def _collect_cfg_from_ui(self) -> dict:
        cfg = dict(self.cfg)
        cfg["lang"] = self.lang
        cfg["advanced_expanded"] = self.advanced_expanded
        cfg["modes"] = [m for m, b in self.mode_toggles.items() if b.is_active()] or [3]
        cfg["mania_keys"] = [k for k, b in self.key_toggles.items() if b.is_active()] or ["all"]
        cfg["statuses"] = [s for s, b in self.status_toggles.items() if b.is_active()]
        cfg["include_wip_pending"] = self.var_wip.get()
        for k, ent in self.num_entries.items():
            cfg[k] = ent.get().strip()
        cfg["keyword"] = self.ent_keyword.get().strip()
        cfg["time_range"] = self.var_time_range.get()
        cfg["since_date"] = self.ent_since_date.get().strip()
        cfg["sort_by"] = self._get_current_sort_key()
        cfg["max_downloads"] = self.ent_max_dl.get().strip() or "0"
        cfg["max_pages"] = self.ent_max_pages.get().strip() or "300"
        _, delay_str, delay_clamped = clamp_download_delay(self.ent_delay.get().strip() or str(MIN_DOWNLOAD_DELAY))
        cfg["download_delay"] = delay_str
        if delay_clamped and self._ui_ready:
            try:
                if self.focus_get() is not self.ent_delay:
                    self.ent_delay.delete(0, "end")
                    self.ent_delay.insert(0, delay_str)
            except Exception:
                pass
        cfg["no_video"] = self.var_no_video.get()
        cfg["skip_owned"] = self.var_skip_owned.get()
        cfg["ignore_history_txt"] = self.var_ignore_hist.get()
        cfg["auto_retry_failed"] = self.var_auto_retry.get()
        cfg["auto_save_feedback"] = self.var_auto_save_fb.get()
        cfg["prevent_sleep"] = self.var_prevent_sleep.get()
        cfg["songs_dir"] = self.ent_songs.get().strip()
        cfg["download_dir"] = self.ent_dl_dir.get().strip() or str(DEFAULT_DOWNLOAD_DIR)
        cfg["oauth_client_id"] = self.ent_cid.get().strip()
        cfg["oauth_client_secret"] = self.ent_csec.get().strip()
        cfg["use_tested_mirror_priority"] = self.var_use_mirror_prio.get()
        return cfg

    def _enforce_delay_entry(self):
        _, delay_str, clamped = clamp_download_delay(self.ent_delay.get().strip())
        if self.ent_delay.get().strip() != delay_str:
            self.ent_delay.delete(0, "end")
            self.ent_delay.insert(0, delay_str)
        if clamped:
            self._log(
                self._t(
                    f"[安全保護] 下載間隔不得低於 {MIN_DOWNLOAD_DELAY:g} 秒，已自動校正為 {delay_str} 秒。",
                    f"[Safeguard] Download delay cannot be below {MIN_DOWNLOAD_DELAY:g}s; adjusted to {delay_str}s.",
                )
            )
        self._auto_save_config()

    def _auto_save_config(self):
        if not getattr(self, "_ui_ready", False):
            return
        try:
            self.cfg = self._collect_cfg_from_ui()
            save_config(self.cfg)
            self._refresh_header_meta()
        except Exception:
            pass

    def _on_close(self):
        self.stop_event.set()
        if self.active_api_client is not None:
            self.active_api_client.abort_active_transfer()
        self.sleep_inhibitor.reset_all()
        self._sync_sleep_held = False
        self._auto_save_config()
        self.destroy()

    def _open_export_menu(self):
        self._popup_menu(
            self.btn_export_menu,
            [
                (self._tr("exp_save_log"), self._export_feedback_file),
                (self._tr("exp_maps_list"), self._export_new_maps_txt),
                ("---", None),
                (self._tr("exp_open_logs"), self._open_logs_dir),
            ],
        )

    # ---------- 語言與狀態列 ----------
    def _refresh_header_meta(self):
        prev_open = self.state_data.get("prev_open") or self._tr("meta_first")
        last_dl = self.state_data.get("last_download") or self._tr("meta_none")
        api_ready = bool(self.cfg.get("oauth_client_id") and self.cfg.get("oauth_client_secret"))
        src = self._tr("src_official") if api_ready else self._tr("src_mirror", m=self.cfg["search_mirror_order"][0])
        self.lbl_meta.configure(text=self._tr("meta_tpl", prev=prev_open, dl=last_dl, src=src))

    def _toggle_lang(self):
        self.lang = "en" if self.lang == "zh" else "zh"
        self.cfg["lang"] = self.lang
        save_config(self.cfg)
        self._apply_language()

    def _apply_language(self):
        cur_sort = self._get_current_sort_key()
        cur_preset = self._get_selected_preset_id() if self._preset_display_to_id else self.cfg.get("active_preset")
        self.title(self._tr("app_title"))
        for w, key in self._i18n_widgets:
            w.configure(text=self._tr(key))

        sort_vals = [x[1] if self.lang == "zh" else x[2] for x in SORT_OPTIONS]
        self.cmb_sort.configure(values=sort_vals)
        self._set_sort_by_key(cur_sort)

        self._refresh_preset_combobox(select_id=cur_preset)
        self.btn_pick_preview.configure(text=self._tr("btn_pick_preview", n=len(self.last_preview_candidates)))
        self._refresh_dynamic_visibility()
        self._update_mappers_button_label()
        self._update_summary_bar()
        self._refresh_header_meta()
        self._render_mirror_status_box()
        self._render_history_box()
        self._refresh_ledger_display(silent=True)

    # ---------- 回饋視窗（唯讀防誤刪） ----------
    def _log(self, msg: str):
        self.log_buffer.append(msg)

        def _append():
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", msg + "\n")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        if threading.current_thread() is threading.main_thread():
            _append()
        else:
            self.after(0, _append)

    def _clear_log(self):
        self.log_buffer.clear()
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _copy_all_log(self):
        txt = "\n".join(self.log_buffer).strip()
        if not txt:
            messagebox.showinfo(self._t("提示", "Notice"), self._t("目前沒有回饋訊息可複製。", "No feedback log to copy."))
            return
        self.clipboard_clear()
        self.clipboard_append(txt)
        self.update()
        messagebox.showinfo(self._t("已複製", "Copied"), self._t(f"已複製 {len(txt.splitlines())} 行回饋訊息至剪貼簿！", f"Copied {len(txt.splitlines())} lines to clipboard!"))

    def _export_feedback_file(self):
        txt = "\n".join(self.log_buffer).strip()
        if not txt:
            messagebox.showinfo(self._t("提示", "Notice"), self._t("目前沒有回饋訊息可匯出。", "No feedback log to export."))
            return
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        default_name = f"feedback_{datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')}.txt"
        path = filedialog.asksaveasfilename(title=self._t("另存回饋訊息檔", "Save Feedback"), initialdir=str(LOGS_DIR), initialfile=default_name, defaultextension=".txt", filetypes=[("Text Files", "*.txt")])
        if path:
            Path(path).write_text(txt + "\n", encoding="utf-8")
            messagebox.showinfo(self._t("匯出成功", "Exported"), path)

    def _export_new_maps_txt(self):
        items = self.last_downloaded_items or self.last_preview_candidates
        if not items:
            messagebox.showinfo(self._t("提示", "Notice"), self._t("目前尚無預覽或下載歌單。", "No previewed or downloaded maps yet."))
            return
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        default_name = f"beatmaps_list_{datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')}.txt"
        path = filedialog.asksaveasfilename(title=self._t("匯出譜面歌單", "Export Map List"), initialdir=str(LOGS_DIR), initialfile=default_name, defaultextension=".txt", filetypes=[("Text Files", "*.txt")])
        if path:
            lines = [format_item_line(x, f"#{i}") + f" | https://osu.ppy.sh/beatmapsets/{x['id']}" for i, x in enumerate(items, 1)]
            Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
            messagebox.showinfo(self._t("匯出成功", "Exported"), self._t(f"已匯出 {len(lines)} 筆歌單至：\n{path}", f"Exported {len(lines)} maps to:\n{path}"))

    def _open_folder(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(str(folder))
        else:
            webbrowser.open(folder.as_uri())

    def _open_logs_dir(self):
        self._open_folder(LOGS_DIR)

    def _open_dl_dir(self):
        self._open_folder(Path(self.ent_dl_dir.get().strip() or DEFAULT_DOWNLOAD_DIR))

    def _browse_songs(self):
        p = filedialog.askdirectory(title=self._t("選擇 osu! Songs 資料夾", "Select osu! Songs Folder"))
        if p:
            self.ent_songs.delete(0, "end")
            self.ent_songs.insert(0, p)
            self._auto_save_config()

    def _browse_dl_dir(self):
        p = filedialog.askdirectory(title=self._t("選擇下載儲存路徑", "Select Save Folder"))
        if p:
            self.ent_dl_dir.delete(0, "end")
            self.ent_dl_dir.insert(0, p)
            self._auto_save_config()

    # ---------- 執行控制 ----------
    def _set_running_ui(self, running: bool):
        state_main = "disabled" if running else "normal"
        self.btn_preview.configure(state=state_main)
        self.btn_start.configure(state=state_main)
        self.btn_stop.configure(state="normal" if running else "disabled")
        if not running and self.last_preview_candidates:
            self.btn_pick_preview.configure(text=self._tr("btn_pick_preview", n=len(self.last_preview_candidates)))
            self.btn_pick_preview.pack(side="left", padx=(0, 6))
        else:
            self.btn_pick_preview.pack_forget()

    def _stop_worker(self):
        self.stop_event.set()
        if self.active_api_client is not None:
            self.active_api_client.abort_active_transfer()
        self._log(self._t("[停止] 已立即中斷連線，正在安全中止任務...", "[Stop] Aborting active connection..."))

    def _start_sync(self, dry_run: bool, override_candidates: list[dict] | None = None):
        if self.worker_thread and self.worker_thread.is_alive():
            return
        self.cfg = self._collect_cfg_from_ui()
        save_config(self.cfg)
        self._refresh_header_meta()

        self.stop_event.clear()
        self.progress_var.set(0.0)
        self._set_running_ui(True)
        if bool(self.cfg.get("prevent_sleep", True)) and not self._sync_sleep_held:
            self.sleep_inhibitor.acquire()
            self._sync_sleep_held = True

        fb_writer = LiveFeedbackWriter(label="preview" if dry_run else "download", enabled=bool(self.cfg.get("auto_save_feedback", True)))

        def _capture_log(m: str):
            fb_writer.write(m)
            self._log(m)

        api_client = OsuApiClient(self.cfg, log_fn=_capture_log)
        self.active_api_client = api_client

        def _job():
            try:
                res = run_sync_engine(
                    self.cfg,
                    self.state_data,
                    dry_run=dry_run,
                    log_fn=_capture_log,
                    progress_fn=lambda pct: self.after(0, lambda: self.progress_var.set(pct)),
                    stop_event=self.stop_event,
                    override_candidates=override_candidates,
                    api_client=api_client,
                )
                if dry_run:
                    self.last_preview_candidates = res["candidates"]
                else:
                    self.last_downloaded_items = res["downloaded"]
                    if res["downloaded"]:
                        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                        self.state_data["last_download"] = now_str
                        self.state_data.setdefault("history", []).append(
                            f"[下載] {now_str} 成功 {len(res['downloaded'])} 張 / 失敗 {len(res['failed'])} 張"
                        )
                        save_state(self.state_data)
                if fb_writer.path is not None:
                    self._log(self._t(f"[回饋檔] 本次完整回饋已即時存檔：{fb_writer.path.name}", f"[Log File] Saved: {fb_writer.path.name}"))
            except Exception as e:
                _capture_log(f"[錯誤] {e}")
                self.after(0, lambda err=str(e): messagebox.showerror(self._t("執行錯誤", "Error"), err))
            finally:
                self.active_api_client = None
                self.after(0, self._on_sync_done)

        self.worker_thread = threading.Thread(target=_job, daemon=True)
        self.worker_thread.start()

    def _on_sync_done(self):
        if self._sync_sleep_held:
            self.sleep_inhibitor.release()
            self._sync_sleep_held = False
        self._set_running_ui(False)
        self._refresh_header_meta()
        self._render_history_box()
        self._refresh_ledger_display(silent=True)

    # ---------- 獨立工具視窗 1：訂閱譜師永久管理庫 ----------
    def _open_mappers_manager(self):
        self.mappers_list = load_subscribed_mappers()
        win = tk.Toplevel(self)
        win.title(self._t("管理訂閱譜師庫（獨立存檔 subscribed_mappers.txt）", "Subscribed Mappers Manager (subscribed_mappers.txt)"))
        win.geometry("760x580")
        win.configure(bg=self.BG)

        add_box = tk.Frame(win, bg=self.SUB_BG, padx=14, pady=10)
        add_box.pack(fill="x")
        add_hdr = tk.Frame(add_box, bg=self.SUB_BG)
        add_hdr.pack(fill="x")
        tk.Label(
            add_hdr,
            text=self._t("新增譜師（支援逗號批次輸入，例：Camellia, Sotarks # 7K，自動去重並即時存檔）：", "Add mappers (comma-separated, optional '# note'; auto-deduped & saved):"),
            bg=self.SUB_BG,
            fg=self.FG,
            font=self.FONT_B,
        ).pack(side="left")
        radar_box = tk.Frame(add_hdr, bg=self.SUB_BG)
        radar_box.pack(side="right")
        add_r = tk.Frame(add_box, bg=self.SUB_BG, pady=4)
        add_r.pack(fill="x")
        ent_add = self._entry(add_r, width=48)
        ent_add.pack(side="left", fill="x", expand=True, padx=(0, 6))

        bar = tk.Frame(win, bg=self.BG, padx=14, pady=6)
        bar.pack(fill="x")
        tk.Label(bar, text=self._t("搜尋：", "Search:"), bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        ent_search = self._entry(bar, width=18)
        ent_search.pack(side="left", padx=(4, 12))

        canvas = tk.Canvas(win, bg=self.BG, highlightthickness=0)
        sb = ttk.Scrollbar(win, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=self.BG, padx=14, pady=4)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)

        lbl_count = tk.Label(win, text="", bg=self.SUB_BG, fg=self.MUTED, font=self.FONT, anchor="w", padx=14, pady=5)
        note_entries_refs: list[tuple[int, tk.Entry]] = []

        def _flush_notes():
            changed = False
            for i, en in note_entries_refs:
                if i < len(self.mappers_list):
                    try:
                        val = en.get().strip()
                        if val != self.mappers_list[i].get("note", ""):
                            self.mappers_list[i]["note"] = val
                            changed = True
                    except Exception:
                        pass
            if changed:
                self.mappers_list = save_subscribed_mappers(self.mappers_list)

        def _persist_and_refresh():
            self.mappers_list = save_subscribed_mappers(self.mappers_list)
            self._update_mappers_button_label()
            self._update_summary_bar()
            _render_rows()

        def _render_rows():
            note_entries_refs.clear()
            for w in inner.winfo_children():
                w.destroy()
            q = ent_search.get().strip().lower()
            shown = 0
            for idx, item in enumerate(self.mappers_list):
                if q and (q not in item["name"].lower() and q not in item.get("note", "").lower()):
                    continue
                shown += 1
                row = tk.Frame(inner, bg=self.BG, pady=2)
                row.pack(fill="x")
                bv = tk.BooleanVar(value=bool(item.get("enabled", True)))

                def _on_chk(i=idx, var=bv):
                    self.mappers_list[i]["enabled"] = var.get()
                    self.mappers_list = save_subscribed_mappers(self.mappers_list)
                    self._update_mappers_button_label()
                    self._update_summary_bar()
                    _update_footer()

                tk.Checkbutton(row, variable=bv, command=_on_chk, bg=self.BG, activebackground=self.BG).pack(side="left")
                tk.Label(row, text=item["name"], width=22, anchor="w", bg=self.BG, fg=self.FG, font=self.FONT_B).pack(side="left", padx=(2, 8))
                ent_note = self._entry(row, width=28)
                ent_note.insert(0, item.get("note", ""))
                ent_note.pack(side="left", fill="x", expand=True, padx=(0, 6))
                note_entries_refs.append((idx, ent_note))

                def _save_note(_e, i=idx, en=ent_note):
                    new_n = en.get().strip()
                    if new_n != self.mappers_list[i].get("note", ""):
                        self.mappers_list[i]["note"] = new_n
                        self.mappers_list = save_subscribed_mappers(self.mappers_list)

                ent_note.bind("<FocusOut>", _save_note)
                ent_note.bind("<Return>", _save_note)

                def _del(i=idx):
                    del self.mappers_list[i]
                    _persist_and_refresh()

                self._btn(row, self._t("刪除", "Del"), _del, padx=6, pady=1).pack(side="right")

            if shown == 0:
                tk.Label(inner, text=self._t("目前無符合譜師，請於上方新增或匯入。", "No mappers yet. Add or import above."), bg=self.BG, fg=self.MUTED, font=self.FONT).pack(pady=20)
            _update_footer()

        def _update_footer():
            en = sum(1 for x in self.mappers_list if x.get("enabled", True))
            lbl_count.configure(
                text=self._t(
                    f"共收藏 {len(self.mappers_list)} 位譜師｜本次已勾選 {en} 位｜獨立檔案：{MAPPERS_FILE.name}（自動備份 .bak）",
                    f"Total: {len(self.mappers_list)} mappers | Active: {en} | File: {MAPPERS_FILE.name} (.bak enabled)",
                )
            )

        def _do_add(_e=None):
            raw = ent_add.get().strip()
            if not raw:
                return
            _flush_notes()
            self.mappers_list, added, skipped = merge_mappers_from_text(self.mappers_list, raw)
            ent_add.delete(0, "end")
            _persist_and_refresh()
            if skipped:
                self._log(self._t(f"[譜師庫] 已新增 {added} 位，自動略過重複 {skipped} 位。", f"[Mappers] Added {added}, skipped {skipped} duplicates."))

        def _set_all(v: bool):
            _flush_notes()
            for x in self.mappers_list:
                x["enabled"] = v
            _persist_and_refresh()

        def _import_txt():
            p = filedialog.askopenfilename(title=self._t("匯入譜師清單 (.txt)", "Import Mappers (.txt)"), filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")], parent=win)
            if not p:
                return
            _flush_notes()
            raw = Path(p).read_text(encoding="utf-8", errors="ignore")
            self.mappers_list, added, skipped = merge_mappers_from_text(self.mappers_list, raw)
            _persist_and_refresh()
            messagebox.showinfo(self._t("匯入完成", "Imported"), self._t(f"已合併新增 {added} 位譜師（略過重複 {skipped} 位）。", f"Merged {added} new mappers ({skipped} duplicates skipped)."), parent=win)

        def _export_txt():
            p = filedialog.asksaveasfilename(title=self._t("匯出譜師清單 (.txt)", "Export Mappers (.txt)"), initialfile="subscribed_mappers_backup.txt", defaultextension=".txt", filetypes=[("Text Files", "*.txt")], parent=win)
            if not p:
                return
            _flush_notes()
            save_subscribed_mappers(self.mappers_list)
            shutil.copy2(MAPPERS_FILE, p)
            messagebox.showinfo(self._t("匯出成功", "Exported"), p, parent=win)

        def _restore_bak():
            bak = MAPPERS_FILE.with_name(MAPPERS_FILE.name + ".bak")
            if not bak.exists():
                messagebox.showinfo(self._t("提示", "Notice"), self._t("尚未有備份檔 (.bak)。", "No .bak backup file found."), parent=win)
                return
            if messagebox.askyesno(self._t("還原備份", "Restore Backup"), self._t("確定要從上一次自動備份還原譜師名單嗎？", "Restore mappers from the last .bak backup?"), parent=win):
                shutil.copy2(bak, MAPPERS_FILE)
                self.mappers_list = load_subscribed_mappers()
                self._update_mappers_button_label()
                self._update_summary_bar()
                _render_rows()

        def _on_win_close():
            _flush_notes()
            win.destroy()

        def _on_radar_imported():
            if not win.winfo_exists():
                return
            self.mappers_list = load_subscribed_mappers()
            self._update_mappers_button_label()
            self._update_summary_bar()
            _render_rows()

        self._btn(
            radar_box,
            self._t("發掘熱門譜師", "Discover Popular Mappers"),
            lambda: (_flush_notes(), self._open_mapper_radar(win, on_imported=_on_radar_imported)),
            primary=True,
            padx=10,
            pady=2,
        ).pack(side="left")
        self._help(radar_box, "mapper_radar", side="left", padx=(4, 0))

        win.protocol("WM_DELETE_WINDOW", _on_win_close)
        self._btn(add_r, self._t("新增", "Add"), _do_add, primary=True, padx=12, pady=3).pack(side="left")
        ent_add.bind("<Return>", _do_add)
        ent_search.bind("<KeyRelease>", lambda _e: _render_rows())

        self._btn(bar, self._t("全選", "All"), lambda: _set_all(True), padx=8, pady=2).pack(side="left", padx=(0, 4))
        self._btn(bar, self._t("全不選", "None"), lambda: _set_all(False), padx=8, pady=2).pack(side="left", padx=(0, 10))
        self._btn(bar, self._t("匯入 .txt", "Import"), _import_txt, padx=8, pady=2).pack(side="left", padx=(0, 4))
        self._btn(bar, self._t("匯出 .txt", "Export"), _export_txt, padx=8, pady=2).pack(side="left", padx=(0, 4))
        self._btn(bar, self._t("還原 .bak", "Restore .bak"), _restore_bak, padx=8, pady=2).pack(side="right")

        lbl_count.pack(side="bottom", fill="x")
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        _render_rows()

    # ---------- 獨立工具視窗 1B：熱門譜師發掘雷達（設定 + 結果視窗） ----------
    def _open_mapper_radar(self, parent_win: tk.Toplevel | None = None, on_imported=None):
        self.cfg = self._collect_cfg_from_ui()
        if not (str(self.cfg.get("oauth_client_id", "")).strip() and str(self.cfg.get("oauth_client_secret", "")).strip()):
            messagebox.showinfo(
                self._t("需要官網 API 金鑰", "Official API Keys Required"),
                self._t(
                    "「發掘熱門譜師」需要透過 osu! 官方 API v2 查詢譜師的圖譜訂閱數（mapping_follower_count）。\n\n"
                    "請先前往「設定與帳本」分頁填入免費的唯讀 OAuth Client ID 與 Client Secret。",
                    "Discover Popular Mappers uses osu! Official API v2 to query mapping_follower_count.\n\n"
                    "Please enter your free read-only OAuth Client ID and Client Secret in 'Settings & Ledger' first.",
                ),
                parent=parent_win or self,
            )
            return

        self.mapper_user_cache = load_mapper_radar_cache()
        win = tk.Toplevel(parent_win or self)
        win.title(self._t("發掘熱門／新人譜師雷達（官方 API v2）", "Popular / Newcomer Mapper Radar (Official API v2)"))
        win.geometry("675x530")
        win.resizable(False, False)
        win.configure(bg=self.BG)

        radar_stop = threading.Event()
        radar_state = {"running": False, "api": None, "sleep_held": False}

        top = tk.Frame(win, bg=self.SUB_BG, padx=16, pady=10)
        top.pack(fill="x")
        hdr = tk.Frame(top, bg=self.SUB_BG)
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text=self._t("批量發掘熱門／潛力新人譜師", "Batch Discover Popular & Newcomer Mappers"),
            bg=self.SUB_BG,
            fg=self.FG,
            font=("Microsoft JhengHei UI", 11, "bold"),
        ).pack(side="left")
        self._help(hdr, "mapper_radar", side="left", padx=(6, 0))
        tk.Label(
            top,
            text=self._t(
                "支援 7 天本機快取、訂閱區間（例 30~150 挖新人）與隨時「停止並檢視結果」直接匯入。",
                "7-day local cache, Min~Max follower range (e.g. 30~150 for newcomers), and Stop & View anytime.",
            ),
            bg=self.SUB_BG,
            fg=self.MUTED,
            font=("Microsoft JhengHei UI", 8),
        ).pack(anchor="w", pady=(3, 0))

        body = tk.Frame(win, bg=self.BG, padx=16, pady=10)
        body.pack(fill="both", expand=True)

        # 1. 遊戲模式（預設 MANIA）
        r_mode = tk.Frame(body, bg=self.BG, pady=4)
        r_mode.pack(fill="x")
        tk.Label(r_mode, text=self._t("遊戲模式", "Game Mode"), width=14, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        var_mode = tk.IntVar(value=3)
        mode_pills: dict[int, MinimalToggle] = {}

        # Mania 鍵數列（動態顯示）
        r_keys = tk.Frame(body, bg=self.BG, pady=4)
        tk.Label(r_keys, text=self._t("Mania 鍵數(選填)", "Mania Keys (Opt.)"), width=14, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        key_pills: dict[str, MinimalToggle] = {}

        def _toggle_key(k: str):
            if k == "all":
                for kk, p in key_pills.items():
                    p.set_active(kk == "all")
            else:
                key_pills["all"].set_active(False)
                if not any(p.is_active() for kk, p in key_pills.items() if kk != "all"):
                    key_pills["all"].set_active(True)

        for k in MANIA_KEY_OPTIONS:
            lbl = self._t("全部", "All") if k == "all" else (self._t("其他", "Other") if k == "other" else f"{k}K")
            pill = MinimalToggle(r_keys, lbl, active=(k == "all"), command=lambda kk=k: _toggle_key(kk))
            pill.pack(side="left", padx=(0, 4))
            key_pills[k] = pill

        def _select_mode(m_int: int):
            var_mode.set(m_int)
            for mm, p in mode_pills.items():
                p.set_active(mm == m_int)
            if m_int == 3:
                r_keys.pack(fill="x", after=r_mode)
            else:
                r_keys.pack_forget()

        for m_int, m_lbl in ((0, "STD"), (1, "TAIKO"), (2, "CATCH"), (3, "MANIA")):
            p = MinimalToggle(r_mode, m_lbl, active=(m_int == 3), command=lambda mi=m_int: _select_mode(mi))
            p.pack(side="left", padx=(0, 5))
            mode_pills[m_int] = p
        r_keys.pack(fill="x", after=r_mode)

        # 2. 訂閱人數區間（最低 ~ 最高選填）+ 選填最低星數
        r_num = tk.Frame(body, bg=self.BG, pady=5)
        r_num.pack(fill="x")
        tk.Label(r_num, text=self._t("訂閱人數區間", "Followers"), width=14, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        ent_min_subs = self._entry(r_num, width=7)
        ent_min_subs.insert(0, "90")
        ent_min_subs.pack(side="left")
        tk.Label(r_num, text=" ~ ", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        ent_max_subs = self._entry(r_num, width=7)
        ent_max_subs.pack(side="left")
        tk.Label(r_num, text=self._t("(右空=不限)", "(max opt.)"), bg=self.BG, fg=self.MUTED, font=("Microsoft JhengHei UI", 8)).pack(side="left", padx=(4, 14))

        tk.Label(r_num, text=self._t("最低星數 ★", "Min ★"), bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        ent_min_star = self._entry(r_num, width=6)
        ent_min_star.pack(side="left", padx=(4, 0))
        tk.Label(r_num, text=self._t("(選填)", "(opt.)"), bg=self.BG, fg=self.MUTED, font=("Microsoft JhengHei UI", 8)).pack(side="left", padx=(4, 0))

        # 3. 採集來源
        r_src = tk.Frame(body, bg=self.BG, pady=4)
        r_src.pack(fill="x")
        tk.Label(r_src, text=self._t("採集來源", "Sources"), width=14, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        var_rlq = tk.BooleanVar(value=True)
        var_gy = tk.BooleanVar(value=False)
        tk.Checkbutton(
            r_src, text="Ranked + Loved + Qualified", variable=var_rlq, bg=self.BG, fg=self.FG, activebackground=self.BG, font=self.FONT
        ).pack(side="left", padx=(0, 14))
        tk.Checkbutton(
            r_src, text=self._t("熱門 Graveyard", "Popular Graveyard"), variable=var_gy, bg=self.BG, fg=self.FG, activebackground=self.BG, font=self.FONT
        ).pack(side="left")

        # 4. 排序與掃描頁數（含挖掘新人：最新上架 / 更新）
        r_sort = tk.Frame(body, bg=self.BG, pady=4)
        r_sort.pack(fill="x")
        tk.Label(r_sort, text=self._t("排序與頁數", "Sort & Pages"), width=14, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        var_fav = tk.BooleanVar(value=True)
        var_plays = tk.BooleanVar(value=True)
        var_newest = tk.BooleanVar(value=False)
        tk.Checkbutton(
            r_sort, text=self._t("最多收藏", "Most Favourited"), variable=var_fav, bg=self.BG, fg=self.FG, activebackground=self.BG, font=self.FONT
        ).pack(side="left", padx=(0, 8))
        tk.Checkbutton(
            r_sort, text=self._t("最多遊玩", "Most Played"), variable=var_plays, bg=self.BG, fg=self.FG, activebackground=self.BG, font=self.FONT
        ).pack(side="left", padx=(0, 8))
        tk.Checkbutton(
            r_sort, text=self._t("最新上架/更新", "Newest/Updated"), variable=var_newest, bg=self.BG, fg=self.FG, activebackground=self.BG, font=self.FONT
        ).pack(side="left", padx=(0, 12))
        tk.Label(r_sort, text=self._t("每組頁數", "Pages"), bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        ent_pages = self._entry(r_sort, width=5)
        ent_pages.insert(0, "20")
        ent_pages.pack(side="left", padx=(4, 0))

        # 5. 加速與持久快取選項
        r_accel = tk.Frame(body, bg=self.BG, pady=4)
        r_accel.pack(fill="x")
        tk.Label(r_accel, text=self._t("快取與過濾", "Cache & Skip"), width=14, anchor="w", bg=self.BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        var_use_cache = tk.BooleanVar(value=True)
        var_skip_sub = tk.BooleanVar(value=True)
        tk.Checkbutton(
            r_accel,
            text=self._t(f"使用本機快取（略過 {MAPPER_CACHE_TTL_DAYS} 天內已查過）", f"Use local cache (skip queried within {MAPPER_CACHE_TTL_DAYS}d)"),
            variable=var_use_cache,
            bg=self.BG,
            fg=self.FG,
            activebackground=self.BG,
            font=self.FONT,
        ).pack(side="left", padx=(0, 10))
        tk.Checkbutton(
            r_accel,
            text=self._t("略過已在訂閱名單內的譜師", "Skip already subscribed"),
            variable=var_skip_sub,
            bg=self.BG,
            fg=self.FG,
            activebackground=self.BG,
            font=self.FONT,
        ).pack(side="left")

        # 6. 進度區
        prog_box = tk.Frame(body, bg=self.SUB_BG, padx=12, pady=10)
        prog_box.pack(fill="x", pady=(10, 10))

        def _ready_status_text() -> str:
            fresh_cnt = sum(1 for v in self.mapper_user_cache.values() if is_mapper_cache_fresh(v))
            return self._t(
                f"準備就緒（本機持久快取：{len(self.mapper_user_cache)} 筆／7 天內有效 {fresh_cnt} 筆）。點擊「開始掃描」啟動。",
                f"Ready (local cache: {len(self.mapper_user_cache)} total / {fresh_cnt} fresh within 7d). Click Start Scan.",
            )

        lbl_prog = tk.Label(
            prog_box,
            text=_ready_status_text(),
            bg=self.SUB_BG,
            fg=self.FG,
            font=self.FONT,
            anchor="w",
            wraplength=600,
            justify="left",
        )
        lbl_prog.pack(fill="x")
        pbar = ttk.Progressbar(prog_box, mode="determinate", maximum=100)
        pbar.pack(fill="x", pady=(8, 0))

        # 7. 底部按鈕
        act = tk.Frame(body, bg=self.BG, pady=4)
        act.pack(fill="x")

        def _release_radar_sleep():
            if radar_state["sleep_held"]:
                self.sleep_inhibitor.release()
                radar_state["sleep_held"] = False

        def _update_prog(pct: float, info: tuple):
            if not win.winfo_exists():
                return
            pbar["value"] = pct
            kind = info[0]
            if kind == "scan":
                _, ti, tt, st_u, sb, pg, mp, sc, uu, found_n = info
                sb_map = {
                    "favourites_desc": self._t("收藏", "Fav"),
                    "plays_desc": self._t("遊玩", "Plays"),
                    "ranked_desc": self._t("最新上架", "Newest"),
                    "updated_desc": self._t("最新更新", "Updated"),
                }
                sb_txt = sb_map.get(sb, sb)
                lbl_prog.configure(
                    text=self._t(
                        f"階段 1/2：掃描譜面集 [{ti}/{tt} {st_u}/{sb_txt}] 第 {pg}/{mp} 頁｜已檢視 {sc} 組、萃取 {uu} 位待查譜師...",
                        f"Phase 1/2: Scanning [{ti}/{tt} {st_u}/{sb_txt}] p.{pg}/{mp} | {sc} sets, {uu} mappers...",
                    )
                )
            elif kind == "users":
                _, idx, tot, found_n, eta, cname, skip_n, hit_n = info
                eta_s = _format_eta_seconds(eta, self.lang)
                extra = []
                if hit_n:
                    extra.append(self._t(f"快取命中 {hit_n}", f"Cache {hit_n}"))
                if skip_n:
                    extra.append(self._t(f"略過失敗 {skip_n}", f"Skipped {skip_n}"))
                ext_s = ("｜" + " · ".join(extra)) if extra else ""
                lbl_prog.configure(
                    text=self._t(
                        f"階段 2/2：查詢譜師 {idx}/{tot}（{cname}）｜已達標 {found_n} 位{ext_s}｜預估剩餘 {eta_s}",
                        f"Phase 2/2: Checking {idx}/{tot} ({cname}) | Found: {found_n}{ext_s} | ETA {eta_s}",
                    )
                )
                if radar_state["running"] and not radar_stop.is_set():
                    if found_n > 0:
                        btn_stop.configure(text=self._t(f"停止並檢視結果 ({found_n})", f"Stop & View ({found_n})"))
                    else:
                        btn_stop.configure(text=self._t("停止", "Stop"))
            elif kind == "done":
                _, found_n, tot, sc, stopped, skip_n, err_note, hit_n, skip_ex = info
                if err_note:
                    tag = self._t("遇異常已保留結果", "Partial results kept after error")
                elif stopped:
                    tag = self._t("已停止並保留結果", "Stopped (partial results kept)")
                else:
                    tag = self._t("掃描完成", "Scan complete")
                notes = []
                if hit_n:
                    notes.append(self._t(f"快取命中 {hit_n}", f"cache {hit_n}"))
                if skip_ex:
                    notes.append(self._t(f"略過已訂閱 {skip_ex}", f"subscribed {skip_ex}"))
                if skip_n:
                    notes.append(self._t(f"逾時略過 {skip_n}", f"errors {skip_n}"))
                note_s = f"（{' / '.join(notes)}）" if notes else ""
                lbl_prog.configure(
                    text=self._t(
                        f"{tag}！檢視 {sc} 組譜面、{tot} 位譜師，找到 {found_n} 位達標譜師{note_s}。",
                        f"{tag}! Scanned {sc} sets / {tot} mappers; found {found_n} matching mappers{note_s}.",
                    )
                )

        def _clear_cache():
            if radar_state["running"]:
                return
            if not self.mapper_user_cache and not MAPPER_CACHE_FILE.exists():
                messagebox.showinfo(self._t("提示", "Notice"), self._t("目前尚無快取資料。", "Cache is already empty."), parent=win)
                return
            if messagebox.askyesno(
                self._t("清除快取", "Clear Cache"),
                self._t(
                    f"確定要清除本機譜師雷達快取（共 {len(self.mapper_user_cache)} 筆）嗎？\n清除後下次掃描將重新向官網 API 查詢最新訂閱數。",
                    f"Clear local Mapper Radar cache ({len(self.mapper_user_cache)} entries)?\nNext scan will re-query live follower counts.",
                ),
                parent=win,
            ):
                clear_mapper_radar_cache()
                self.mapper_user_cache.clear()
                lbl_prog.configure(text=_ready_status_text())
                self._log(self._t("[譜師雷達] 已清除本機持久快取 (mapper_radar_cache.json)。", "[Mapper Radar] Local cache cleared."))

        def _start_scan():
            if radar_state["running"]:
                return
            try:
                min_subs = parse_optional_int(ent_min_subs.get(), self._t("最低訂閱人數", "Min Followers"), 0, 1000000)
                if min_subs is None:
                    min_subs = 0
                max_subs = parse_optional_int(ent_max_subs.get(), self._t("最高訂閱人數", "Max Followers"), 0, 1000000)
                if max_subs is not None and max_subs < min_subs:
                    raise ValueError(self._t("最高訂閱人數不可小於最低訂閱人數。", "Max followers cannot be less than Min followers."))
                min_star = parse_optional_float(ent_min_star.get(), self._t("最低星數", "Min Stars"), 0, 30)
                pages_n = parse_optional_int(ent_pages.get(), self._t("每組頁數", "Pages"), 1, 200) or 20
            except ValueError as ve:
                messagebox.showerror(self._t("參數錯誤", "Invalid Input"), str(ve), parent=win)
                return

            if not var_rlq.get() and not var_gy.get():
                messagebox.showinfo(self._t("提示", "Notice"), self._t("請至少勾選一種採集來源。", "Select at least one source."), parent=win)
                return
            sorts_sel = []
            if var_fav.get():
                sorts_sel.append("favourites_desc")
            if var_plays.get():
                sorts_sel.append("plays_desc")
            if var_newest.get():
                sorts_sel.append("newest")
            if not sorts_sel:
                messagebox.showinfo(self._t("提示", "Notice"), self._t("請至少勾選一種排序方式。", "Select at least one sort order."), parent=win)
                return

            mode_int = var_mode.get()
            sel_keys = [k for k, p in key_pills.items() if p.is_active()] or ["all"]
            cfg_copy = self._collect_cfg_from_ui()
            existing_names = {x["name"] for x in load_subscribed_mappers()} if var_skip_sub.get() else set()

            radar_stop.clear()
            radar_state["running"] = True
            if bool(cfg_copy.get("prevent_sleep", True)) and not radar_state["sleep_held"]:
                self.sleep_inhibitor.acquire()
                radar_state["sleep_held"] = True
            btn_start.configure(state="disabled")
            btn_clear_cache.configure(state="disabled")
            btn_stop.configure(state="normal", text=self._t("停止", "Stop"))
            pbar["value"] = 0

            def _worker():
                api = OsuApiClient(cfg_copy, log_fn=lambda m: self.after(0, lambda msg=m: self._log(f"[譜師雷達] {msg}")))
                radar_state["api"] = api
                try:
                    res = discover_popular_mappers(
                        api=api,
                        mode_int=mode_int,
                        min_followers=min_subs,
                        max_followers=max_subs,
                        min_stars=min_star,
                        mania_keys=sel_keys,
                        include_rlq=var_rlq.get(),
                        include_graveyard=var_gy.get(),
                        sorts=sorts_sel,
                        max_pages=pages_n,
                        user_cache=self.mapper_user_cache,
                        use_disk_cache=var_use_cache.get(),
                        skip_existing_mappers=var_skip_sub.get(),
                        existing_mapper_names=existing_names,
                        stop_event=radar_stop,
                        progress_cb=lambda pct, info: self.after(0, lambda p=pct, i=info: _update_prog(p, i)),
                    )

                    def _finish():
                        radar_state["running"] = False
                        radar_state["api"] = None
                        _release_radar_sleep()
                        if not win.winfo_exists():
                            return
                        btn_start.configure(state="normal")
                        btn_clear_cache.configure(state="normal")
                        btn_stop.configure(state="disabled", text=self._t("停止", "Stop"))
                        if not res["mappers"]:
                            rng_s = f"{min_subs} ~ {max_subs}" if max_subs is not None else f"≥ {min_subs}"
                            messagebox.showinfo(
                                self._t("查無達標譜師", "No Matches"),
                                self._t(
                                    f"本次檢視 {res['scanned_sets']} 組譜面（{res['unique_uids']} 位待查譜師），尚未找到訂閱數 {rng_s} 的譜師。\n可嘗試調整訂閱區間、取消「略過已訂閱」或增加掃描頁數。",
                                    f"Scanned {res['scanned_sets']} sets ({res['unique_uids']} mappers), no mappers matching {rng_s} followers found.",
                                ),
                                parent=win,
                            )
                            return
                        self._open_mapper_radar_results(
                            parent_win=win,
                            result=res,
                            mode_int=mode_int,
                            min_followers=min_subs,
                            max_followers=max_subs,
                            on_imported=on_imported,
                        )

                    self.after(0, _finish)
                except Exception as exc:
                    err_msg = str(exc)

                    def _on_err():
                        radar_state["running"] = False
                        radar_state["api"] = None
                        _release_radar_sleep()
                        if not win.winfo_exists():
                            return
                        btn_start.configure(state="normal")
                        btn_clear_cache.configure(state="normal")
                        btn_stop.configure(state="disabled", text=self._t("停止", "Stop"))
                        lbl_prog.configure(text=self._t(f"發生錯誤：{err_msg}", f"Error: {err_msg}"))
                        messagebox.showerror(self._t("雷達掃描失敗", "Radar Failed"), err_msg, parent=win)

                    self.after(0, _on_err)

            threading.Thread(target=_worker, daemon=True).start()

        def _stop_scan():
            radar_stop.set()
            api = radar_state.get("api")
            if api is not None:
                api.abort_active_transfer()
            if win.winfo_exists():
                lbl_prog.configure(text=self._t("正在安全中止並開啟已達標譜師清單...", "Stopping safely and opening found mappers..."))
                btn_stop.configure(state="disabled")

        def _on_close():
            radar_stop.set()
            api = radar_state.get("api")
            if api is not None:
                api.abort_active_transfer()
            _release_radar_sleep()
            win.destroy()

        btn_start = self._btn(act, self._t("開始掃描", "Start Scan"), _start_scan, primary=True, padx=16, pady=5)
        btn_start.pack(side="left", padx=(0, 8))
        btn_stop = self._btn(act, self._t("停止", "Stop"), _stop_scan, padx=14, pady=5)
        btn_stop.configure(state="disabled")
        btn_stop.pack(side="left", padx=(0, 8))
        btn_clear_cache = self._btn(act, self._t("清除快取", "Clear Cache"), _clear_cache, padx=10, pady=5)
        btn_clear_cache.pack(side="left")
        self._btn(act, self._t("關閉", "Close"), _on_close, padx=12, pady=5).pack(side="right")

        win.protocol("WM_DELETE_WINDOW", _on_close)

    def _open_mapper_radar_results(
        self,
        parent_win: tk.Toplevel | None,
        result: dict,
        mode_int: int,
        min_followers: int,
        max_followers: int | None = None,
        on_imported=None,
    ):
        mappers = result.get("mappers") or []
        mode_lbl = MODE_INT_TO_LABEL.get(mode_int, "MANIA")
        win = tk.Toplevel(parent_win or self)
        if result.get("error"):
            stopped_suffix = self._t("（過程遇異常・已保留已找到結果）", " (Partial Results Kept)")
        elif result.get("stopped"):
            stopped_suffix = self._t("（中途停止・已保留結果）", " (Stopped Early)")
        else:
            stopped_suffix = ""
        skip_cnt = int(result.get("skipped_errors") or 0)
        hit_cnt = int(result.get("cache_hits") or 0)
        extra_bits = []
        if hit_cnt:
            extra_bits.append(self._t(f"快取命中 {hit_cnt}", f"cache {hit_cnt}"))
        if skip_cnt:
            extra_bits.append(self._t(f"略過失敗 {skip_cnt}", f"skipped {skip_cnt}"))
        skip_note = ("｜" + " / ".join(extra_bits)) if extra_bits else ""
        range_zh = f"訂閱 {min_followers}~{max_followers}" if max_followers is not None else f"訂閱 ≥ {min_followers}"
        range_en = f"{min_followers}~{max_followers} subs" if max_followers is not None else f">= {min_followers} subs"
        win.title(
            self._t(
                f"譜師發掘結果（{mode_lbl}｜{range_zh}｜共 {len(mappers)} 位）{stopped_suffix}",
                f"Mapper Radar Results ({mode_lbl} | {range_en} | {len(mappers)} found){stopped_suffix}",
            )
        )
        win.geometry("820x580")
        win.configure(bg=self.BG)

        top = tk.Frame(win, bg=self.SUB_BG, padx=14, pady=9)
        top.pack(fill="x")
        tk.Label(
            top,
            text=self._t(
                f"共找到 {len(mappers)} 位達標譜師（檢視 {result.get('scanned_sets', 0)} 組譜面／{result.get('unique_uids', 0)} 位譜師{skip_note}）｜雙擊任一列直接開啟官網主頁",
                f"Found {len(mappers)} mappers ({result.get('scanned_sets', 0)} sets / {result.get('unique_uids', 0)} unique{skip_note}) | Double-click any row to open osu! profile",
            ),
            bg=self.SUB_BG,
            fg=self.FG,
            font=self.FONT_B,
        ).pack(anchor="w")

        bar = tk.Frame(win, bg=self.BG, padx=14, pady=6)
        bar.pack(fill="x")
        lbl_sel = tk.Label(bar, text="", bg=self.BG, fg=self.MUTED, font=self.FONT)

        table_wrap = tk.Frame(win, bg=self.BG, padx=14)
        table_wrap.pack(fill="both", expand=True)

        cols = ("chk", "name", "subs", "url")
        tree = ttk.Treeview(table_wrap, columns=cols, show="headings", selectmode="browse")
        tree.heading("chk", text=self._t("選取", "Pick"))
        tree.heading("name", text=self._t("譜師名稱", "Mapper"))
        tree.heading("subs", text=self._t("圖譜訂閱數", "Followers"))
        tree.heading("url", text=self._t("官網主頁（雙擊開啟）", "Profile URL (Double-click)"))
        tree.column("chk", width=52, anchor="center", stretch=False)
        tree.column("name", width=210, anchor="w")
        tree.column("subs", width=110, anchor="center", stretch=False)
        tree.column("url", width=360, anchor="w")

        sb = ttk.Scrollbar(table_wrap, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        checked_map: dict[str, bool] = {}
        item_data: dict[str, dict] = {}
        for idx, mp in enumerate(mappers):
            iid = str(idx)
            checked_map[iid] = True
            item_data[iid] = mp
            tree.insert("", "end", iid=iid, values=("☑", mp["username"], f"{mp['mapping_follower_count']:,}", mp["url"]))

        def _refresh_sel_label():
            cnt = sum(1 for v in checked_map.values() if v)
            lbl_sel.configure(text=self._t(f"已勾選 {cnt} / {len(mappers)} 位（點擊左側 ☑ 切換勾選）", f"Selected {cnt} / {len(mappers)} (click ☑ to toggle)"))

        def _toggle_iid(iid: str):
            if iid not in checked_map:
                return
            checked_map[iid] = not checked_map[iid]
            mp = item_data[iid]
            tree.item(iid, values=("☑" if checked_map[iid] else "☐", mp["username"], f"{mp['mapping_follower_count']:,}", mp["url"]))
            _refresh_sel_label()

        def _set_all(v: bool):
            for iid, mp in item_data.items():
                checked_map[iid] = v
                tree.item(iid, values=("☑" if v else "☐", mp["username"], f"{mp['mapping_follower_count']:,}", mp["url"]))
            _refresh_sel_label()

        def _on_click(event):
            region = tree.identify("region", event.x, event.y)
            col = tree.identify_column(event.x)
            iid = tree.identify_row(event.y)
            if region == "cell" and col == "#1" and iid:
                _toggle_iid(iid)

        def _on_double_click(event):
            if tree.identify_column(event.x) == "#1":
                return
            iid = tree.identify_row(event.y)
            if iid and iid in item_data:
                webbrowser.open(item_data[iid]["url"])

        def _on_space(_event):
            sel = tree.selection()
            if sel:
                _toggle_iid(sel[0])

        tree.bind("<Button-1>", _on_click)
        tree.bind("<Double-1>", _on_double_click)
        tree.bind("<space>", _on_space)

        self._btn(bar, self._t("全選", "Select All"), lambda: _set_all(True), padx=10, pady=2).pack(side="left", padx=(0, 6))
        self._btn(bar, self._t("全不選", "Unselect All"), lambda: _set_all(False), padx=10, pady=2).pack(side="left", padx=(0, 12))
        lbl_sel.pack(side="left")
        _refresh_sel_label()

        # 底部匯入選項與動作列
        foot = tk.Frame(win, bg=self.SUB_BG, padx=14, pady=10)
        foot.pack(fill="x", pady=(8, 0))

        opt_row = tk.Frame(foot, bg=self.SUB_BG)
        opt_row.pack(fill="x", pady=(0, 8))
        tk.Label(opt_row, text=self._t("匯入譜師庫後的預設狀態：", "Imported mapper status:"), bg=self.SUB_BG, fg=self.MUTED, font=self.FONT).pack(side="left")
        var_imp_enabled = tk.BooleanVar(value=True)
        tk.Radiobutton(
            opt_row,
            text=self._t("直接啟用 [x]", "Enabled [x]"),
            variable=var_imp_enabled,
            value=True,
            bg=self.SUB_BG,
            fg=self.FG,
            activebackground=self.SUB_BG,
            font=self.FONT,
        ).pack(side="left", padx=(8, 12))
        tk.Radiobutton(
            opt_row,
            text=self._t("先暫停 [ ]（避免一次掃描過久）", "Paused [ ] (avoid overly long scans)"),
            variable=var_imp_enabled,
            value=False,
            bg=self.SUB_BG,
            fg=self.FG,
            activebackground=self.SUB_BG,
            font=self.FONT,
        ).pack(side="left")

        btn_row = tk.Frame(foot, bg=self.SUB_BG)
        btn_row.pack(fill="x")

        def _get_picked() -> list[dict]:
            return [item_data[iid] for iid, flag in checked_map.items() if flag]

        def _import_selected():
            picked = _get_picked()
            if not picked:
                messagebox.showinfo(self._t("提示", "Notice"), self._t("請至少勾選一位譜師。", "Please select at least one mapper."), parent=win)
                return
            enable_flag = bool(var_imp_enabled.get())
            new_entries = [
                {
                    "name": mp["username"],
                    "enabled": enable_flag,
                    "note": f"{mode_lbl} | {mp['mapping_follower_count']} subs",
                }
                for mp in picked
            ]
            current = load_subscribed_mappers()
            merged, added, skipped = merge_mappers_entries(current, new_entries)
            self.mappers_list = save_subscribed_mappers(merged)
            self._update_mappers_button_label()
            self._update_summary_bar()
            if on_imported:
                try:
                    on_imported()
                except Exception:
                    pass
            state_lbl = self._t("啟用", "Enabled") if enable_flag else self._t("暫停", "Paused")
            self._log(
                self._t(
                    f"[譜師雷達] 已匯入 {added} 位熱門譜師（預設{state_lbl}，自動略過重複 {skipped} 位，已自動備份 .bak）。",
                    f"[Mapper Radar] Imported {added} mappers ({state_lbl}, {skipped} duplicates skipped, .bak saved).",
                )
            )
            messagebox.showinfo(
                self._t("匯入完成", "Import Complete"),
                self._t(
                    f"已將 {added} 位新譜師寫入 subscribed_mappers.txt（自動略過重複 {skipped} 位，並已自動備份 .bak）。\n預設狀態：{state_lbl}",
                    f"Merged {added} new mappers into subscribed_mappers.txt ({skipped} duplicates skipped; .bak created).\nDefault status: {state_lbl}",
                ),
                parent=win,
            )

        def _export_links():
            picked = _get_picked()
            if not picked:
                messagebox.showinfo(self._t("提示", "Notice"), self._t("請至少勾選一位譜師再匯出。", "Please select at least one mapper to export."), parent=win)
                return
            default_name = f"popular_mappers_{mode_lbl.lower()}_{datetime.date.today().isoformat()}.txt"
            p = filedialog.asksaveasfilename(
                title=self._t("匯出官網連結清單 (.txt)", "Export Profile Links (.txt)"),
                initialfile=default_name,
                defaultextension=".txt",
                filetypes=[("Text Files", "*.txt")],
                parent=win,
            )
            if not p:
                return
            lines = [f"{mp['username']} | {mp['mapping_follower_count']} | {mp['url']}" for mp in picked]
            Path(p).write_text("\n".join(lines) + "\n", encoding="utf-8")
            messagebox.showinfo(self._t("匯出成功", "Exported"), self._t(f"已匯出 {len(picked)} 筆譜師連結至：\n{p}", f"Exported {len(picked)} mapper links to:\n{p}"), parent=win)

        self._btn(btn_row, self._t("一鍵匯入訂閱譜師庫", "Import Selected to Mappers"), _import_selected, primary=True, padx=14, pady=5).pack(side="left", padx=(0, 8))
        self._btn(btn_row, self._t("匯出官網連結清單 (.txt)", "Export Profile Links (.txt)"), _export_links, padx=12, pady=5).pack(side="left")
        self._btn(btn_row, self._t("關閉", "Close"), win.destroy, padx=12, pady=5).pack(side="right")

    # ---------- 獨立工具視窗 2：勾選預覽清單 ----------
    def _open_preview_picker(self):
        if not self.last_preview_candidates:
            return
        win = tk.Toplevel(self)
        win.title(self._t(f"勾選欲下載譜面（共 {len(self.last_preview_candidates)} 首）", f"Pick Maps to Download ({len(self.last_preview_candidates)})"))
        win.geometry("880x560")
        win.configure(bg=self.BG)

        top = tk.Frame(win, bg=self.SUB_BG, padx=12, pady=8)
        top.pack(fill="x")
        vars_list: list[tuple[tk.BooleanVar, dict]] = []

        def _set_all(v: bool):
            for bv, _ in vars_list:
                bv.set(v)

        self._btn(top, self._t("全選", "Select All"), lambda: _set_all(True), padx=10, pady=2).pack(side="left", padx=(0, 6))
        self._btn(top, self._t("全不選", "Unselect All"), lambda: _set_all(False), padx=10, pady=2).pack(side="left")

        def _confirm():
            picked = [item for bv, item in vars_list if bv.get()]
            if not picked:
                messagebox.showinfo(self._t("提示", "Notice"), self._t("請至少勾選一首譜面。", "Please select at least one map."), parent=win)
                return
            win.destroy()
            self._start_sync(dry_run=False, override_candidates=picked)

        self._btn(top, self._t("下載已勾選譜面", "Download Selected"), _confirm, primary=True, padx=14, pady=3).pack(side="right")

        canvas = tk.Canvas(win, bg=self.BG, highlightthickness=0)
        sb = ttk.Scrollbar(win, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=self.BG, padx=12, pady=8)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        for idx, item in enumerate(self.last_preview_candidates, 1):
            bv = tk.BooleanVar(value=True)
            vars_list.append((bv, item))
            tk.Checkbutton(inner, text=format_item_line(item, f"#{idx}"), variable=bv, bg=self.BG, fg=self.FG, activebackground=self.BG, anchor="w", font=self.FONT_MONO).pack(fill="x", anchor="w", pady=1)

    # ---------- 獨立工具視窗 3：批次 ID / 網址下載（收進工具箱） ----------
    def _open_batch_window(self):
        win = tk.Toplevel(self)
        win.title(self._tr("tool_batch"))
        win.geometry("760x480")
        win.configure(bg=self.BG)

        wrap = tk.Frame(win, bg=self.BG, padx=16, pady=12)
        wrap.pack(fill="both", expand=True)
        tk.Label(
            wrap,
            text=self._t("貼上任意文字、osu! 譜面網址或數字 ID，自動去重並略過本機已有：", "Paste any text, osu! beatmapset URLs, or numeric IDs:"),
            bg=self.BG,
            fg=self.FG,
            font=self.FONT_B,
        ).pack(anchor="w", pady=(0, 6))
        txt_in = scrolledtext.ScrolledText(wrap, bg="#FFFFFF", fg="#111111", font=self.FONT_MONO, relief="solid", bd=1, height=14)
        txt_in.pack(fill="both", expand=True)

        bar = tk.Frame(wrap, bg=self.BG, pady=10)
        bar.pack(fill="x")
        lbl_st = tk.Label(bar, text="", bg=self.BG, fg=self.MUTED, font=self.FONT)

        def _parse():
            ids = extract_beatmapset_ids_from_text(txt_in.get("1.0", "end"))
            lbl_st.configure(text=self._t(f"共解析出 {len(ids)} 個不重複 ID。", f"Parsed {len(ids)} unique IDs."))

        def _start():
            if self.worker_thread and self.worker_thread.is_alive():
                messagebox.showinfo(self._t("提示", "Notice"), self._t("目前已有下載任務執行中。", "A download task is already running."), parent=win)
                return
            ids = extract_beatmapset_ids_from_text(txt_in.get("1.0", "end"))
            if not ids:
                messagebox.showinfo(self._t("提示", "Notice"), self._t("找不到有效的譜面網址或 ID。", "No valid beatmap URLs or IDs found."), parent=win)
                return
            self._auto_save_config()
            dl_dir = Path(self.cfg["download_dir"])
            dl_dir.mkdir(parents=True, exist_ok=True)
            owned = (
                collect_owned_ids(self.cfg["songs_dir"], dl_dir, self.cfg.get("ignore_history_txt", False))
                if self.cfg.get("skip_owned", True)
                else set()
            )
            todo = [sid for sid in ids if sid not in owned]
            if not todo:
                messagebox.showinfo(self._t("提示", "Notice"), self._t("這些譜面你本機都已經擁有了！", "You already own all these maps!"), parent=win)
                return
            win.destroy()
            self._switch_tab("sync")
            self._log(f"[批次下載] 解析 {len(ids)} 筆，略過本機已有 {len(ids) - len(todo)} 筆，待下載 {len(todo)} 筆。")
            cands = [
                {
                    "id": sid, "artist": "Batch", "title": f"Beatmapset_{sid}", "creator": "Unknown",
                    "status": "BATCH", "date_str": "----",
                    "best": {"mode_int": 3, "star": 0.0, "cs": None, "ar": None, "od": None, "hp": None, "bpm": None, "ln_ratio": None},
                }
                for sid in todo
            ]
            self._start_sync(dry_run=False, override_candidates=cands)

        self._btn(bar, self._t("解析預覽 ID", "Parse IDs"), _parse, padx=12, pady=4).pack(side="left", padx=(0, 6))
        self._btn(bar, self._t("開始批次下載", "Start Download"), _start, primary=True, padx=14, pady=4).pack(side="left", padx=(0, 6))
        self._btn(bar, self._t("清空", "Clear"), lambda: txt_in.delete("1.0", "end"), padx=10, pady=4).pack(side="left")
        lbl_st.pack(side="left", padx=12)

    # ---------- 獨立工具視窗 4：玩家 PP 榜查詢（收進工具箱） ----------
    def _open_pp_window(self):
        win = tk.Toplevel(self)
        win.title(self._tr("tool_pp"))
        win.geometry("920x580")
        win.configure(bg=self.BG)

        wrap = tk.Frame(win, bg=self.BG, padx=16, pady=12)
        wrap.pack(fill="both", expand=True)
        top = tk.Frame(wrap, bg=self.BG)
        top.pack(fill="x", pady=(0, 8))

        tk.Label(top, text=self._t("玩家名稱 / ID：", "Player / ID:"), bg=self.BG, fg=self.FG, font=self.FONT).pack(side="left")
        ent_u = self._entry(top, width=20)
        ent_u.pack(side="left", padx=(4, 10))
        tk.Label(top, text=self._t("模式：", "Mode:"), bg=self.BG, fg=self.FG, font=self.FONT).pack(side="left")
        var_m = tk.StringVar(value="MANIA")
        ttk.Combobox(top, textvariable=var_m, state="readonly", width=8, values=["STD", "TAIKO", "CATCH", "MANIA"]).pack(side="left", padx=(4, 10))
        tk.Label(top, text=self._t("前幾名：", "Top N:"), bg=self.BG, fg=self.FG, font=self.FONT).pack(side="left")
        ent_l = self._entry(top, width=5)
        ent_l.insert(0, "50")
        ent_l.pack(side="left", padx=(4, 10))

        lbl_info = tk.Label(wrap, text=self._t("需於「設定與帳本」綁定官網 API v2 金鑰。", "Requires Official API v2 keys in Settings & Ledger."), bg=self.BG, fg=self.MUTED, font=self.FONT)
        lbl_info.pack(anchor="w", pady=(0, 6))

        cols = ("rank", "pp", "acc", "mods", "star", "title", "owned")
        tree = ttk.Treeview(wrap, columns=cols, show="headings", height=18)
        col_defs = [
            ("rank", "#", 45),
            ("pp", "PP", 75),
            ("acc", self._t("準確率", "Accuracy"), 80),
            ("mods", "Mods", 80),
            ("star", self._t("星數", "Stars"), 70),
            ("title", self._t("譜面名稱 / 難度", "Beatmap / Difficulty"), 440),
            ("owned", self._t("本機狀態", "Status"), 85),
        ]
        for cid, htxt, w in col_defs:
            tree.heading(cid, text=htxt)
            tree.column(cid, width=w, anchor="w" if cid == "title" else "center")
        ysb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ysb.set)

        local_scores: list[dict] = []

        def _fetch():
            u = ent_u.get().strip()
            if not u:
                return
            try:
                lim = int(ent_l.get().strip() or "50")
            except ValueError:
                lim = 50
            m_int = {"STD": 0, "TAIKO": 1, "CATCH": 2, "MANIA": 3}.get(var_m.get(), 3)
            self._auto_save_config()
            lbl_info.configure(text=self._t("查詢中...", "Fetching..."))

            def _job():
                try:
                    api = OsuApiClient(self.cfg, log_fn=self._log)
                    u_data, scores = api.fetch_player_best(u, m_int, lim)
                    owned = collect_owned_ids(self.cfg["songs_dir"], Path(self.cfg["download_dir"]), self.cfg.get("ignore_history_txt", False))
                    local_scores.clear()
                    local_scores.extend(scores)

                    def _fill():
                        for r in tree.get_children():
                            tree.delete(r)
                        pp_tot = (u_data.get("statistics") or {}).get("pp", 0)
                        lbl_info.configure(text=self._t(f"玩家：{u_data.get('username')}（總 PP：{pp_tot:.1f}）｜{len(scores)} 筆 BP", f"Player: {u_data.get('username')} (PP: {pp_tot:.1f}) | {len(scores)} plays"))
                        for i, sc in enumerate(scores, 1):
                            bm = sc.get("beatmap") or {}
                            bset = sc.get("beatmapset") or {}
                            sid = bset.get("id") or bm.get("beatmapset_id")
                            mods = ",".join(sc.get("mods") or []) or "NM"
                            title = f"{bset.get('artist', '')} - {bset.get('title', '')} [{bm.get('version', '')}]"
                            st = self._t("已擁有", "Owned") if (isinstance(sid, int) and sid in owned) else self._t("未擁有", "Missing")
                            tree.insert("", "end", values=(i, f"{float(sc.get('pp') or 0):.1f}", f"{float(sc.get('accuracy') or 0)*100:.2f}%", mods, f"{float(bm.get('difficulty_rating') or 0):.2f}★", title, st))

                    self.after(0, _fill)
                except Exception as e:
                    self.after(0, lambda err=str(e): (lbl_info.configure(text=err), messagebox.showerror(self._t("查詢失敗", "Failed"), err, parent=win)))

            threading.Thread(target=_job, daemon=True).start()

        def _dl_missing():
            if not local_scores:
                return
            self._auto_save_config()
            owned = collect_owned_ids(self.cfg["songs_dir"], Path(self.cfg["download_dir"]), self.cfg.get("ignore_history_txt", False))
            seen = set()
            cands = []
            for sc in local_scores:
                bm = sc.get("beatmap") or {}
                bset = sc.get("beatmapset") or {}
                sid = bset.get("id") or bm.get("beatmapset_id")
                if not isinstance(sid, int) or sid in owned or sid in seen:
                    continue
                seen.add(sid)
                cands.append(
                    {
                        "id": sid, "artist": str(bset.get("artist", "Unknown")), "title": str(bset.get("title", "Unknown")),
                        "creator": str(bset.get("creator", "Unknown")), "status": "PP_BEST", "date_str": "----",
                        "best": {
                            "mode_int": get_bm_mode_int(bm), "star": float(bm.get("difficulty_rating") or 0.0),
                            "cs": bm.get("cs"), "ar": bm.get("ar"), "od": bm.get("accuracy"), "hp": bm.get("drain"),
                            "bpm": bm.get("bpm"), "ln_ratio": compute_mania_ln_ratio(bm) if get_bm_mode_int(bm) == 3 else None,
                        },
                    }
                )
            if not cands:
                messagebox.showinfo(self._t("提示", "Notice"), self._t("榜上譜面你都已擁有！", "You already own all maps!"), parent=win)
                return
            win.destroy()
            self._switch_tab("sync")
            self._start_sync(dry_run=False, override_candidates=cands)

        def _export():
            if not local_scores:
                return
            p = filedialog.asksaveasfilename(title=self._t("匯出 PP 榜", "Export Top Plays"), defaultextension=".txt", filetypes=[("Text Files", "*.txt")], parent=win)
            if not p:
                return
            lines = []
            for i, sc in enumerate(local_scores, 1):
                bm = sc.get("beatmap") or {}
                bset = sc.get("beatmapset") or {}
                sid = bset.get("id") or bm.get("beatmapset_id")
                mods = ",".join(sc.get("mods") or []) or "NM"
                lines.append(f"#{i:02d} | {float(sc.get('pp') or 0):.1f}pp | {float(sc.get('accuracy') or 0)*100:.2f}% | {mods} | {float(bm.get('difficulty_rating') or 0):.2f}★ | {bset.get('artist', '')} - {bset.get('title', '')} [{bm.get('version', '')}] | https://osu.ppy.sh/beatmapsets/{sid}")
            Path(p).write_text("\n".join(lines) + "\n", encoding="utf-8")
            messagebox.showinfo(self._t("匯出成功", "Exported"), p, parent=win)

        self._btn(top, self._t("查詢", "Fetch"), _fetch, primary=True, padx=12, pady=3).pack(side="left", padx=(0, 6))
        self._btn(top, self._t("下載未擁有", "Download Missing"), _dl_missing, padx=10, pady=3).pack(side="left", padx=(0, 6))
        self._btn(top, self._t("匯出 .txt", "Export .txt"), _export, padx=10, pady=3).pack(side="left")
        ent_u.bind("<Return>", lambda _e: _fetch())
        tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")

    # ---------- 官網 API 測試、鏡像檢測與帳本瘦身 ----------
    def _test_official_api(self):
        self._auto_save_config()
        self.lbl_api_status.configure(text=self._t("測試連線中...", "Testing connection..."), fg=self.MUTED)

        def _job():
            api = OsuApiClient(self.cfg)
            tok, err = api.get_oauth_token(force_refresh=True)
            if tok:
                msg = self._t("✅ 驗證成功！已可直連 osu! 官方 API v2", "✅ Connected! osu! Official API v2 is ready.")
                color = "#137333"
            else:
                msg = self._t(f"❌ 驗證失敗：{err}", f"❌ Auth failed: {err}")
                color = "#C5221F"
            self.after(0, lambda: (self.lbl_api_status.configure(text=msg, fg=color), self._refresh_header_meta(), self._log(f"[API] {msg}")))

        threading.Thread(target=_job, daemon=True).start()

    def _run_mirror_health_test(self):
        self.btn_test_mirrors.configure(state="disabled", text=self._tr("btn_testing_mirrors"))

        def _job():
            api = OsuApiClient(self.cfg)
            report = api.test_all_mirrors_and_rank()
            self.cfg["search_mirror_order"] = report["search_order"]
            self.cfg["download_mirror_order"] = report["download_order"]
            self.cfg["disabled_search_mirrors"] = report["search_dead"]
            self.cfg["disabled_download_mirrors"] = report["download_dead"]
            self.cfg["mirror_test_results"] = report
            save_config(self.cfg)
            self.after(0, self._on_mirror_test_done)

        threading.Thread(target=_job, daemon=True).start()

    def _on_mirror_test_done(self):
        self.btn_test_mirrors.configure(state="normal", text=self._tr("btn_test_mirrors"))
        self._render_mirror_status_box()
        self._refresh_header_meta()
        self._log(self._t("[鏡像檢測] 已完成實測並更新優先順位！", "[Mirrors] Health test completed & priority updated!"))

    def _reset_mirror_priority(self):
        self.cfg["search_mirror_order"] = list(DEFAULT_SEARCH_MIRRORS)
        self.cfg["download_mirror_order"] = list(DEFAULT_DOWNLOAD_MIRRORS)
        self.cfg["disabled_search_mirrors"] = []
        self.cfg["disabled_download_mirrors"] = []
        self.cfg["mirror_test_results"] = {}
        save_config(self.cfg)
        self._render_mirror_status_box()
        self._refresh_header_meta()
        self._log(self._t("[鏡像檢測] 已重設為預設鏡像順位。", "[Mirrors] Reset to default priority."))

    def _render_mirror_status_box(self):
        self.txt_mirror_status.configure(state="normal")
        self.txt_mirror_status.delete("1.0", "end")
        rep = self.cfg.get("mirror_test_results") or {}
        if not rep.get("results"):
            self.txt_mirror_status.insert(
                "end",
                self._t(
                    f"尚未檢測鏡像站。\n目前搜尋順位：{' ➔ '.join(self.cfg['search_mirror_order'])}\n目前下載順位：{' ➔ '.join(self.cfg['download_mirror_order'])}\n",
                    f"Not tested yet.\nSearch:   {' -> '.join(self.cfg['search_mirror_order'])}\nDownload: {' -> '.join(self.cfg['download_mirror_order'])}\n",
                ),
            )
        else:
            lines = [self._t(f"上次檢測：{rep.get('tested_at', '-')}", f"Last Tested: {rep.get('tested_at', '-')}")]
            lines.append(self._t("[搜尋順位]", "[Search Priority]"))
            for i, m in enumerate(self.cfg["search_mirror_order"], 1):
                info = rep["results"].get("search", {}).get(m)
                if not info:
                    lines.append(f"  #{i} {m:<18} ⚪ - ms | {self._t('尚未檢測（請重新點擊檢測）', 'Not tested yet')}")
                else:
                    mk = "✅" if info.get("ok") else "❌"
                    lines.append(f"  #{i} {m:<18} {mk} {info.get('ms', '-')} ms | {info.get('status', '')}")
            lines.append(self._t("[下載順位]", "[Download Priority]"))
            for i, m in enumerate(self.cfg["download_mirror_order"], 1):
                info = rep["results"].get("download", {}).get(m)
                if not info:
                    lines.append(f"  #{i} {m:<18} ⚪ - ms | {self._t('尚未檢測（請重新點擊檢測）', 'Not tested yet')}")
                else:
                    mk = "✅" if info.get("ok") else "❌"
                    lines.append(f"  #{i} {m:<18} {mk} {info.get('ms', '-')} ms | {info.get('status', '')}")
            self.txt_mirror_status.insert("end", "\n".join(lines))
        self.txt_mirror_status.configure(state="disabled")

    def _refresh_ledger_display(self, silent: bool = False):
        if self._ui_ready:
            self.cfg = self._collect_cfg_from_ui()
        dl_dir = Path(self.cfg["download_dir"])
        info = scan_ledger_status(self.cfg["songs_dir"], dl_dir)
        if not info["exists"]:
            txt = self._t(
                f"目前尚無 downloaded_ids.txt（本機資料夾共掃到 {info['disk_total']} 張譜面）。",
                f"No downloaded_ids.txt yet ({info['disk_total']} maps found in local folders).",
            )
        else:
            txt = self._t(
                f"帳本總行數：{info['total_lines']} 行｜不重複有效 ID：{len(info['unique_ids'])} 筆｜重複／空白：{info['duplicate_or_invalid']} 行\n"
                f"對照本機資料夾（共 {info['disk_total']} 張）：硬碟仍存在 {len(info['on_disk_ids'])} 筆 ｜ 硬碟已不存在（曾刪除）{len(info['missing_from_disk_ids'])} 筆",
                f"Ledger lines: {info['total_lines']} | Unique IDs: {len(info['unique_ids'])} | Duplicates/Blank: {info['duplicate_or_invalid']}\n"
                f"Disk folders ({info['disk_total']} maps): Present on disk {len(info['on_disk_ids'])} | Missing from disk (deleted) {len(info['missing_from_disk_ids'])}",
            )
        self.lbl_ledger_status.configure(text=txt)
        if not silent:
            self._log(self._t("[帳本掃描] ", "[Ledger Scan] ") + txt.replace("\n", " ｜ "))

    def _run_ledger_prune(self, mode: str):
        self.cfg = self._collect_cfg_from_ui()
        dl_dir = Path(self.cfg["download_dir"])
        desc_map = {
            "dedup": self._t("整理去重並排序 downloaded_ids.txt？", "Deduplicate & sort downloaded_ids.txt?"),
            "prune_missing": self._t("刪減「硬碟已不存在」的紀錄？（可補抓以前手動刪除的圖，操作前會自動備份 .bak）", "Prune IDs missing from disk so deleted maps can be re-downloaded? (.bak backup created)"),
            "prune_owned": self._t("刪減「硬碟資料夾已存在」的冗餘紀錄？（適合 osu!stable 保持帳本精簡，自動備份 .bak）", "Prune IDs already present in your Songs/Download folders? (.bak backup created)"),
        }
        if not messagebox.askyesno(self._t("確認瘦身", "Confirm Prune"), desc_map[mode]):
            return
        old_n, new_n = prune_ledger_file(mode, self.cfg["songs_dir"], dl_dir)
        self._refresh_ledger_display(silent=True)
        msg = self._t(
            f"[帳本瘦身] 完成！原本 {old_n} 行 ➔ 整理後 {new_n} 筆（已自動備份 downloaded_ids.txt.bak）。",
            f"[Ledger Prune] Done! {old_n} lines -> {new_n} entries (backed up to downloaded_ids.txt.bak).",
        )
        self._log(msg)
        messagebox.showinfo(self._t("完成", "Done"), msg)

    def _render_history_box(self):
        self.txt_history.configure(state="normal")
        self.txt_history.delete("1.0", "end")
        hist = [_format_history_entry(x) for x in (self.state_data.get("history") or [])]
        self.txt_history.insert("end", "\n".join(reversed(hist)) if hist else self._t("尚無歷史紀錄。", "No history yet."))
        self.txt_history.configure(state="disabled")

    def _clear_history_txt(self):
        if not HISTORY_FILE.exists():
            messagebox.showinfo(self._t("提示", "Notice"), self._t("目前沒有 downloaded_ids.txt。", "downloaded_ids.txt does not exist."))
            return
        if messagebox.askyesno(self._t("確認清空", "Confirm Clear"), self._t("確定要刪除 downloaded_ids.txt 嗎？（刪除前會自動備份 .bak）", "Delete downloaded_ids.txt? (.bak backup created)")):
            backup_file(HISTORY_FILE)
            safe_unlink(HISTORY_FILE)
            self._refresh_ledger_display(silent=True)
            self._log(self._t("[帳本] 已清空 downloaded_ids.txt。", "[Ledger] Cleared downloaded_ids.txt."))

    def _show_schedule_help(self):
        py_exe = sys.executable
        script_path = str(Path(__file__).resolve())
        cmd = f'"{py_exe}" "{script_path}" --auto'
        if messagebox.askyesno(
            self._t("每日自動排程說明", "Daily Auto Schedule"),
            self._t(
                f"在 Windows「工作排程器」建立每日任務，貼入以下執行指令即可在背景靜音自動抓圖：\n\n{cmd}\n\n要立即複製指令到剪貼簿嗎？",
                f"Create a daily task in Windows Task Scheduler with this command:\n\n{cmd}\n\nCopy command to clipboard?",
            ),
        ):
            self.clipboard_clear()
            self.clipboard_append(cmd)
            self.update()


def run_auto_cli() -> None:
    cfg = load_config()
    state = load_state()
    fb_writer = LiveFeedbackWriter(label="auto", enabled=bool(cfg.get("auto_save_feedback", True)))
    lines: list[str] = []

    def _log(msg: str):
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] {msg}"
        lines.append(line)
        fb_writer.write(line)
        print(line)

    _log(f"=== 譜面下載器（by Lzchi）{APP_VERSION} 背景自動模式啟動 ===")
    sleep_guard = SleepInhibitor()
    sleep_held = False
    if bool(cfg.get("prevent_sleep", True)):
        sleep_guard.acquire()
        sleep_held = True
    try:
        res = run_sync_engine(cfg, state, dry_run=False, log_fn=_log)
        if res["downloaded"]:
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            state["last_download"] = now_str
            state.setdefault("history", []).append(f"[排程下載] {now_str} 成功 {len(res['downloaded'])} 張")
            save_state(state)
    except Exception as e:
        _log(f"[排程錯誤] {e}")
    finally:
        if sleep_held:
            sleep_guard.release()

    with open(AUTO_LOG_FILE, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _report_fatal_crash(exc: BaseException) -> None:
    tb = traceback.format_exc()
    crash_file = BASE_DIR / "crash_error.txt"
    try:
        crash_file.write_text(
            f"=== {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===\nPython: {sys.version}\n\n{tb}\n",
            encoding="utf-8",
        )
    except Exception:
        pass
    print("\n[致命錯誤] 程式啟動或執行失敗，詳細錯誤已存至 crash_error.txt：\n")
    print(tb)
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"譜面下載器啟動失敗：{exc}\n\n完整錯誤紀錄已存至同資料夾的 crash_error.txt。",
                f"譜面下載器 {APP_VERSION} 錯誤",
                0x10,
            )
        except Exception:
            pass
    try:
        if sys.stdin and sys.stdin.isatty():
            input("\n按 Enter 鍵關閉視窗...")
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=f"Beatmap Downloader (by Lzchi) {APP_VERSION}")
    parser.add_argument("--auto", action="store_true", help="背景無介面自動同步模式")
    args = parser.parse_args()
    try:
        if args.auto:
            run_auto_cli()
        else:
            enable_windows_hidpi()
            app = BeatmapDownloaderApp()
            app.mainloop()
    except Exception as exc:
        _report_fatal_crash(exc)


if __name__ == "__main__":
    main()
