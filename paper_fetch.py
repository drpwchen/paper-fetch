#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""統一論文 PDF 抓取 dispatcher — 依 DOI 前綴選全文繞道路線。

用法:
    python paper_fetch.py <DOI> <out.pdf>
    python paper_fetch.py <DOI>            # 不給輸出檔 → 只試抓並回報狀態，不存檔
    python paper_fetch.py --json <DOI> [out.pdf]   # agent 模式：stdout 只出一行 JSON envelope
                                                   # （診斷全走 stderr），typed exit codes
    python paper_fetch.py --title "<文章標題>" <DOI> <out.pdf>
                                                   # ==批次取件請一律加 --title==：驗證抓到的
                                                   # 是不是「那一篇」，整本增刊會自動切出該篇

Exit codes（與 library_session.py 同一張表）: 0=拿到有效 PDF · 1=用法錯誤 · 2=自動路線全敗
    · 7=被牆擋（沒拿到 PDF，而且該有 PDF 的候選全是 bot 牆——含 PMC／Europe PMC 的 JS
      challenge；envelope `blocked: true`）。7 對論文零資訊：換真瀏覽器，不是「無全文」。
JSON envelope: {schema, doi, ok, route, tried[], bytes, sha256, path, resolver_url?,
                partial_path?, reject_reason?, oa_claimed?, free_at_publisher?, blocked_by?[],
                verify?, verify_detail?, volume_path?, extracted_pages?,
                rejected_path?, rejected_route?, reddit_draft?, version?, version_basis?,
                source_url?, vor_url?, vor_blocked?[], zotero_attachment_title?, elapsed_s}
`version`（只在成功時，1.9.0）：published／accepted（作者接受稿）／preprint／null（不知道）。
==preprint 與 accepted 仍是 exit 0==，但檔案存成 `<stem>.preprint.pdf`／`<stem>.accepted.pdf`
（不在要求的檔名下；`path` 是實際位置）、envelope 附 `vor_url`、`vor_blocked`（擋住正式版的
bot 牆網址，用自己的瀏覽器開）與 `zotero_attachment_title`。判斷順序見 classify_version。
`reddit_draft`（只在失敗時）：r/Scholar 求文草稿（reddit_request.py），==只是草稿、本程式不會發==；
草稿的 `auto_post`＝使用者是否授權「替他找文章的 agent」自己代發（config `reddit.auto_post`，預設 false）；
OA／bot 牆／PubMed free 的文章給 {"refused": …}——那些該走 layer 2 的瀏覽器，不是去跟人要。
`blocked_by` 列出被 bot 牆（js_challenge / recaptcha / cf_*）擋掉的候選 URL——有它就代表
全文在牆後面，下一步是 layer 2 的真瀏覽器，不是「無全文」。`free_at_publisher` 是 PubMed
的 free full text 旗標（Unpaywall 對「出版社自己免費開放」的文章常記 closed）；它和
`blocked_by` 任一成立，library_session 就走 direct 路線（真瀏覽器直連出版社，不經 proxy）。
「有效 PDF」＝ magic bytes ＋內容驗證（頁數/抽出字量；擋 in-press 的 1 頁 pre-proof 封面）；
Elsevier TDM 另看 `X-ELS-Status` 回應 header——未授權的 DOI 會回 HTTP 200 ＋只有第一頁的 PDF。
未過驗證的回應存 <out>.partial、reject_reason 進 envelope，階梯繼續往下走。

==給了 --title 才有第二層（內容層）驗證==：位元組層分不出「這篇文章」與「這篇文章所在的
那一本」。會議摘要常掛增刊的 DOI，於是 Unpaywall／TDM／機構 proxy 三條路都會誠實地回整本
——一個 563 頁的會議摘要集完全合乎 `%PDF-` ＋大小檢查（2026-08，一批 49 篇裡 20% 中招）。
也分不出「這篇」與「聚合站掛錯在這個 DOI 下的別篇」：驗證 `title_absent` 的檔案自 1.5.6 起
不留在要求的檔名下（改存 `<stem>.rejected.pdf`、envelope `rejected_path`），階梯繼續走，
全敗仍 exit 2（issue #6）。細節與判準見 `pdf_verify.py`。

路線（依 DOI 前綴自動選，失敗逐階 fallback，最後印機構 SFX 連結）:
    10.1016            → Elsevier TDM Article Retrieval API   (key: ELSEVIER_TDM_KEY)
    10.1002 / 10.1111  → Wiley TDM API                        (key: WILEY_TDM_TOKEN)
    10.1007 / 10.1186  → Springer/BMC OpenAccess（直連 content/pdf；API key 選用）
                         ⚠ 2026-09 起 link.springer.com 對所有腳本請求回 JS「Client Challenge」
                         （HTTP 200、3 KB HTML）；此路線只負責把它認出來，OA 全文改靠 PMC
    10.3390            → MDPI：mdpi-res.com CDN 直連（www.mdpi.com 本站是 Cloudflare 403）
    其他前綴           → 先解一次 doi.org：落地 host 是 Elsevier／Wiley／Springer 就走該家 TDM
                         （例：Ann Rheum Dis 10.1136/annrheumdis-* → linkinghub PII → Elsevier TDM）
    其他 / 上述失敗    → Unpaywall 直連 OA PDF
    仍失敗             → PubMed free full text 旗標 → 出版社落地頁（沒 bot 牆的出版社這裡就拿到）
    全部失敗           → 印機構 SFX 連結，機構登入手動下載

KEY 安全：所有 token 從本機 secret store 讀（library_session 的 dpapi／keychain／env；
舊部署的 ~/.secrets/secret.ps1 作 fallback），只放記憶體、塞 header，全程不列印、不寫檔。
缺 token → 印一行 `python library_session.py secret set <NAME>` 指令，不洩漏既有值。
機構端點與個人 email 從 config.yaml 讀（見 config.example.yaml），不寫死在原始碼。

