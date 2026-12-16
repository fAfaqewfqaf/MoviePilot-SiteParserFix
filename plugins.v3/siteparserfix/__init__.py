from datetime import datetime
from functools import wraps
import threading
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree
import pytz

from app.foundation import size as size_tools
from app.foundation import temporal as time_tools
from app.foundation.dom import DomUtils
from app.modules.indexer import IndexerModule
from app.modules.indexer.parser import SitePage
from app.modules.indexer.parser.ipt import IptSiteUserInfo
from app.modules.indexer.parser.torrent_leech import TorrentLeechSiteUserInfo
from app.plugins import _PluginBase
from app.schemas.types import NotificationType
from app.sdk.config import settings
from app.sdk.logging import logger

# Store original unbound methods once across plugin reloads so disable/uninstall restores stock behavior cleanly.
_ORIG: Dict[str, Any] = {}
_FAILSAFE_LOCK = threading.Lock()
_STRUCTURAL_ERRORS = (AttributeError, TypeError, KeyError, NameError, ImportError)


def _unwrap_orig(fn: Any) -> Any:
    while getattr(fn, "_siteparserfix_wrapped", False):
        nxt = getattr(fn, "__wrapped__", None)
        if nxt is None or nxt is fn:
            break
        fn = nxt
    return fn


def _capture_originals() -> None:
    if "indexer_refresh" not in _ORIG:
        _ORIG["indexer_refresh"] = _unwrap_orig(IndexerModule.refresh_userdata)
    if "tl_site_page" not in _ORIG:
        _ORIG["tl_site_page"] = _unwrap_orig(TorrentLeechSiteUserInfo._parse_site_page)
    if "tl_detail" not in _ORIG:
        _ORIG["tl_detail"] = _unwrap_orig(TorrentLeechSiteUserInfo._parse_user_detail_info)
    if "ipt_site_page" not in _ORIG:
        _ORIG["ipt_site_page"] = _unwrap_orig(IptSiteUserInfo._parse_site_page)
    if "ipt_detail" not in _ORIG:
        _ORIG["ipt_detail"] = _unwrap_orig(IptSiteUserInfo._parse_user_detail_info)
    if "ipt_seeding" not in _ORIG:
        _ORIG["ipt_seeding"] = _unwrap_orig(IptSiteUserInfo._parse_user_torrent_seeding_info)


