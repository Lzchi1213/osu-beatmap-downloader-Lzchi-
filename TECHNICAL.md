# Technical Specification — Beatmap Downloader (by Lzchi) `v3.5.1`

> **Purpose**: High-density technical reference for AI assistants and developers inspecting `osu_map_sync.py`. All file schemas, constants, endpoints, and safeguards below reflect `v3.5.1`.

---

## 1. Architecture Overview

- **Single-File Design**: `osu_map_sync.py` (Python 3.10+, zero external packages; uses stdlib `argparse`, `concurrent.futures`, `ctypes`, `datetime`, `http.client`, `json`, `os`, `re`, `shutil`, `socket`, `subprocess`, `sys`, `threading`, `time`, `traceback`, `urllib.*`, `webbrowser`, `pathlib`, and `tkinter`).
- **Runtime Modes**:
  - **GUI Mode** (`python osu_map_sync.py` or `launch_osu_sync.bat` via `pythonw`/`pyw`): Launches `BeatmapDownloaderApp(tk.Tk)` with Windows HiDPI awareness (`enable_windows_hidpi()`).
  - **Headless CLI Mode** (`python osu_map_sync.py --auto`): Executes `run_auto_cli()`, writes logs to `osu_map_sync.log` and `Logs/auto_<timestamp>.txt`, updates `osu_map_sync_state.json`.
  - **Fatal Error Handler**: `_report_fatal_crash()` writes full traceback to `crash_error.txt` and displays a Windows `MessageBoxW` alert in GUI mode.

---

## 2. Local Data Files & Schemas

All runtime files reside in `BASE_DIR` (`Path(__file__).resolve().parent`).

| File | Purpose | Backup / Write Policy |
| :--- | :--- | :--- |
| `osu_map_sync_config.json` | User preferences, UI state, OAuth keys, mirror orders, named presets | Normalized via `load_config()`; `save_config()` strips legacy keys and clamps `download_delay` |
| `osu_map_sync_state.json` | `last_open`, `prev_open`, `last_download`, `history` (capped at 80 entries) | Auto-updated on launch, download, and `--auto` |
| `subscribed_mappers.txt` | Standalone mapper list (`[x] Name # note` or `[ ] Name # note`) | Auto-backed up to `subscribed_mappers.txt.bak` before every write; case-insensitive dedup |
| `downloaded_ids.txt` | Beatmapset ID ledger (one integer ID per line) | `append_downloaded_id()` deduplicates before append; `prune_ledger_file()` creates `.bak` |
| `mapper_radar_cache.json` | Persistent Mapper Radar lookup cache keyed by `user_id` string | 7-day TTL (`MAPPER_CACHE_TTL_DAYS = 7`); atomic `.json.tmp` replace every 10 queries & on exit |
| `Logs/` | `latest_feedback.txt` + timestamped `<label>_YYYY-MM-DD_HHMMSS.txt` | Written live by `LiveFeedbackWriter` |
| `osu_map_sync.log` | Appended summary log for `--auto` scheduled runs | Appended per `--auto` run |
| `crash_error.txt` | Unhandled exception traceback | Written by `_report_fatal_crash()` |

### `osu_map_sync_config.json` Key Groups
- **Filter Fields (`PRESET_FIELDS`, 26 keys)**: `modes`, `mania_keys`, `statuses`, `include_wip_pending`, `min_stars`, `max_stars`, `min_length`, `max_length`, `min_bpm`, `max_bpm`, `min_cs`, `max_cs`, `min_ar`, `max_ar`, `min_od`, `max_od`, `min_hp`, `max_hp`, `min_ln_ratio`, `max_ln_ratio`, `keyword`, `time_range`, `since_date`, `sort_by`, `max_downloads`, `max_pages`.
- **Preset Storage**: `named_presets` (`dict[str, dict]` sanitized via `_sanitize_preset_dict()`), `active_preset` (`builtin_daily`, `builtin_30d`, `builtin_full`, or `custom:<name>`). Presets intentionally exclude mappers, OAuth keys, paths, and download preferences.
- **Environment & Credentials**: `lang` (`"zh"` / `"en"`), `download_delay` (clamped `>= 1.5`), `no_video`, `skip_owned`, `ignore_history_txt`, `auto_retry_failed`, `auto_save_feedback`, `prevent_sleep`, `songs_dir`, `download_dir`, `oauth_client_id`, `oauth_client_secret`.
- **Mirror State**: `use_tested_mirror_priority`, `search_mirror_order`, `download_mirror_order`, `disabled_search_mirrors`, `disabled_download_mirrors`, `mirror_test_results`.