PDF 一旦存到磁碟，把它拖進對應的 Zotero item；ZotMoov 會自動搬到你的 linked-files 資料夾並轉 linked file。
"""
import contextlib
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import pathlib
import time

import requests

from paper_config import CFG, require

SECRET_PS1 = pathlib.Path.home() / ".secrets" / "secret.ps1"
UNPAYWALL_EMAIL = CFG["unpaywall_email"] or None
SFX_BASE = CFG["institution"]["sfx_base"]
_CONTACT = CFG["rate"]["contact"]
# contact-identifying UA on direct API/OA routes so publishers can tell "individual
# research use" from "systematic download". (Does NOT apply to the browser/proxy path.)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) paper_fetch/1.0" + (
    f" (mailto:{_CONTACT})" if _CONTACT else "")
# 抓 OA 全文用 browser-like UA：PMC/repository/publisher 靜態 PDF 常擋非瀏覽器 UA
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
# paper-radar 本地 db（選用）：Unpaywall 沒給 PDF 時，用它記錄的 oa_pdf_url 兜底
PAPER_RADAR_DB = pathlib.Path(CFG["paper_radar_db"]) if CFG["paper_radar_db"] else None


def get_secret(name):
    """取一個 secret；失敗回 None。值只回傳給呼叫端，不印、不寫檔。

    先走 library_session 的 secret store（README 教使用者存的地方，跨平台）；沒有才退回
    舊部署的 secret.ps1（公開 repo 不附這支，2026-11-03 前 Windows 使用者因此讀不到 TDM key）。
    """
    try:
        import library_session
        v = library_session.secret_get_opt(name)
        if v:
            return v
    except Exception:
        pass
    if not SECRET_PS1.exists():
        return None
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-File", str(SECRET_PS1), "get", name],
            capture_output=True, text=True, timeout=20)
    except Exception:
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    return r.stdout.strip()


def is_pdf(content: bytes) -> bool:
    return len(content) > 1000 and content[:4] == b"%PDF"


# Content-level gate (issue #2): for in-press DOIs the Elsevier TDM API answers with a
# 1-page "Journal Pre-proof" cover sheet — a valid, sometimes large %PDF (876 KB observed,
# bigger than plenty of genuine papers) that has no article body. File size cannot
# discriminate; only page count + extracted-text volume can. Page count is checked first
# so scanned/image-only PDFs (multi-page, little extractable text) still pass.
_LAST_REJECT = None  # (content, reason) of the most recent gate rejection → .partial
_OA_CLAIMED = False  # Unpaywall said is_oa=true — if every route still fails, say so:
                     # "full text likely exists, routes are broken/in-press" is different
                     # follow-up from "paywalled" (issue #2, second observation)
_BLOCKED = []        # (kind, url) of every candidate a bot wall answered instead of a PDF
                     # (issue #3). "Blocked by a JS challenge" and "no OA copy" call for
                     # different next steps — a headful browser passes the former.
_FREE_AT_PUBLISHER = None   # PubMed's `free full text[sb]` verdict for this DOI (None = not asked
                            # / unknown). Unpaywall says `closed` for plenty of articles the
                            # publisher gives away (Annals GRADE guidance, Minerva EJPRM — both
                            # 2026-09-06); PubMed's flag is the index that knows.
_SOURCE = None       # (url, unpaywall_version) of the OA candidate that produced the PDF
_LAST_GRAB_URL = None   # final URL (after redirects) of the last response accepted as a PDF


# --- which VERSION of the article is this PDF? (1.9.0) -----------------------------------
# Why (2026-11-03/04): the smoke DOI 10.1186/s12984-023-01168-x has its published PDF on PMC
# and Europe PMC, both of which now wall scripts, so the ladder saved the Research Square
# PREPRINT — and `--title` passed it (65 %) because the titles are near-identical. Exit 0,
# "✓ PDF 已存", nothing to tell the user it was not the version of record (VoR).
#
# Evidence, in order:
#   1. The URL is on a preprint server (or is a doi.org link to a preprint-server DOI) →
#      preprint. A preprint server hosts nothing else, so this beats Unpaywall's `version`:
#      Unpaywall labels that very Research Square copy `acceptedVersion` (checked 2026-11-04).
#   2. Unpaywall's `version` for the oa_location the PDF came from: publishedVersion →
#      published, acceptedVersion → accepted (author accepted manuscript), submittedVersion →
#      preprint.
#   3. A publisher TDM / publisher-landing route → published.
#   Nothing else known → None ("unknown"): no label, no rename — the pre-1.9.0 behaviour.
PREPRINT_HOSTS = (
    "researchsquare.com", "biorxiv.org", "medrxiv.org", "arxiv.org", "ssrn.com",
    "preprints.org", "osf.io", "psyarxiv.com", "chemrxiv.org", "techrxiv.org",
    "authorea.com", "sportrxiv.org", "eartharxiv.org", "engrxiv.org",
)
PREPRINT_DOI_PREFIXES = (
    "10.21203/",   # Research Square
    "10.48550/",   # arXiv
    "10.2139/",    # SSRN
    "10.20944/",   # Preprints.org
    "10.31219/", "10.31234/", "10.31235/", "10.31236/",   # OSF Preprints / PsyArXiv / SocArXiv / …
    "10.26434/",   # ChemRxiv
    "10.36227/",   # TechRxiv
    "10.22541/",   # Authorea
    "10.51224/",   # SportRxiv
)
# bioRxiv / medRxiv share 10.1101 with Cold Spring Harbor's journals (Genome Res 10.1101/gr.…):
# only the date-shaped (2019+) or bare-number (older) suffix is a preprint.
_RXIV_DOI = re.compile(r"^10\.1101/(\d{4}\.\d{2}\.\d{2}\.\d+|\d{5,7})(v\d+)?$")
_UNPAYWALL_VERSION = {"publishedVersion": "published", "acceptedVersion": "accepted",
                      "submittedVersion": "preprint"}
NON_VOR = ("preprint", "accepted")
ZOTERO_TITLE = {"preprint": "Preprint PDF — not the version of record",
                "accepted": "Accepted Manuscript PDF — not the version of record"}
_VERSION_ZH = {"preprint": "預印本（preprint）", "accepted": "作者接受稿（accepted manuscript）"}


def is_preprint_doi(doi) -> bool:
    d = (doi or "").strip().lower()
    return d.startswith(PREPRINT_DOI_PREFIXES) or bool(_RXIV_DOI.match(d))


def preprint_host(url):
    """The preprint server `url` points at — a host, or a doi.org link to its DOI — else None."""
    if not url:
        return None
    low = url.strip().lower()
    host = re.sub(r"^https?://", "", low).split("/")[0].split(":")[0]
    for h in PREPRINT_HOSTS:
        if host == h or host.endswith("." + h):
            return h
    m = re.match(r"^https?://(?:dx\.)?doi\.org/(10\.[^?#\s]+)", low)
    if m and is_preprint_doi(m.group(1)):
        return "doi:" + m.group(1).split("/")[0]
    return None


def classify_version(urls, unpaywall_version=None):
    """→ (version, basis): version ∈ published / accepted / preprint / None (unknown).

    `urls`: every URL the PDF is known by (candidate, final URL after redirects). See the
    evidence order above — a preprint host wins over Unpaywall's `version`."""
    for u in urls:
        h = preprint_host(u)
        if h:
            return "preprint", f"host:{h}"
    v = _UNPAYWALL_VERSION.get(unpaywall_version or "")
    if v:
        return v, f"unpaywall:{unpaywall_version}"
    return None, None


def version_of(route_name, source=None, final_url=None):
    """Version of the PDF a route returned. TDM / publisher-landing routes are the VoR unless
    the final URL says otherwise; the OA route is judged per candidate (`_SOURCE`)."""
    url, upw = source or (None, None)
    urls = [u for u in (url, final_url) if u]
    version, basis = classify_version(urls, upw)
    if version is None and route_name not in ("unpaywall",):
        return "published", f"route:{route_name}"
    return version, basis


_RANK = {"published": 0, None: 1, "accepted": 2, "preprint": 3}


def _version_rank(url, unpaywall_version=None) -> int:
    """Sort key for OA candidates: VoR, unknown, accepted manuscript, preprint."""
    return _RANK[classify_version([url], unpaywall_version)[0]]


def labeled_path(out: pathlib.Path, version) -> pathlib.Path:
    """`<stem>.preprint.pdf` / `<stem>.accepted.pdf` — the filename says what it is."""
    return out.with_name(f"{out.stem}.{version}{out.suffix or '.pdf'}")


def vor_walls(blocked):
    """Bot-walled candidates that may hold the version of record (preprint hosts dropped)."""
    seen, res = set(), []
    for kind, url in blocked:
        if url in seen or preprint_host(url):
            continue
        seen.add(url)
        res.append({"kind": kind, "url": url})
    return res


# Bot walls that answer a PDF URL with HTTP 200 + a small HTML page (issue #3). Each is a
# JavaScript challenge: no header trick, cookie or TLS impersonation gets past it (curl_cffi
# with a Chrome fingerprint gets the same stub from Springer) — only a real browser does.
_CHALLENGE_MARKERS = (
    (b"_fs-ch-", "js_challenge"),               # Springer Nature "Client Challenge" (2026-09)
    (b"<title>client challenge", "js_challenge"),
    (b"recaptcha", "recaptcha"),                # pmc.ncbi.nlm.nih.gov PDF path (two variants seen)
    (b"just a moment", "cf_challenge"),         # Cloudflare
    (b"attention required", "cf_block"),
)


def challenge_kind(content: bytes):
    """Name the bot wall in an HTML response, or None when it is not one."""
    head = content[:4000].lower()
    for marker, kind in _CHALLENGE_MARKERS:
        if marker in head:
            return kind
    return None


