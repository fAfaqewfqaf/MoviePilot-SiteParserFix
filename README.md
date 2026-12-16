# MoviePilot PT 站點統計修復 (`SiteParserFix`)

MoviePilot v3 插件，於執行階段透過記憶體熱補丁修復 **TorrentLeech** 與 **IPTorrents** 的站點統計與做種分佈解析，無需修改核心容器檔案。

## 修復內容

- **IPT Schema 對應（`Ipt` → `IPTorrents`）**：修正 `schema="Ipt"` 無法對應解析器導致未寫入 `siteuserdata` 的問題。
- **TorrentLeech 重複 `PHPSESSID` 工作階段衝突**：於首頁、資料頁與做種頁請求之間清除 `requests.Session` Cookie，避免被導向登入頁而出現 `0.00 B`。
- **IPTorrents 新版資料頁與做種分佈解析**：
  - 支援新版 `user_level`（`span.upf-class`）與 `join_at`（`Joined //time/@datetime`），保留舊版回退邏輯。
  - 解析 `/peers?u={userid}&p=N` 分頁做種列表，正確統計 `seeding` 數量、`seeding_size` 與 `做種分佈`（`seeding_info`）。
  - 停用會觸發 `HTTP 404` 警告的舊版 `index.php` 與 `messages.php` 請求。

停用或移除插件後即恢復 MoviePilot 原生解析器行為。

## 安裝方式

於 MoviePilot **設定 → 系統 → 進階設定 → 插件市場倉庫 (`PLUGIN_MARKET`)** 加入：

```text
https://github.com/fAfaqewfqaf/MoviePilot-SiteParserFix/
```

接著前往 **插件 → 插件市場** 搜尋 **「PT 站點統計修復」** 並安裝啟用即可。