### `mapper_radar_cache.json` Entry Schema
```json
{
  "<user_id>": {
    "id": 123456,
    "username": "MapperName",
    "mapping_follower_count": 150,
    "is_bot": false,
    "is_deleted": false,
    "updated_at": 1765500000.0
  }
}
```

---

## 3. Filtering & Evaluation Engine

- **Server-Side Query (`build_official_search_query`)**: Builds query tokens `creator="..."`, `stars>=`, `stars<=`, `bpm>=`, `bpm<=`, `length>=`, `length<=`, `od>=`, `od<=`, `hp>=`, `hp<=`, `cs>=`, `cs<=`, `ar>=`, `ar<=`, and `keys=<N>` (for Mania when a single key count is selected).
- **Client-Side Verification (`evaluate_beatmapset` / `match_beatmap_difficulty`)**:
  - Checks `mode_int` (`0`=STD, `1`=Taiko, `2`=Catch, `3`=Mania), star rating, length (`total_length` / `hit_length`), BPM (falls back to parent beatmapset `bpm`), CS/Keys, AR (STD & Catch only), OD (`accuracy` / `od`), HP (`drain` / `hp`), and Mania LN ratio (`count_sliders / (count_circles + count_sliders) * 100`).
  - `keyword` matches space-separated tokens against `artist`, `artist_unicode`, `title`, `title_unicode`, `creator`, `tags`, `source`.
  - Date cutoff (`parse_beatmapset_date`) checks `ranked_date`, `approved_date`, `last_updated`, `submitted_date`. Early-stops pagination when `sort_by == "ranked_desc"` and `oldest_dt < cutoff_dt`.
- **Remaining Analysis (`compute_remaining_analysis`)**: Uses Official API `total` minus scanned/owned counts to estimate remaining matching unowned beatmapsets.

---

## 4. Network Core (`OsuApiClient`)

### Official API v2
- **Auth (`get_oauth_token`)**: `POST https://osu.ppy.sh/oauth/token` using `client_credentials` (`scope: "public"`), cached until `expires_in - 60s`. Sends `x-api-version: 20220705` and `User-Agent: BeatmapDownloaderLzchi/v3.5.1 (Python)`.
- **Search (`search_official_page`)**: `GET https://osu.ppy.sh/api/v2/beatmapsets/search` with `m`, `s`, `sort`, `q`, `cursor_string`.
- **User Detail (`fetch_user_detail`)**: `GET https://osu.ppy.sh/api/v2/users/{user_id}?key=id` (`timeout=25s`). Used by Mapper Radar because the batch `GET /api/v2/users?ids[]=...` endpoint returns `UserCompact` without `mapping_follower_count`.
- **Top Plays (`fetch_player_best`)**: `GET /api/v2/users/{user}/{mode}` + `GET /api/v2/users/{uid}/scores/best`.
- **Retry & Fallback (`_request_official_json`)**:
  - Cloudflare 403/503 HTML detection (`_is_cloudflare_html`) automatically switches to system `curl.exe -sSL` (HTTP/2) and remembers `_use_curl_official = True` for the session.
  - HTTP `429` triggers cooldown retries (`5s`, `10s`, `15s`).
  - Transient network errors (`TimeoutError`, `socket.timeout`, `URLError`, `http.client.HTTPException`, `ConnectionError`, `OSError`, `subprocess.TimeoutExpired`, HTTP `502/503/504`) auto-retry up to 3 times (`2s`, `3s`, `4s`) using `_interruptible_sleep(wait_sec, stop_event)`.

### Community Mirrors
- **Search Mirrors (`DEFAULT_SEARCH_MIRRORS`)**:
  - `osu.direct`: `https://osu.direct/api/v2/search?amount=100&offset=...&status=...&mode=...`
  - `catboy.best`: `https://catboy.best/api/v2/search?limit=100&offset=...&status=...&mode=...&sort=...`