# PMC / Europe PMC (issue #7, 2026-10-15): for an article that IS in PMC, the PDF endpoints
# answer a script with HTTP 200 + a small HTML page that runs a JavaScript challenge —
# pmc.ncbi.nlm.nih.gov/articles/PMC…/pdf/ ~1.8 KB, europepmc.org/articles/PMC…?pdf=render
# ~5.5 KB. No marker above names it, so it used to fall through as "no PDF" and the run read
# like "no OA copy". A real browser that navigates to the PDF URL ITSELF (not the article
# page) passes and an in-page fetch() then returns application/pdf.
_PMC_HOSTS = ("pmc.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov", "europepmc.org",
              "www.europepmc.org")
_PMC_STUB_MAX = 20_000     # a real PDF is never this small; an article HTML page is bigger
# Markers seen 2026-11-03 (structure only, no tokens kept): PMC's PDF path answers HTTP 200 +
# 1.8 KB titled "Preparing to download ..." running a proof-of-work script (`POW_CHALLENGE`,
# `POW_COOKIE_NAME`; the cookie it sets is `cloudpmc-viewer-pow`); Europe PMC's render URL
# answers HTTP 403 + 5.5 KB Cloudflare "Just a moment..." (`_cf_chl_opt`) — also for PMCIDs
# whose hasPDF=N, so the hasPDF check must run before a Cloudflare page is called a wall.
# Which PMC variant comes back depends on the User-Agent: a browser UA gets a 20.5 KB page
# titled "Checking your browser - reCAPTCHA" — just over _PMC_STUB_MAX, hence a named marker.
# The agent Edge passed both variants by navigating to the PDF URL.
_PMC_MARKERS = (b"pow_challenge", b"checking your browser", b"_cf_chl_opt", b"just a moment")


def _is_pmc_url(url) -> bool:
    if not url:
        return False
    host = re.sub(r"^https?://", "", url.lower()).split("/")[0]
    return host in _PMC_HOSTS


def _europepmc_has_pdf(pmcid):
    """Europe PMC's own `hasPDF` flag for a PMCID: True / False / None (unknown or error).

    `hasPDF=N` is the one case where a small HTML answer from the render endpoint is an honest
    "no PDF here" (author manuscript served as HTML only), not a wall."""
    try:
        r = requests.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                         params={"query": f"PMCID:{pmcid}", "format": "json",
                                 "resultType": "lite"},
                         timeout=20, headers={"User-Agent": UA})
        if r.status_code != 200:
            return None
        for rec in ((r.json() or {}).get("resultList") or {}).get("result") or []:
            flag = (rec.get("hasPDF") or "").upper()
            if flag in ("Y", "N"):
                return flag == "Y"
    except Exception as e:
        print(f"  Europe PMC hasPDF 查詢略過: {e}")
    return None


def pmc_stub_kind(url, status, content: bytes, final_url=None):
    """Classify a non-PDF answer from a PMC / Europe PMC PDF endpoint.

    Returns "pmc_challenge" (a JS challenge page — the PDF is behind it), "pmc_no_pdf"
    (Europe PMC says it holds no PDF for this PMCID) or None (not a PMC stub).
    A named marker (`_PMC_MARKERS`) counts at HTTP 200 or 403; without one, only the shape
    "HTTP 200 + small HTML" does (the 2026-10 classifier, kept for unseen variants)."""
    if content[:4] == b"%PDF" or not (_is_pmc_url(url) or _is_pmc_url(final_url)):
        return None
    low = content[:_PMC_STUB_MAX].lower()
    marked = any(m in low for m in _PMC_MARKERS)
    if not marked:
        if status != 200 or len(content) > _PMC_STUB_MAX:
            return None
        if b"<script" not in low and b"<html" not in low and b"<!doctype" not in low:
            return None
    elif status not in (200, 403):
        return None
    both = f"{url} {final_url or ''}"
    m = re.search(r"(PMC\d+)", both, re.I)
    # Both hosts: with a browser UA, PMC's own /pdf/ also serves its challenge for a PMCID that
    # has no PDF at all (PMC8670983, author manuscript, 2026-11-03; a plain UA got a 404).
    if m and _europepmc_has_pdf(m.group(1).upper()) is False:
        return "pmc_no_pdf"
    return "pmc_challenge"


def pdf_gate(content: bytes):
    """回 (ok, reason)。多頁一律放行；單頁才看 pre-proof 標記與抽出字量。"""
    try:
        import fitz  # PyMuPDF — requirements 有列，缺了不擋路只警告
    except ImportError:
        print("  ⚠ PyMuPDF 未安裝 → 跳過內容驗證（pip install pymupdf）")
        return True, None
    try:
        with fitz.open(stream=content, filetype="pdf") as doc:
            pages = doc.page_count
            if pages >= 2:
                # 多頁一律放行，但厚到不像單篇時要出聲：會議摘要掛增刊 DOI 時，每一條
                # 路線都會誠實地回整本（pdf_verify.VOLUME_PAGES 用的是同一個門檻）。
                if pages >= 60:
                    print(f"  ⚠ {pages} 頁 — 不像單篇文章，可能是整本期刊／增刊。"
                          "加 --title \"<標題>\" 可自動驗證並切出該篇")
                return True, None
            text = "".join(p.get_text() for p in doc)
    except Exception as e:
        return False, f"PDF 解析失敗（{e}）"
    low = text.lower()
    # Two in-press cover variants observed from the Elsevier TDM API (issue #2):
    # a "Journal Pre-proof" disclaimer sheet (~2k chars) and an "ARTICLE IN PRESS"
    # first-page preview (~4k chars — title/authors/abstract, so a bare char
    # threshold misses it). Either marker on a single-page doc = not the article.
    if "journal pre-proof" in low:
        return False, f"1 頁 Journal Pre-proof 封面（{len(text)} 字元）— 出版社尚無全文可給"
    if "article in press" in low:
        return False, f"1 頁 ARTICLE IN PRESS 預覽（{len(text)} 字元）— 出版社尚無全文可給"
    if len(text) < 3000:
        return False, f"單頁且僅 {len(text)} 字元 — 疑似封面/摘要頁"
    # A single page with no reference section is what a first-page-only preview looks like
    # (the Elsevier TDM API serves exactly that for DOIs the key is not entitled to — the
    # real first page, cut off mid-Introduction, title intact, 5k+ chars, so everything
    # above passes). The bytes alone cannot settle it: a genuine one-page news item or
    # editorial looks the same (Lancet "In Focus", 2026-08-31 corpus). So this is a WARNING,
    # not a rejection — route_elsevier has the authoritative signal (the X-ELS-Status
    # response header) and rejects there; other routes' one-pagers stay accepted.
    if not _has_reference_section(text):
        print(f"  ⚠ 單頁且無參考文獻段（{len(text)} 字元）— 若不是 letter/news 類短文，"
              "多半是只給第一頁的預覽，請人工確認")
    return True, None


_REF_HEADING = re.compile(r"\b(references?|reference list|bibliography|literature cited|"
                          r"works cited)\b", re.I)
_REF_NUMBERED = re.compile(r"^\s*\[?\d{1,3}[\].)]\s+\S", re.M)  # "1. Smith…" / "[1] Smith…"


def _has_reference_section(text: str) -> bool:
    """A reference-list heading, or ≥3 numbered-citation lines (letters often skip the heading)."""
    if _REF_HEADING.search(text):
        return True
    return len(_REF_NUMBERED.findall(text)) >= 3


def valid_pdf(content: bytes) -> bool:
    """magic bytes ＋內容驗證。未過驗證＝當作沒抓到，讓階梯繼續走，退件留給 .partial。"""
    global _LAST_REJECT
    if not is_pdf(content):
        return False
    ok, reason = pdf_gate(content)
    if not ok:
        print(f"  ✗ 內容驗證未過：{reason} → 續走下一路線")
        _LAST_REJECT = (content, reason)
    return ok


# ── 各路線：成功回 bytes(PDF)，失敗回 None（並印診斷，絕不印 key/header）──────────

