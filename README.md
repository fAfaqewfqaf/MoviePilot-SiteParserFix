# MoviePilot SiteParserFix

MoviePilot v3 plugin (**PT站点统计修复 (TL/IPT)**) that repairs `siteuserdata` statistics and seeding distribution (`做種分佈`) for **TorrentLeech** and **IPTorrents** in memory—without modifying core MoviePilot container files.

## What It Fixes

- **IPT Schema Routing (`Ipt` -> `IPTorrents`)**: Maps `schema="Ipt"` cleanly to `IptSiteUserInfo` so IPT statistics save to `siteuserdata`.
- **TorrentLeech Duplicate `PHPSESSID` Session Conflict**: Clears `requests.Session` cookies between homepage, profile detail, and seeding requests so `/profile/{userid}/view` and `/profile/{userid}/seeding` do not bounce to Login.
- **IPTorrents Redesigned Profile & Peers Table**:
  - Parses `user_level` (`span.upf-class`) and `join_at` (`//span[contains(., "Joined")]//time/@datetime`) with legacy fallback.
  - Parses paginated `/peers?u={userid}&p=N` seeding rows (`Seeding` count, `seeding_size`, and `[0, size_bytes]` entries for `做種分佈`).
  - Disables legacy `index.php` and `messages.php` fetches that triggered `HTTP 404` warnings.

## Install in MoviePilot v3

Add this repository URL to MoviePilot `PLUGIN_MARKET`:
```text
https://github.com/fAfaqewfqaf/MoviePilot-SiteParserFix/
```
Then open **插件 → 插件市場**, install **`SiteParserFix`**, and enable it.