class SiteParserFix(_PluginBase):
    # 插件名稱
    plugin_name = "PT 站點統計修復 (TL/IPT)"
    # 插件描述
    plugin_desc = "執行階段修復 TorrentLeech 工作階段 Cookie 衝突，以及 IPTorrents schema、新版資料頁與做種分佈解析。"
    # 插件圖標
    plugin_icon = "https://raw.githubusercontent.com/fAfaqewfqaf/MoviePilot-SiteParserFix/main/icons/siteparserfix.png"
    # 插件版本
    plugin_version = "1.0.5"
    # 插件作者
    plugin_author = "fAfaqewfqaf"
    # 作者主頁
    author_url = "https://github.com/fAfaqewfqaf/MoviePilot-SiteParserFix"
    # 插件配置項 ID 前綴
    plugin_config_prefix = "siteparserfix_"
    # 加載順序
    plugin_order = 1
    # 可使用的用戶級別
    auth_level = 1

    _enabled: bool = False
    _fix_ipt_schema: bool = True
    _fix_tl_session: bool = True
    _fix_ipt_parser: bool = True
    _active_patches: List[str] = []
    _failsafe_tripped: bool = False

    def _current_config(self) -> Dict[str, Any]:
        return {
            "enabled": self._enabled,
            "fix_ipt_schema": self._fix_ipt_schema,
            "fix_tl_session": self._fix_tl_session,
            "fix_ipt_parser": self._fix_ipt_parser,
        }

    def _restore_all_patches(self) -> None:
        if "indexer_refresh" in _ORIG:
            IndexerModule.refresh_userdata = _ORIG["indexer_refresh"]  # type: ignore[method-assign]
        if "tl_site_page" in _ORIG:
            TorrentLeechSiteUserInfo._parse_site_page = _ORIG["tl_site_page"]  # type: ignore[method-assign]
        if "tl_detail" in _ORIG:
            TorrentLeechSiteUserInfo._parse_user_detail_info = _ORIG["tl_detail"]  # type: ignore[method-assign]
        if "ipt_site_page" in _ORIG:
            IptSiteUserInfo._parse_site_page = _ORIG["ipt_site_page"]  # type: ignore[method-assign]
        if "ipt_detail" in _ORIG:
            IptSiteUserInfo._parse_user_detail_info = _ORIG["ipt_detail"]  # type: ignore[method-assign]
        if "ipt_seeding" in _ORIG:
            IptSiteUserInfo._parse_user_torrent_seeding_info = _ORIG["ipt_seeding"]  # type: ignore[method-assign]
        self._active_patches = []

    def _trigger_failsafe(self, reason: str) -> None:
        with _FAILSAFE_LOCK:
            if self._failsafe_tripped:
                return
            self._failsafe_tripped = True

        logger.error(f"[PT 站點統計修復] {reason}，啟動 Fail-Safe 自動還原並關閉插件。")
        try:
            self._restore_all_patches()
        except Exception as err:
            logger.error(f"[PT 站點統計修復] Fail-Safe 還原原始解析器失敗：{err}")

        self._enabled = False
        try:
            self.update_config(self._current_config())
        except Exception as err:
            logger.error(f"[PT 站點統計修復] Fail-Safe 持久化開關狀態失敗：{err}")

        now_str = datetime.now(tz=pytz.timezone(settings.TZ)).strftime("%Y-%m-%d %H:%M:%S")
        self.save_data("last_error", f"{now_str}｜{reason}")
        try:
            self.post_message(
                mtype=NotificationType.Plugin,
                title=f"⚠️ {self.plugin_name} 已觸發 Fail-Safe 自動停用",
                text=(
                    f"原因：{reason}\n時間：{now_str}\n\n"
                    "已自動還原受影響的修改並關閉插件，以保護 MoviePilot 本體正常運作。"
                    "請檢查版本相容性後再手動重新啟用。"
                ),
            )
        except Exception as err:
            logger.warning(f"[PT 站點統計修復] Fail-Safe 通知推播失敗：{err}")

    def init_plugin(self, config: Optional[dict] = None) -> None:
        try:
            self._restore_all_patches()
        except Exception:
            self._active_patches = []

        if config is not None:
            self._enabled = bool(config.get("enabled", False))
            self._fix_ipt_schema = bool(config.get("fix_ipt_schema", True))
            self._fix_tl_session = bool(config.get("fix_tl_session", True))
            self._fix_ipt_parser = bool(config.get("fix_ipt_parser", True))

        if not self._enabled:
            try:
                _capture_originals()
            except Exception:
                pass
            self._active_patches = []
            return

        self._failsafe_tripped = False
        try:
            _capture_originals()
            for key in ("indexer_refresh", "tl_site_page", "tl_detail", "ipt_site_page", "ipt_detail", "ipt_seeding"):
                if not callable(_ORIG.get(key)):
                    raise AttributeError(f"目標解析方法 {key} 不可用或非可呼叫物件")

            applied: List[str] = []
            if self._fix_ipt_schema:
                self._apply_ipt_schema_fix()
                applied.append("IPT Schema (Ipt -> IPTorrents)")
            if self._fix_tl_session:
                self._apply_tl_session_fix()
                applied.append("TorrentLeech 工作階段 Cookie")
            if self._fix_ipt_parser:
                self._apply_ipt_parser_fix()
                applied.append("IPT 個人資料頁／做種分佈／免 404")

            self._active_patches = applied
            self.save_data("last_error", "")
            logger.info(f"[PT 站點統計修復] 已啟用記憶體補丁：{', '.join(applied) if applied else '無'}")
        except Exception as err:
            self._trigger_failsafe(f"啟動套用補丁失敗（可能與目前 MoviePilot 版本不相容）：{err}")

    def _apply_ipt_schema_fix(self) -> None:
        orig_refresh = _ORIG["indexer_refresh"]
        plugin_ref = self

        @wraps(orig_refresh)
        def wrapped_refresh(mod_self: Any, site: dict[str, Any]) -> Any:
            try:
                if isinstance(site, dict) and site.get("schema") == "Ipt":
                    has_exact = any(
                        getattr(sc, "schema", None) and sc.schema.value == "Ipt"
                        for sc in getattr(mod_self, "_site_schemas", [])
                    )
                    if not has_exact:
                        site = {**site, "schema": "IPTorrents"}
            except _STRUCTURAL_ERRORS as err:
                plugin_ref._trigger_failsafe(f"IPT Schema 補丁執行階段結構異常：{err}")
            return orig_refresh(mod_self, site)

        wrapped_refresh._siteparserfix_wrapped = True  # type: ignore[attr-defined]
        IndexerModule.refresh_userdata = wrapped_refresh  # type: ignore[method-assign]

    def _apply_tl_session_fix(self) -> None:
        orig_site_page = _ORIG["tl_site_page"]
        orig_detail = _ORIG["tl_detail"]
        plugin_ref = self

        def _clear_session_cookies(parser_self: Any) -> None:
            ru = getattr(parser_self, "_request_utils", None)
            sess = getattr(ru, "_session", None) if ru else None
            if sess is not None:
                sess.cookies.clear()

        @wraps(orig_site_page)
        def wrapped_site_page(parser_self: Any, html_text: SitePage) -> None:
            orig_site_page(parser_self, html_text)
            try:
                _clear_session_cookies(parser_self)
            except _STRUCTURAL_ERRORS as err:
                plugin_ref._trigger_failsafe(f"TorrentLeech 站點頁 Cookie 清理結構異常：{err}")

        @wraps(orig_detail)
        def wrapped_detail(parser_self: Any, html_text: str) -> None:
            try:
                _clear_session_cookies(parser_self)
            except _STRUCTURAL_ERRORS as err:
                plugin_ref._trigger_failsafe(f"TorrentLeech 資料頁 Cookie 清理結構異常：{err}")
            orig_detail(parser_self, html_text)

        wrapped_site_page._siteparserfix_wrapped = True  # type: ignore[attr-defined]
        wrapped_detail._siteparserfix_wrapped = True  # type: ignore[attr-defined]
        TorrentLeechSiteUserInfo._parse_site_page = wrapped_site_page  # type: ignore[method-assign]
        TorrentLeechSiteUserInfo._parse_user_detail_info = wrapped_detail  # type: ignore[method-assign]

    def _apply_ipt_parser_fix(self) -> None:
        orig_site_page = _ORIG["ipt_site_page"]
        orig_detail = _ORIG["ipt_detail"]
        orig_seeding = _ORIG["ipt_seeding"]
        plugin_ref = self

        @wraps(orig_site_page)
        def wrapped_site_page(parser_self: Any, html_text: SitePage) -> None:
            orig_site_page(parser_self, html_text)
            try:
                parser_self._user_traffic_page = None
                parser_self._user_mail_unread_page = None
                parser_self._sys_mail_unread_page = None
            except _STRUCTURAL_ERRORS as err:
                plugin_ref._trigger_failsafe(f"IPT 站點頁欄位清除結構異常：{err}")

        @wraps(orig_detail)
        def wrapped_detail(parser_self: Any, html_text: str) -> None:
            html = None
            matched_any = False
            try:
                html = etree.HTML(html_text)
                if DomUtils.has_child_elements(html):
                    upf_class = html.xpath('string(//span[contains(@class, "upf-class")])').strip()
                    if upf_class:
                        parser_self.user_level = upf_class
                        matched_any = True
                    joined_dt = html.xpath('//span[contains(., "Joined")]//time/@datetime')
                    if joined_dt:
                        parser_self.join_at = time_tools.normalize_datetime(joined_dt[0].split("T")[0])
                        matched_any = True
            except _STRUCTURAL_ERRORS as err:
                matched_any = False
                plugin_ref._trigger_failsafe(f"IPT 資料頁解析補丁結構異常：{err}")
            finally:
                if html is not None:
                    del html
            if not matched_any:
                orig_detail(parser_self, html_text)

        @wraps(orig_seeding)
        def wrapped_seeding(parser_self: Any, html_text: str, multi_page: bool = False) -> Optional[str]:
            html = None
            try:
                html = etree.HTML(html_text)
                if not DomUtils.has_child_elements(html):
                    return None
                if not multi_page:
                    parser_self._ipt_seeding_pages = 1
                else:
                    parser_self._ipt_seeding_pages = getattr(parser_self, "_ipt_seeding_pages", 1) + 1

                rows = html.xpath('//table[.//th[contains(@class, "pr-c-torrent")]]//tbody/tr')
                if rows:
                    page_seeding = 0
                    page_seeding_size = 0
                    page_seeding_info: list[list[int]] = []
                    for tr in rows:
                        status = " ".join(tr.xpath('./td[@data-label="Status"]//text()')).strip().lower()
                        if status != "seeding":
                            continue
                        page_seeding += 1
                        size_txt = " ".join(
                            tr.xpath('./td[@data-label="Torrent"]//span[contains(@class, "pr-sub")]/text()')
                        ).strip()
                        size = size_tools.parse_size(size_txt) if size_txt else 0
                        page_seeding_size += size
                        page_seeding_info.append([0, size])

                    if not multi_page:
                        parser_self.seeding = page_seeding
                        parser_self.seeding_size = page_seeding_size
                        parser_self.seeding_info = page_seeding_info
                    else:
                        parser_self.seeding = (parser_self.seeding or 0) + page_seeding
                        parser_self.seeding_size = (parser_self.seeding_size or 0) + page_seeding_size
                        existing_info = getattr(parser_self, "seeding_info", None)
                        if isinstance(existing_info, list):
                            existing_info.extend(page_seeding_info)
                        else:
                            parser_self.seeding_info = page_seeding_info

                    if parser_self._ipt_seeding_pages < 20:
                        next_links = html.xpath('//a[normalize-space()="Next"]/@href')
                        if next_links:
                            href = next_links[0].strip()
                            if href.startswith("?"):
                                qs = href[1:]
                                uid = getattr(parser_self, "userid", None)
                                return f"peers?{qs}" if ("u=" in qs or not uid) else f"peers?u={uid}&{qs}"
                            return href
                    return None
            except _STRUCTURAL_ERRORS as err:
                plugin_ref._trigger_failsafe(f"IPT 做種分佈補丁結構異常：{err}")
            finally:
                if html is not None:
                    del html
            return orig_seeding(parser_self, html_text, multi_page=multi_page)

        wrapped_site_page._siteparserfix_wrapped = True  # type: ignore[attr-defined]
        wrapped_detail._siteparserfix_wrapped = True  # type: ignore[attr-defined]
        wrapped_seeding._siteparserfix_wrapped = True  # type: ignore[attr-defined]
        IptSiteUserInfo._parse_site_page = wrapped_site_page  # type: ignore[method-assign]
        IptSiteUserInfo._parse_user_detail_info = wrapped_detail  # type: ignore[method-assign]
        IptSiteUserInfo._parse_user_torrent_seeding_info = wrapped_seeding  # type: ignore[method-assign]

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        return []

    def get_service(self) -> List[Dict[str, Any]]:
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {"model": "enabled", "label": "啟用插件"},
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {"model": "fix_ipt_schema", "label": "修復 IPT Schema"},
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {"model": "fix_tl_session", "label": "修復 TL 工作階段 Cookie"},
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {"model": "fix_ipt_parser", "label": "修復 IPT 詳情與做種分佈"},
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12},
                                "content": [
                                    {
                                        "component": "VAlert",
                                        "props": {
                                            "type": "info",
                                            "variant": "tonal",
                                            "text": "透過記憶體熱補丁修復 TorrentLeech 與 IPTorrents 的站點統計與做種分佈解析，無需修改核心映像檔。",
                                        },
                                    }
                                ],
                            }
                        ],
                    },
                ],
            }
        ], {
            "enabled": False,
            "fix_ipt_schema": True,
            "fix_tl_session": True,
            "fix_ipt_parser": True,
        }

    def get_page(self) -> List[dict]:
        last_error = str(self.get_data("last_error") or "")
        if not self._enabled:
            msg = "插件目前未啟用，使用 MoviePilot 原生解析器。"
            alert_type = "warning"
        elif self._active_patches:
            msg = f"已啟用修復模組：{', '.join(self._active_patches)}"
            alert_type = "success"
        else:
            msg = "插件已啟用，但尚未勾選任何修復項目。"
            alert_type = "info"
        content: List[dict] = []
        if last_error:
            content.append(
                {
                    "component": "VAlert",
                    "props": {
                        "type": "error",
                        "variant": "tonal",
                        "class": "mb-2",
                        "text": f"Fail-Safe 已觸發並自動關閉插件：{last_error}",
                    },
                }
            )
        content.append(
            {
                "component": "VAlert",
                "props": {
                    "type": alert_type,
                    "variant": "tonal",
                    "text": msg,
                },
            }
        )
        return content

    def stop_service(self) -> None:
        self._restore_all_patches()