def route_elsevier(doi):
    key = get_secret("ELSEVIER_TDM_KEY")
    if not key:
        print("⚠ 無 ELSEVIER_TDM_KEY → 先存：python library_session.py secret set ELSEVIER_TDM_KEY")
        return None
    headers = {"X-ELS-APIKey": key, "Accept": "application/pdf", "User-Agent": UA}
    insttoken = get_secret("ELSEVIER_INSTTOKEN")  # 選用；校外解付費才需
    if insttoken:
        headers["X-ELS-Insttoken"] = insttoken
    # A DOI minted by another publisher but hosted by Elsevier today (Ann Rheum Dis
    # 10.1136/annrheumdis-* since 2024, issue #7) is looked up by the PII its doi.org
    # landing carries; Elsevier's own 10.1016 DOIs keep the DOI endpoint.
    pii = landing_pii(doi)
    url = (f"https://api.elsevier.com/content/article/pii/{pii}" if pii
           else f"https://api.elsevier.com/content/article/doi/{doi}")
    # No "view" param: with Accept: application/pdf it is unnecessary, and view=FULL
    # gets rejected (HTTP 400 INVALID_INPUT "View parameter ... not valid") for a
    # subset of articles (observed on several Archives of PMR DOIs) while the same
    # request without it returns the PDF fine.
    try:
        r = requests.get(url, headers=headers, timeout=90)
    except Exception as e:
        print(f"  Elsevier 連線失敗: {e}")
        return None
    els_status = r.headers.get("X-ELS-Status", "")
    print(f"  Elsevier TDM: HTTP {r.status_code} · {len(r.content)} bytes · X-ELS-Status: "
          f"{els_status or '-'}")
    # Entitlement is announced in a response header, not in the status code (2026-08-31,
    # 10.1016/j.jdiacomp.2024.108718): for a DOI the key has no full-text rights to, the API
    # still answers HTTP 200 + a real %PDF — but only the FIRST PAGE, and it says so:
    #   X-ELS-Status: WARNING - Response limited to first page because requestor not entitled to resource
    # (an entitled article gets `X-ELS-Status: OK`). That first page has the title, authors,
    # abstract and the start of the Introduction — enough to pass every content heuristic
    # and a title match — so without reading the header it was returned as the article and
    # the institutional route (which may well be entitled) never ran. The Article
    # Entitlement API would be the cleaner check, but it is not enabled for TDM keys
    # (403 AUTHENTICATION_ERROR), so the header is the signal.
    if r.status_code == 200 and "not entitled" in els_status.lower():
        global _LAST_REJECT
        reason = ("Elsevier TDM 只給第一頁（X-ELS-Status: not entitled — 這把 key 對此篇無全文"
                  "授權）— 非全文；機構訂閱（ClinicalKey）可能仍拿得到")
        print(f"  ✗ {reason} → 續走下一路線")
        if is_pdf(r.content):
            _LAST_REJECT = (r.content, reason)
        return None
    return r.content if r.status_code == 200 and valid_pdf(r.content) else None


def route_wiley(doi):
    token = get_secret("WILEY_TDM_TOKEN")
    if not token:
        print("⚠ 無 WILEY_TDM_TOKEN → 接受 click-through (https://static.wiley.com/tdm/) 後存：")
        print("   python library_session.py secret set WILEY_TDM_TOKEN")
        return None
    headers = {"Wiley-TDM-Client-Token": token, "Accept": "application/pdf", "User-Agent": UA}
    # TDM v1 端點依 DOI 回 PDF（會 302 到實際 PDF；requests 預設跟隨）
    from urllib.parse import quote
    url = f"https://api.wiley.com/onlinelibrary/tdm/v1/articles/{quote(doi, safe='')}"
    try:
        r = requests.get(url, headers=headers, timeout=90)
    except Exception as e:
        print(f"  Wiley 連線失敗: {e}")
        return None
    print(f"  Wiley TDM: HTTP {r.status_code} · {len(r.content)} bytes")
    return r.content if r.status_code == 200 and valid_pdf(r.content) else None


def route_springer(doi):
    # OA Springer/BMC 的 PDF 直連最穩；API key 僅用於確認 OA/配額，非必要
    key = get_secret("SPRINGER_API_KEY")
    if key:
        try:
            r = requests.get("https://api.springernature.com/openaccess/json",
                             params={"q": f"doi:{doi}", "api_key": key},
                             timeout=30, headers={"User-Agent": UA})
            if r.status_code == 200:
                recs = r.json().get("records", [])
                if recs:
                    for u in recs[0].get("url", []):
                        if u.get("format") == "pdf" and u.get("value"):
                            pdf = _grab(u["value"])
                            if pdf:
                                return pdf
        except Exception as e:
            print(f"  Springer API 查詢失敗（改直連）: {e}")
    else:
        print("⚠ 無 SPRINGER_API_KEY（OA 直連通常仍可）→ 需要時存：")
        print("   python library_session.py secret set SPRINGER_API_KEY")
    # 直連 OA content/pdf。2026-09-05 起 link.springer.com 對每個腳本請求（含舊 OA 文章、含
    # 先抓落地頁拿 cookie、含 curl_cffi 模仿 Chrome）都回 HTTP 200 + 3 KB「Client Challenge」
    # JS 頁；*.biomedcentral.com 的 /counter/pdf 也 302 回同一面牆。這裡只做一次，認出牆就
    # 說清楚，剩下交給 PMC 候選（route_unpaywall）與 layer 2 的真瀏覽器。
    pdf = _grab(f"https://link.springer.com/content/pdf/{doi}.pdf")
    if pdf is None and _BLOCKED and _BLOCKED[-1][0] == "js_challenge":
        print("  Springer: 直連被 JS Client Challenge 擋（不是 cookie gate、不是無 OA）→ "
              "改靠 PMC 候選；都沒有時 layer 2 的 headful 瀏覽器可過此牆")
    return pdf


def _mdpi_cdn_urls(doi):
    """10.3390 → mdpi-res.com CDN 上的 PDF 候選（issue #3）。

    www.mdpi.com 本站對腳本一律 Cloudflare 403（含 Semantic Scholar 給的 /pdf 連結），但
    文章 PDF 同時放在 CDN：
      https://mdpi-res.com/d_attachment/{j}/{j}-{vol}-{art:05d}/article_deploy/{j}-{vol}-{art:05d}.pdf
    `{j}` 有兩種：DOI 裡的期刊代碼（life、ijerph、jcm…）或期刊全名去空白（nutrients、
    sensors、antioxidants…）——DOI 代碼 nu/s/antiox 的檔名用全名。2026-09-05 抽 17 個 DOI
    兩種擇一命中 16 個。DOI 尾碼＝代碼＋卷＋兩位期號＋文章號；卷號長度從 Crossref 拿。"""
    m = re.match(r"^10\.3390/([a-z]+)(\d+)$", doi.lower())
    if not m:
        return []
    code, digits = m.group(1), m.group(2)
    vol = title = None
    try:
        r = requests.get(f"https://api.crossref.org/works/{doi}", timeout=20,
                         headers={"User-Agent": UA})
        if r.status_code == 200:
            msg = (r.json() or {}).get("message") or {}
            vol = msg.get("volume")
            title = (msg.get("container-title") or [None])[0]
    except Exception as e:
        print(f"  Crossref 查詢略過: {e}")
    if vol and digits.startswith(vol) and len(digits) > len(vol) + 2:
        art = digits[len(vol) + 2:]
    else:  # Crossref 沒答：假設四位文章號、兩位期號
        art, vol = digits[-4:], digits[:-6] or None
    if not vol:
        return []
    art = art.zfill(5)
    slugs = [code]
    if title:
        slug = re.sub(r"[^a-z0-9]", "", title.lower())
        if slug and slug != code:
            slugs.append(slug)
    return [f"https://mdpi-res.com/d_attachment/{j}/{j}-{vol}-{art}/article_deploy/{j}-{vol}-{art}.pdf"
            for j in slugs]


def route_mdpi(doi):
    urls = _mdpi_cdn_urls(doi)
    if not urls:
        print("  MDPI: DOI 不符 <代碼><卷><期><文章號> 型式 → 略過 CDN 直連")
        return None
    for u in urls:
        pdf = _grab(u)
        if pdf:
            return pdf
    return None