- **Download Mirrors (`DEFAULT_DOWNLOAD_MIRRORS`)**:
  - `osu.direct`: `https://osu.direct/api/d/{id}n` (or `{id}`)
  - `mirror.nekoha.moe`: `https://mirror.nekoha.moe/d/{id}n` (or `{id}`)
  - `osudl.org`: `https://osudl.org/s/{id}`
  - `SayoBot`: `https://dl.sayobot.cn/beatmaps/download/novideo/{id}` (or `full/{id}`)
  - `beatconnect.io`: `https://beatconnect.io/b/{id}/`
- **Stall & Cloudflare Protection**:
  - `DOWNLOAD_CHUNK_TIMEOUT = 12.0s`, `DOWNLOAD_TOTAL_TIMEOUT = 45.0s`.
  - Validates first 4 bytes == `b"PK\x03\x04"` (ZIP header) and final size `> 4096` bytes before replacing `.osz.tmp` -> `.osz`.
  - On HTTP 403/503 (or Cloudflare HTML), falls back to `_download_osz_via_curl()` (`curl.exe -sSL -D - --connect-timeout 12 --speed-time 12 --speed-limit 1024 --max-time 45` with `CREATE_NO_WINDOW`).
  - `abort_active_transfer()` closes active `urllib` socket/response and terminates/kills `_active_proc` (`curl.exe`) before `.osz.tmp` cleanup.
- **Health Benchmarking (`test_single_mirror` / `test_all_mirrors_and_rank`)**:
  - Runs 8-worker `ThreadPoolExecutor` (`MIRROR_TEST_TIMEOUT = 15s`).
  - Uses `MIRROR_TEST_SET_ID = 320118` without `Range` header; streams first 64 bytes to verify `PK\x03\x04`, falling back to `_curl_probe_download()` on HTTP 403/503.

---

## 5. Popular / Newcomer Mapper Radar (`discover_popular_mappers`)

1. **Phase 1 (0%–35% progress)**: Scans `tasks = [(status, actual_sort)]` across `Ranked/Loved/Qualified` and/or `Graveyard`. Maps `"newest"` sort to `"ranked_desc"` (RLQ) or `"updated_desc"` (Graveyard). Filters beatmapsets by `mode_int`, optional `min_stars`, and `mania_keys`; skips `user_id == 3` (BanchoBot) and optionally skips creators already in `subscribed_mappers.txt`. Sorts candidate `user_id`s by `(hits, max_fav)` descending.
2. **Phase 2 (35%–100% progress)**: Queries `fetch_user_detail(uid)` with `MAPPER_RADAR_USER_DELAY = 0.7s` (`_interruptible_sleep`). Uses `mapper_radar_cache.json` if `is_mapper_cache_fresh()` (< 7 days). Per-mapper exceptions are caught and counted in `skipped_errors` without aborting the scan. Filters by `min_followers <= mfc <= max_followers` (if `max_followers` set), excluding bots and deleted accounts.
3. **Interactive Stop & Partial Recovery**: Pressing `Stop & View (N)` sets `stop_event`, aborts active transfers, flushes dirty cache entries, and opens `_open_mapper_radar_results()` with all qualifying mappers found so far.

---

## 6. System Safeguards

- **Minimum Download Delay (`clamp_download_delay`)**: Enforces `[MIN_DOWNLOAD_DELAY (1.5), MAX_DOWNLOAD_DELAY (60.0)]` in `load_config()`, `save_config()`, UI focus/save (`_enforce_delay_entry`, `_collect_cfg_from_ui`), and `run_sync_engine()`.
- **Windows Anti-Sleep (`SleepInhibitor`)**: Thread-safe reference-counted wrapper around `ctypes.windll.kernel32.SetThreadExecutionState`. Acquires `ES_CONTINUOUS | ES_SYSTEM_REQUIRED` (`0x80000001`) during sync, preview, radar scan, and `--auto`; releases back to `ES_CONTINUOUS` (`0x80000000`) on completion, stop, or `_on_close()` (`reset_all()`). No-op on non-Windows platforms.
- **UI Components**: `BeatmapDownloaderApp` (2 tabs `sync` / `settings` + `Tools ▾`), `MinimalToggle`, `HelpBadge`, `HoverTooltip`. Full `I18N` and `TOOLTIPS` dictionaries for live `zh` / `en` switching.