def _pmc_render_url(url):
    """PMC 落地頁（reCAPTCHA 擋）→ 轉 Europe PMC 直接出 PDF 的 render 端點。非 PMC 回 None。"""
    if not url:
        return None
    low = url.lower()
    if ("ncbi.nlm.nih.gov" in low or "pmc.ncbi" in low or "europepmc.org" in low):
        m = re.search(r"(PMC\d+)", url, re.I)
        if m:
            return f"https://europepmc.org/articles/{m.group(1).upper()}?pdf=render"
    return None


def _pmcid_lookup(doi):
    """DOI→PMCID：NCBI idconv，查無或出錯再問 Europe PMC search（兩個獨立索引）。查無回 None。"""
    try:
        params = {"ids": doi, "format": "json", "tool": "paper_fetch"}
        if UNPAYWALL_EMAIL:
            params["email"] = UNPAYWALL_EMAIL
        r = requests.get("https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/",
                         params=params, timeout=20, headers={"User-Agent": UA})
        if r.status_code == 200:
            for rec in (r.json() or {}).get("records", []):
                if rec.get("pmcid"):
                    print(f"  idconv: {doi} → {rec['pmcid']}")
                    return rec["pmcid"].upper()
    except Exception as e:
        print(f"  idconv 查詢略過: {e}")
    try:
        r = requests.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                         params={"query": f'DOI:"{doi}"', "format": "json",
                                 "resultType": "lite"},
                         timeout=20, headers={"User-Agent": UA})
        if r.status_code == 200:
            for rec in ((r.json() or {}).get("resultList") or {}).get("result") or []:
                if rec.get("pmcid"):
                    print(f"  Europe PMC search: {doi} → {rec['pmcid']}")
                    return rec["pmcid"].upper()
    except Exception as e:
        print(f"  Europe PMC 查詢略過: {e}")
    return None


def _pmcid_render_url(doi):
    """DOI→PMCID → Europe PMC render 端點。

    `_pmc_render_url` 只在候選 URL 字面帶 PMC 時觸發；NIH author manuscript 常在 PMC
    但 Unpaywall 只給 landing page 或漏索引 → 這裡直接查 PMCID 補一條候選。查無回 None。

    有 PMCID 時腳本能用的 PDF 端點只有 Europe PMC 這一個：pmc.ncbi.nlm.nih.gov 的 /pdf/
    回 reCAPTCHA 頁，Europe PMC REST 的 fullTextXML 是 XML 不是 PDF（issue #3 查證）。
    Europe PMC 偶爾回 HTTP 500 是暫時的（同一 URL 幾小時後 200），由 _grab 重試一次處理。"""
    pmcid = _pmcid_lookup(doi)
    return f"https://europepmc.org/articles/{pmcid}?pdf=render" if pmcid else None


def _semantic_scholar_pdf(doi):
    """Semantic Scholar Graph API 的 openAccessPdf 兜底。

    ==為什麼加（2026-07-14）==：Unpaywall 會漏 index 一部分 OA（尤其 preprint server 版本、
    以及某些出版社的 hybrid OA）；S2 的 openAccessPdf 是另一個獨立的 OA 索引，兩者互補。
    無 API key 也能用（有 rate limit，偶爾 429 → 靜默略過，不影響其他候選）。查無回 None。"""
    try:
        r = requests.get(f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}",
                         params={"fields": "openAccessPdf"}, timeout=20,
                         headers={"User-Agent": UA})
        if r.status_code == 200:
            oa = (r.json() or {}).get("openAccessPdf") or {}
            url = oa.get("url")
            if url:
                print(f"  Semantic Scholar openAccessPdf: {url}")
                return url
        elif r.status_code != 404:
            print(f"  Semantic Scholar: HTTP {r.status_code}（略過）")
    except Exception as e:
        print(f"  Semantic Scholar 查詢略過: {e}")
    return None


def _local_oa_url(doi):
    """paper-radar 本地 db 的 oa_pdf_url 兜底（唯讀，選用）。未設定/查不到/出錯回 None。"""
    if not PAPER_RADAR_DB or not PAPER_RADAR_DB.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{PAPER_RADAR_DB}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute("select oa_pdf_url from papers where doi=?", (doi,)).fetchone()
        finally:
            con.close()
        return row[0] if row and row[0] else None
    except Exception as e:
        print(f"  本地 db 查詢略過: {e}")
        return None


def route_unpaywall(doi):
    """OA 兜底：彙整 Unpaywall 所有 oa_locations + 本地 db 的候選 PDF，逐一試抓。

    修正點：①不再只看 best_oa_location.url_for_pdf，遍歷所有 location；
    ②PMC 落地頁轉 Europe PMC render 端點（PMC 已上 reCAPTCHA 擋 bot）；
    ③本地 db oa_pdf_url 兜底；④落地頁抓 citation_pdf_url meta（涵蓋機構 repository）。
    """
    global _SOURCE
    candidates = []   # 直連 PDF 候選（依序、去重）
    landings = []     # 落地頁候選（最後才試 meta / 直接是 PDF）
    upw_version = {}  # url → Unpaywall `version` of the oa_location it came from (1.9.0)

    def note_version(u, v):
        if u and v and u not in upw_version:
            upw_version[u] = v

    def add_pdf(u, v=None):
        note_version(u, v)
        if u and u not in candidates:
            candidates.append(u)

    def add_landing(u, v=None):
        note_version(u, v)
        if u and u not in landings:
            landings.append(u)

    if not UNPAYWALL_EMAIL:
        print("  Unpaywall: 未設定 unpaywall_email（config.yaml）→ 略過 OA 查詢")
    else:
        try:
            r = requests.get(f"https://api.unpaywall.org/v2/{doi}",
                             params={"email": UNPAYWALL_EMAIL}, timeout=20,
                             headers={"User-Agent": UA})
            if r.status_code == 200:
                j = r.json() or {}
                if j.get("is_oa"):
                    global _OA_CLAIMED
                    _OA_CLAIMED = True
                locs = []
                if j.get("best_oa_location"):
                    locs.append(j["best_oa_location"])
                locs += (j.get("oa_locations") or [])
                for loc in locs:
                    if not loc:
                        continue
                    v = loc.get("version")
                    add_pdf(loc.get("url_for_pdf"), v)
                    add_pdf(_pmc_render_url(loc.get("url_for_pdf")), v)
                    add_pdf(_pmc_render_url(loc.get("url")), v)
                    add_landing(loc.get("url"), v)
                if not locs:
                    print(f"  Unpaywall: is_oa={j.get('is_oa')} oa_status={j.get('oa_status')} · 無 OA location")
            else:
                print(f"  Unpaywall: HTTP {r.status_code}")
        except Exception as e:
            print(f"  Unpaywall 查詢失敗: {e}")

    # DOI→PMCID 直查兜底（author manuscript 在 PMC 但 Unpaywall 漏列/只給 landing）
    add_pdf(_pmcid_render_url(doi))

    # Semantic Scholar openAccessPdf 兜底（獨立於 Unpaywall 的 OA 索引，互補）
    s2 = _semantic_scholar_pdf(doi)
    if s2:
        add_pdf(s2)
        add_pdf(_pmc_render_url(s2))
        add_landing(s2)

    # 本地 db 兜底（Unpaywall 未 index 或未給 PDF 時）
    local = _local_oa_url(doi)
    if local:
        add_pdf(_pmc_render_url(local))
        add_landing(local)

    if not candidates and not landings:
        print("  OA: 無任何候選 URL")
        return None

    # Version of record first, preprints last (stable within a rank). Unpaywall lists the
    # Research Square copy BEFORE the PMC one for the smoke DOI: the preprint won, and the
    # walled PMC copy — the URL a user needs to open by hand — was never even tried.
    candidates.sort(key=lambda u: _version_rank(u, upw_version.get(u)))
    landings.sort(key=lambda u: _version_rank(u, upw_version.get(u)))
    for u in candidates:
        print(f"  OA 候選 PDF: {u}"
              + (f"（Unpaywall version={upw_version[u]}）" if u in upw_version else ""))
        pdf = _grab(u)
        if pdf:
            _SOURCE = (u, upw_version.get(u))
            return pdf
    for u in landings:
        pdf = _grab_via_landing(u)
        if pdf:
            _SOURCE = (u, upw_version.get(u))
            return pdf
    print("  OA: 所有候選皆未取得有效 PDF")
    return None


_RETRY_5XX_WAIT_S = 3


def _grab(url, referer=None):
    """通用 GET → 驗證 %PDF。用 browser UA。

    5xx 重試一次（Europe PMC render 對同一 PMCID 先 500、稍後 200——issue #3）；HTTP 200
    卻是 bot 牆的 HTML（Springer Client Challenge、reCAPTCHA、Cloudflare）認出來、記進
    _BLOCKED 並印名字，讓「被牆擋」和「沒有 OA 副本」在 log 與 envelope 裡分得開。"""
    headers = {"User-Agent": BROWSER_UA, "Accept": "application/pdf,*/*"}
    if referer:
        headers["Referer"] = referer
    r = None
    for attempt in (1, 2):
        try:
            r = requests.get(url, timeout=90, headers=headers, allow_redirects=True)
        except Exception as e:
            print(f"  下載失敗 {url}: {e}")
            return None
        print(f"  GET {url} → HTTP {r.status_code} · {len(r.content)} bytes")
        if r.status_code < 500 or attempt == 2:
            break
        print(f"  HTTP {r.status_code} 多半是暫時的 → {_RETRY_5XX_WAIT_S} s 後重試一次")
        time.sleep(_RETRY_5XX_WAIT_S)
    if r.status_code == 200 and valid_pdf(r.content):
        global _LAST_GRAB_URL
        _LAST_GRAB_URL = getattr(r, "url", None) or url
        return r.content
    # PMC hosts first: Europe PMC's Cloudflare page must not be called a wall when its own
    # hasPDF=N says there is no PDF behind it (2026-11-03).
    pmc = pmc_stub_kind(url, r.status_code, r.content, getattr(r, "url", None))
    if pmc == "pmc_no_pdf":
        print("  Europe PMC hasPDF=N：這篇在 PMC 只有 HTML 全文（作者稿），沒有 PDF 可抓")
        kind = None
    elif pmc:
        kind = pmc
    else:
        kind = challenge_kind(r.content) if r.content[:4] != b"%PDF" else None
    if kind == "pmc_challenge":
        _BLOCKED.append((kind, url))
        print(f"  ✗ PMC／Europe PMC 回的是 JS challenge 頁（{len(r.content)} bytes HTML），"
              "不是「沒有 PDF」—— 真瀏覽器要直接 navigate 到這個 PDF 網址本身"
              "（只開文章頁不夠），再頁內 fetch")
    elif kind:
        _BLOCKED.append((kind, url))
        print(f"  ✗ 回應是 bot 牆（{kind}）而非 PDF —— 腳本過不了，真瀏覽器（layer 2 headful）可以")
    return None


def _grab_via_landing(url):
    """落地頁：本身若是 PDF 直接收；否則抓 citation_pdf_url meta 再抓一層。涵蓋機構 repository。"""
    try:
        r = requests.get(url, timeout=60, headers={"User-Agent": BROWSER_UA},
                         allow_redirects=True)
    except Exception as e:
        print(f"  落地頁失敗 {url}: {e}")
        return None
    if r.status_code == 200 and valid_pdf(r.content):
        global _LAST_GRAB_URL
        _LAST_GRAB_URL = getattr(r, "url", None) or url
        print(f"  落地頁本身即 PDF: {url} · {len(r.content)} bytes")
        return r.content
    kind = challenge_kind(r.content) if r.content[:4] != b"%PDF" else None
    if kind or r.status_code in (403, 429, 503):
        # A bot wall in front of the landing page (Cloudflare "Just a moment", Atypon 403):
        # not a verdict about the article — the same URL renders in a real browser.
        _BLOCKED.append((kind or f"http_{r.status_code}", r.url))
        print(f"  ✗ 落地頁 {r.url} → HTTP {r.status_code}"
              f"（{kind or 'bot 牆／拒答'}）—— 腳本過不了，真瀏覽器（layer 2 direct）可以")
        return None
    if "html" not in r.headers.get("content-type", "").lower():
        return None
    m = re.search(r'citation_pdf_url"\s+content="([^"]+)"', r.text)
    if not m:
        return None
    pdf_url = m.group(1)
    if pdf_url == url:
        return None
    print(f"  落地頁 meta citation_pdf_url: {pdf_url}")
    return _grab(pdf_url, referer=r.url)


def pubmed_free_full_text(doi):
    """PubMed 的「free full text」旗標：True／False／None（查不到或出錯）。

    一個 esearch 就夠：`"<doi>"[doi] AND free full text[sb]` 有命中＝PubMed 知道出版社（或
    PMC）免費給全文。它和 Unpaywall 是兩個獨立索引，而且對「出版社自己免費開放、沒掛 CC
    授權」的文章，Unpaywall 常記 closed（2026-09-06：Annals GRADE Guidance 42 與 Minerva
    EJPRM 2019 都是 closed，PubMed 都標 free）。查不到 DOI（PubMed 沒收錄）回 None。"""
    try:
        base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
        common = {"db": "pubmed", "retmode": "json", "tool": "paper_fetch"}
        if UNPAYWALL_EMAIL:
            common["email"] = UNPAYWALL_EMAIL
        r = requests.get(base, params={**common, "term": f'"{doi}"[doi]'}, timeout=20,
                         headers={"User-Agent": UA})
        if r.status_code != 200 or int(r.json()["esearchresult"].get("count", 0)) == 0:
            return None
        r = requests.get(base, params={**common, "term": f'"{doi}"[doi] AND free full text[sb]'},
                         timeout=20, headers={"User-Agent": UA})
        if r.status_code != 200:
            return None
        return int(r.json()["esearchresult"].get("count", 0)) > 0
    except Exception as e:
        print(f"  PubMed 查詢略過: {e}")
        return None


def route_pubmed_free(doi):
    """PubMed 說免費、Unpaywall 說 closed 的那一類：直接去出版社落地頁找 PDF。

    腳本能過的出版社（沒有 bot 牆）這裡就拿到了；有牆的（Cloudflare、Atypon）會被
    `_grab_via_landing` 認出並記進 `_BLOCKED`——那不是「無全文」，是 layer 2 direct 路線
    （真瀏覽器直連出版社、不經 proxy）的觸發條件。"""
    global _FREE_AT_PUBLISHER
    _FREE_AT_PUBLISHER = pubmed_free_full_text(doi)
    if not _FREE_AT_PUBLISHER:
        print(f"  PubMed free full text: {_FREE_AT_PUBLISHER}"
              + ("（PubMed 未收錄此 DOI）" if _FREE_AT_PUBLISHER is None else "") + " → 略過")
        return None
    print("  PubMed 標記 free full text（Unpaywall 沒說）→ 試出版社落地頁")
    return _grab_via_landing(f"https://doi.org/{doi}")


_LANDING = {}          # doi → final doi.org landing URL (one lookup per DOI per process)
_LANDING_HOPS = 6


def doi_landing(doi):
    """Follow doi.org's redirect chain by Location headers only (no body, no JS) → final URL.

    None when the lookup fails. A bot wall on the last hop still tells us the host."""
    if doi in _LANDING:
        return _LANDING[doi]
    from urllib.parse import urljoin
    url, final = f"https://doi.org/{doi}", None
    for _ in range(_LANDING_HOPS):
        try:
            r = requests.get(url, allow_redirects=False, timeout=15, stream=True,
                             headers={"User-Agent": UA})
            r.close()
        except Exception as e:
            print(f"  doi.org 落地查詢失敗（{type(e).__name__}）→ 只能依前綴選路線")
            break
        final = url
        loc = r.headers.get("location")
        if not (300 <= r.status_code < 400 and loc):
            break
        url = final = urljoin(url, loc)
    _LANDING[doi] = final
    return final


_PII_RE = re.compile(r"/pii/([SB][0-9]{7}[0-9X][0-9]{7}[0-9X])", re.I)


def landing_pii(doi):
    """Elsevier PII from an already-resolved doi.org landing (linkinghub / ScienceDirect)."""
    m = _PII_RE.search(_LANDING.get(doi) or "")
    return m.group(1).upper() if m else None


def _landing_host(url):
    return re.sub(r"^https?://", "", (url or "").lower()).split("/")[0]


def routes_for(doi):
    """依 DOI 前綴排序路線，永遠以 Unpaywall 兜底，最後問 PubMed 的 free 旗標。

    前綴不在表上時解一次 doi.org、用落地 host 選 TDM 路線：DOI 前綴是「誰註冊的」，
    不是「現在誰在出版」（issue #7：Ann Rheum Dis `10.1136/annrheumdis-*` 2024 起由 Elsevier
    出版，doi.org 落在 linkinghub.elsevier.com/retrieve/pii/…）。"""
    d = doi.lower()
    if d.startswith("10.1016"):
        primary = [route_elsevier]
    elif d.startswith("10.1002") or d.startswith("10.1111"):
        primary = [route_wiley]
    elif d.startswith("10.1007") or d.startswith("10.1186"):
        primary = [route_springer]
    elif d.startswith("10.3390"):
        primary = [route_mdpi]
    else:
        primary = []
        host = _landing_host(doi_landing(doi))
        route = _HOST_ROUTES.get(host)
        if route:
            primary = [route]
            print(f"  doi.org 落在 {host}（前綴 {doi.split('/')[0]} 不是這家）→ 走 "
                  f"{route.__name__.removeprefix('route_')} 路線"
                  + (f"（PII {landing_pii(doi)}）" if route is route_elsevier and landing_pii(doi)
                     else ""))
    return primary + [route_unpaywall, route_pubmed_free]


# Landing host → TDM route, for DOIs whose prefix belongs to another registrant.
_HOST_ROUTES = {
    "linkinghub.elsevier.com": route_elsevier,
    "www.sciencedirect.com": route_elsevier,
    "onlinelibrary.wiley.com": route_wiley,
    "link.springer.com": route_springer,
}


def content_check(pdf: bytes, title, out):
    """第二層驗證：這份 PDF 是不是「那一篇」。沒給 title 就回空 dict（不做）。

    整本增刊（volume_like）會就地切出該篇，==整本保留成 <stem>_volume.pdf 不刪==：
    它是複查「切的那頁對不對」唯一的依據。

    title_absent（抽得出文字、前幾頁卻沒有標題、又不是整本）自 1.5.6 起==是退件==
    （issue #6）：Unpaywall 把另一位 Huang 2009 的 OSTI 預印本掛在這個 DOI 下，40 頁、
    完全合法的 PDF 以要求的檔名落地、報成功，批次呼叫端只看檔案存不存在就收下了——這正是
    pdf_verify 要擋的事。退件改存 `<stem>.rejected.pdf`（留給人看是什麼：別篇、勘誤、摘要頁）、
    階梯繼續往下走（此例 ClinicalKey 路線自己就抓得到對的）。掃描版式／標題在圖裡的
    真陽性確實存在，但比「抓到別篇」少得多，而且檔案還在，改個名就回來。
    no_text 沒東西可比，維持只警告不擋。"""
    if not title:
        return {}
    try:
        import pdf_verify
    except ImportError:
        print("  ⚠ pdf_verify 不可用 → 跳過內容驗證")
        return {}
    res = pdf_verify.verify(pdf, title)
    info = {"verify": res["verdict"], "verify_detail": res["detail"]}
    if res["verdict"] == "match":
        print(f"  ✓ 內容驗證：{res['detail']}")
        return info
    print(f"  ⚠ 內容驗證：{res['verdict']} — {res['detail']}")
    if res["verdict"] == "title_absent":
        info["rejected"] = True
        if out:
            rej = _rejected_path(out)
            out.replace(rej)
            info["rejected_path"] = str(rej)
            print(f"  ✗ 是 PDF，但不是這篇（前幾頁沒有標題）→ 移到 {rej.name}，不算成功；"
                  "續走下一路線。開檔看一眼是什麼；確定就是這篇再改名回來。")
        else:
            print("  ✗ 是 PDF，但不是這篇（前幾頁沒有標題）→ 不算成功；續走下一路線。")
        return info
    if res["verdict"] == "volume_like" and out:
        cut = pdf_verify.extract(out, title)
        if cut["extracted"]:
            print(f"  ✂ 從整本切出 p{cut['first_page']}-{cut['last_page']}／{cut['pages']} 頁"
                  f"（連續命中 {cut['ratio']:.0%}，第二名 {cut['runner']:.0%}）")
            print(f"    整本保留 → {cut['volume_path']}")
            info.update({"verify": "extracted_from_volume",
                         "volume_path": cut["volume_path"],
                         "extracted_pages": [cut["first_page"], cut["last_page"]]})
        else:
            print(f"  ✗ 整本裡定位不到這篇（{cut['reason']}）→ 檔案原樣留著，人工確認")
    return info


def _rejected_path(out: pathlib.Path) -> pathlib.Path:
    """`<stem>.rejected.pdf`：合法 PDF、但驗證說不是這篇（issue #6）。"""
    return out.with_name(out.stem + ".rejected.pdf")


def _non_vor_notice(doi, version, basis, source_url, path):
    """Say loudly that the PDF is a preprint / accepted manuscript, and where the version of
    record was walled off. Returns the envelope fields (exit code stays 0)."""
    walls = vor_walls(_BLOCKED)
    vor_url = f"https://doi.org/{doi}"
    zh = _VERSION_ZH[version]
    print(f"\n⚠ 這份是{zh}，不是正式出版版本（version of record）。")
    print(f"  判斷依據：{basis}；來源：{source_url}")
    if path:
        print(f"  檔名已標示 → {pathlib.Path(path).name}")
    print(f"  放進 Zotero 時把附件標題設成：「{ZOTERO_TITLE[version]}」")
    if walls:
        print("  正式版被 bot 牆擋在這些網址（腳本過不了，用自己的瀏覽器開；PMC 要直接開 PDF 網址本身）：")
        for w in walls:
            print(f"    [{w['kind']}] {w['url']}")
    print(f"  出版社頁面（正式版）：{vor_url}")
    return {"vor_url": vor_url, "vor_blocked": walls,
            "zotero_attachment_title": ZOTERO_TITLE[version]}


def run_ladder(doi, out, title=None):
    """Walk the route ladder. Returns an envelope dict (also the --json payload).

    Exit-code contract — same table as library_session.py so orchestrators need one rule:
      0 = valid PDF obtained (saved if an output path was given) — and, with --title,
          verified to be THIS article (a title_absent file is `<stem>.rejected.pdf`, not 0)
      1 = usage error
      2 = every automatic route exhausted — envelope carries the resolver link
      7 = nothing but bot walls answered (envelope `blocked`) — not evidence about the paper
    """
    global _SOURCE, _LAST_GRAB_URL
    started = time.time()
    tried = []
    title_reject = None   # (route, info) of a PDF that verified as NOT this article
    for route in routes_for(doi):
        name = route.__name__.removeprefix("route_")
        print(f"→ 試 {name}")
        tried.append(name)
        _SOURCE = _LAST_GRAB_URL = None
        pdf = route(doi)
        if pdf:
            path = None
            if out:
                out.write_bytes(pdf)
                path = str(out)
            checked = content_check(pdf, title, out)
            if checked.get("rejected"):
                # A wrong article under the requested name reads as success to every batch
                # caller. Keep walking — the next rung may hold the real one (issue #6).
                title_reject = (name, checked)
                continue
            # The candidate URL (stable) over the redirect target (often a signed asset URL).
            source_url = (_SOURCE[0] if _SOURCE else None) or _LAST_GRAB_URL
            version, basis = version_of(name, _SOURCE, _LAST_GRAB_URL)
            # A preprint DOI asked for is a preprint delivered: truthful, nothing to warn about.
            non_vor = version in NON_VOR and not is_preprint_doi(doi)
            data = out.read_bytes() if (path and checked.get("extracted_pages")) else pdf
            if non_vor and out:
                labeled = labeled_path(out, version)
                out.replace(labeled)
                path = str(labeled)
            if out:
                print(f"✓ PDF 已存 → {path} ({len(data)} bytes)")
                print("  下一步：把此 PDF 拖進對應 Zotero item，ZotMoov 會自動搬到 linked-files 資料夾並轉 linked。")
                if title_reject and title_reject[1].get("rejected_path"):
                    with contextlib.suppress(OSError):    # superseded by the verified article
                        pathlib.Path(title_reject[1]["rejected_path"]).unlink()
            else:
                print(f"✓ 抓到有效 PDF（{len(pdf)} bytes）；未指定輸出檔，未存。")
            env = {"schema": 1, "doi": doi, "ok": True, "route": name,
                   "tried": tried, "bytes": len(data),
                   "sha256": hashlib.sha256(data).hexdigest(), "path": path,
                   "version": version, "version_basis": basis, "source_url": source_url,
                   "elapsed_s": round(time.time() - started, 1)}
            env.update(checked)
            if non_vor:
                env.update(_non_vor_notice(doi, version, basis, source_url, path))
            return env

    # 全部失敗 → 機構 SFX 連結
    resolver = SFX_BASE.format(doi=doi) if SFX_BASE else None
    partial_path = reject_reason = None
    title_rej: dict = {}
    if title_reject:
        rname, info = title_reject
        title_rej = {"verify": info["verify"], "verify_detail": info["verify_detail"],
                    "rejected_route": rname, "rejected_path": info.get("rejected_path")}
        print(f"\n✗ {rname} 路線給了一份 PDF，但內容驗證說不是這篇（{info['verify_detail']}）"
              + (f"，留在 {info['rejected_path']}" if info.get("rejected_path") else "") + "。")
        print("  拿錯文件比缺全文更糟——不算成功。多半是 OA 聚合站把別篇掛在這個 DOI 下"
              "（Unpaywall/OSTI/機構典藏），機構路線常能抓到對的：library_session.py fetch")
    if _LAST_REJECT:
        rejected, reject_reason = _LAST_REJECT
        if out:
            partial = out.with_name(out.name + ".partial")
            partial.write_bytes(rejected)
            partial_path = str(partial)
        print(f"\n✗ 有路線回應但內容未過驗證：{reject_reason}")
        if partial_path:
            print(f"  退件已留存（標題/作者 metadata 仍可用）→ {partial_path}")
        print("  多半是文章 in-press、出版社尚未釋出正式全文 → 走機構管道或過幾天重試。")
    elif _BLOCKED:
        kinds = sorted({k for k, _ in _BLOCKED})
        print(f"\n✗ 候選 URL 有 {len(_BLOCKED)} 個被 bot 牆（{', '.join(kinds)}）擋下，其餘皆無效。")
        if not title_reject:
            print("  exit 7（blocked）：這是牆，不是「這篇沒有全文」。")
        pmc_walled = [u for k, u in _BLOCKED if k == "pmc_challenge"]
        if pmc_walled:
            print("  PMC／Europe PMC 有這篇，但 PDF 端點回 JS challenge → 用真瀏覽器直接開 PDF 網址"
                  "本身（不是文章頁），等 challenge 過、再存檔／頁內 fetch：")
            for u in pmc_walled:
                print(f"    {u}")
        if _FREE_AT_PUBLISHER:
            print("  PubMed 標記 free full text：出版社站上就是免費的，只是擋腳本 → layer 2 的 direct "
                  "路線（真瀏覽器直連出版社，不需機構帳號）：library_session.py fetch <DOI> <out.pdf>")
        else:
            print("  全文多半存在（牆後面就是 PDF）→ 用 layer 2 的真瀏覽器："
                  "library_session.py fetch <DOI> <out.pdf>；或稍後重試。這不是付費牆。")
    elif _FREE_AT_PUBLISHER:
        print("\n✗ PubMed 標記 free full text，但出版社落地頁上找不到腳本抓得到的 PDF 連結。")
        print("  → layer 2 的 direct 路線會在真瀏覽器裡找（含中繼下載頁）：library_session.py fetch")
    elif _OA_CLAIMED:
        print("\n✗ Unpaywall 標記 is_oa=true，但所有自動候選 URL 皆失效（in-press 常見）。")
        print("  全文多半存在 → 走機構 resolver 或稍後重試，而非付費牆。")
    else:
        print("\n✗ 自動路線皆未取得 PDF（可能付費牆或 Cloudflare）。")
    if resolver:
        print("  改走機構圖書館（已登入機構 session 後）:")
        print(f"  {resolver}")
    else:
        print("  設定 config.yaml 的 institution.sfx_base 可在此印出你機構的 SFX 連結。")
    if doi.lower().startswith(("10.1002", "10.1111")):     # a Wiley URL for a non-Wiley DOI is noise (issue #8)
        print("  Wiley 付費可直接: https://onlinelibrary.wiley.com/doi/pdfdirect/"
              f"{doi}?download=true（機構 IP/session 下）")
    return {"schema": 1, "doi": doi, "ok": False, "route": None, "tried": tried,
            "bytes": 0, "sha256": None, "path": None, "resolver_url": resolver,
            "partial_path": partial_path, "reject_reason": reject_reason,
            "oa_claimed": _OA_CLAIMED, "free_at_publisher": _FREE_AT_PUBLISHER,
            "blocked_by": [{"kind": k, "url": u} for k, u in _BLOCKED],
            # Nothing came back but walls → exit 7, like library_session: the wall, not the
            # paper. A content rejection or a wrong-article PDF is evidence → stays 2.
            "blocked": bool(_BLOCKED) and not _LAST_REJECT and not title_reject,
            **title_rej,
            "elapsed_s": round(time.time() - started, 1)}


def main():
    argv = sys.argv[1:]
    as_json = "--json" in argv
    title = None
    args = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            pass
        elif a == "--title":
            i += 1
            title = argv[i] if i < len(argv) else None
        elif a.startswith("--title="):
            title = a.split("=", 1)[1]
        else:
            args.append(a)
        i += 1
    if not args:
        print('用法: python paper_fetch.py [--json] [--title "<標題>"] <DOI> [out.pdf]',
              file=sys.stderr)
        sys.exit(1)
    doi = args[0].strip().removeprefix("https://doi.org/").removeprefix("doi:")
    out = pathlib.Path(args[1]) if len(args) > 1 else None

    print(f"DOI: {doi}", file=sys.stderr if as_json else sys.stdout)
    if as_json:
        # --json contract: stdout carries EXACTLY one JSON envelope; every
        # diagnostic line the routes print is rerouted to stderr.
        with contextlib.redirect_stdout(sys.stderr):
            env = run_ladder(doi, out, title)
            if not env["ok"]:
                # The last-resort finish, drafted but never posted (reddit_request.py):
                # refused when the article is OA or walled-but-free — those go to layer 2.
                try:
                    import reddit_request
                    env["reddit_draft"] = reddit_request.draft_for_envelope(doi, env)
                except Exception as e:
                    env["reddit_draft"] = {"refused": f"error: {type(e).__name__}"}
        print(json.dumps(env, ensure_ascii=False))
    else:
        env = run_ladder(doi, out, title)
    sys.exit(exit_code(env))


def exit_code(env) -> int:
    """0 ok · 7 every candidate that should have held the PDF was a bot wall · 2 otherwise."""
    if env["ok"]:
        return 0
    return 7 if env.get("blocked") else 2


if __name__ == "__main__":
    main()
