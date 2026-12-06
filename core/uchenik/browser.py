"""Управляемое окно уже установленного Chrome или Edge.

Свой браузер не скачивается. Пароль сюда не передаётся и не сохраняется.
Человек входит сам. Агент читает уроки открытого курса и забирает материалы.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

from uchenik.paths import data_dir
from uchenik.winquiet import popen as quiet_popen

PORT = 9222
MAX_LESSONS = 40
MAX_MATERIALS = 30
MAX_MATERIAL_BYTES = 8_000_000

_DENY = re.compile(
    r"(logout|log-out|signout|sign-out|login|signin|sign-in|password|payment|checkout|billing|cart|account|profile|settings|oauth)",
    re.IGNORECASE,
)
_LESSON = re.compile(r"(lesson|lecture|module|lektion|/step/|урок|занят|лекци|модул)", re.IGNORECASE)
_NEXT = re.compile(r"^(следующ\w*|далее|next|впер[её]д)$", re.IGNORECASE)
_FILE_HINT = re.compile(r"(fileservice|/download|/attachment|/files/|/file/)", re.IGNORECASE)
_MATERIAL_EXT = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".zip",
    ".txt", ".md", ".markdown", ".csv", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp3",
}
_PUBLIC_TWO = {"co.uk", "com.au", "co.jp", "com.br", "co.nz", "com.tr"}
_TEXT_TYPES = {"text/plain", "text/markdown", "text/csv"}
_SKIP_NAME = re.compile(r"^(скачать|download|файл|file)$", re.IGNORECASE)

_EXTRACT = """
(() => {
  const root = document.querySelector("article, main, [role=main]") || document.body;
  const box = root.cloneNode(true);
  box.querySelectorAll("script,style,noscript").forEach((node) => node.remove());
  const text = (box.innerText || "").trim().slice(0, 200000);
  const anchors = [...root.querySelectorAll("a[href]")].slice(0, 400).map((node) => ({
    href: node.href,
    text: (node.innerText || node.getAttribute("aria-label") || "").replace(/\\s+/g, " ").trim().slice(0, 180),
    download: node.hasAttribute("download")
  }));
  return {
    title: (document.title || "").slice(0, 180),
    text,
    url: location.href,
    locked: !!document.querySelector("input[type=password]"),
    anchors
  };
})()
"""


def validate_course_url(value: str) -> str:
    found = public_url(value)
    if not found:
        raise ValueError("Нужна обычная ссылка http(s) без пароля.")
    return found


def public_url(value: str) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        return None
    path = parts.path or "/"
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def find_browser() -> tuple[str, str] | None:
    candidates = []
    if os.name == "nt":
        roots = [os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")]
        for root in roots:
            if not root:
                continue
            candidates.append((str(Path(root) / "Google/Chrome/Application/chrome.exe"), "Chrome"))
            candidates.append((str(Path(root) / "Microsoft/Edge/Application/msedge.exe"), "Edge"))
    elif os.uname().sysname == "Darwin":
        candidates.extend(
            [
                ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "Chrome"),
                ("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "Edge"),
            ]
        )
    else:
        for name, label in (("google-chrome", "Chrome"), ("google-chrome-stable", "Chrome"), ("microsoft-edge", "Edge"), ("chromium", "Chromium"), ("chromium-browser", "Chromium")):
            found = shutil.which(name)
            if found:
                candidates.append((found, label))
    for path, label in candidates:
        if path and Path(path).is_file():
            return path, label
    return None


def open_course(url: str) -> dict:
    target = validate_course_url(url)
    browser = find_browser()
    if browser is None:
        return {"status": "failed", "summary": "На компьютере не найдены Chrome или Edge. Свой браузер Ученик не скачивает."}
    executable, label = browser
    profile = data_dir() / "browser-profile"
    profile.mkdir(parents=True, exist_ok=True)
    quiet_popen(
        [
            executable,
            f"--remote-debugging-port={PORT}",
            "--remote-debugging-address=127.0.0.1",
            "--remote-allow-origins=*",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            target,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {
        "status": "completed",
        "summary": f"Открыто окно {label}. Войдите сами и откройте программу курса: пароль Ученик не видит и не сохраняет. Затем нажмите «Прочитать курс».",
        "browser": label,
    }


def read_open_page(port: int = PORT) -> dict:
    try:
        page = _page_list(port)[0]
    except (OSError, IndexError):
        return {"status": "failed", "summary": "Окно курса не открыто. Сначала нажмите «Открыть курс в браузере»."}
    try:
        session = Cdp(page["webSocketDebuggerUrl"])
        snap = session.evaluate(_EXTRACT)
        session.close()
    except (OSError, RuntimeError, ValueError):
        return {"status": "failed", "summary": "Не удалось прочитать открытую страницу."}
    text = str((snap or {}).get("text") or "")
    title = str((snap or {}).get("title") or page.get("title") or "страница")[:180]
    if not text.strip():
        return {"status": "failed", "summary": "На странице не видно текста. Дождитесь загрузки урока."}
    return {"status": "completed", "title": title, "text": text, "url": public_url(str((snap or {}).get("url") or "")) or ""}


def read_course(port: int = PORT) -> dict:
    """Обойти уроки уже открытого окна и скачать материалы тем же входом."""
    try:
        session = _attach(port)
    except (OSError, IndexError, RuntimeError):
        return {"status": "failed", "summary": "Окно курса не открыто. Сначала нажмите «Открыть курс в браузере» и войдите сами."}
    try:
        first = session.evaluate(_EXTRACT)
    except (OSError, RuntimeError, ValueError):
        session.close()
        return {"status": "failed", "summary": "Не удалось прочитать открытую страницу."}
    origin = public_url(str((first or {}).get("url") or ""))
    if not origin:
        session.close()
        return {"status": "failed", "summary": "Открытая страница не похожа на обычный урок."}
    seen: set[str] = set()
    queue = [origin]
    pages: list[dict] = []
    hops = 0
    stopped = ""
    while queue and len(seen) < MAX_LESSONS:
        target = queue.pop(0)
        if target in seen:
            continue
        seen.add(target)
        if hops:
            try:
                session = _goto(session, port, target)
                snap = session.evaluate(_EXTRACT)
            except (OSError, RuntimeError, ValueError, TimeoutError):
                stopped = "Дальше окно браузера перестало отвечать."
                break
        else:
            snap = first
        hops += 1
        if not isinstance(snap, dict):
            break
        actual = public_url(str(snap.get("url") or "")) or target
        plan = classify(actual, snap.get("anchors") or [])
        text = str(snap.get("text") or "").strip()
        if snap.get("locked") and not plan["lessons"] and not plan["next"] and len(text) < 400:
            if not pages:
                session.close()
                return {
                    "status": "failed",
                    "summary": "На экране форма входа. Войдите сами, откройте программу курса и нажмите «Прочитать курс» ещё раз.",
                }
            stopped = "Дальше открылась форма входа, её Ученик не заполняет."
            break
        materials = _take_materials(session, plan["materials"])
        if text or materials:
            pages.append({"title": str(snap.get("title") or "Урок")[:180], "text": text[:200_000], "materials": materials})
        for href in plan["lessons"]:
            if href not in seen and href not in queue:
                queue.append(href)
        if plan["next"] and plan["next"] not in seen and plan["next"] not in queue:
            queue.append(plan["next"])
    session.close()
    if not pages:
        return {"status": "failed", "summary": "В открытом окне не нашлось текста урока. Откройте программу курса после входа и нажмите снова."}
    return {"status": "completed", "pages": pages, "note": stopped}


def classify(page_url: str, anchors: list[dict]) -> dict:
    lessons: list[str] = []
    materials: list[dict] = []
    nxt = None
    seen_lessons: set[str] = set()
    seen_materials: set[str] = set()
    page = public_url(page_url) or page_url
    for anchor in anchors or []:
        if not isinstance(anchor, dict):
            continue
        href = public_url(urljoin(page, str(anchor.get("href") or "")))
        if not href or not same_school(page, href) or _denied(href):
            continue
        text = " ".join(str(anchor.get("text") or "").split())
        if _is_material(href, bool(anchor.get("download"))):
            if href not in seen_materials:
                seen_materials.add(href)
                materials.append({"url": href, "name": material_name(href, text)})
            continue
        if _NEXT.match(text):
            nxt = href
            continue
        if href != page and _is_lesson(href, text) and href not in seen_lessons:
            seen_lessons.add(href)
            lessons.append(href)
    if len(lessons) < 2:
        for href in _cluster(page, anchors):
            if href not in seen_lessons and href != page:
                seen_lessons.add(href)
                lessons.append(href)
    return {"lessons": lessons[:MAX_LESSONS], "materials": materials[:MAX_MATERIALS], "next": nxt}


def same_school(origin: str, candidate: str) -> bool:
    left = _site_key(urlsplit(origin).hostname or "")
    right = _site_key(urlsplit(candidate).hostname or "")
    return bool(left) and left == right


def material_name(url: str, text: str) -> str:
    path_name = unquote(urlsplit(url).path.rstrip("/").split("/")[-1])
    extension = ""
    match = re.search(r"(\.[A-Za-z0-9]{1,8})$", path_name)
    if match and match.group(1).lower() in _MATERIAL_EXT:
        extension = match.group(1).lower()
    cleaned = _safe_name(text)
    if cleaned and not _SKIP_NAME.match(cleaned):
        if extension and not cleaned.lower().endswith(extension):
            return (cleaned + extension)[:120]
        return cleaned[:120]
    if re.fullmatch(r"[A-Fa-f0-9]{16,}", path_name) or len(path_name) > 48:
        return ("material" + extension)[:120]
    fallback = _safe_name(path_name)
    return (fallback or "material")[:120]


def _site_key(hostname: str) -> str:
    host = (hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    labels = [label for label in host.split(".") if label]
    if len(labels) >= 3 and ".".join(labels[-2:]) in _PUBLIC_TWO:
        return ".".join(labels[-3:])
    if len(labels) >= 2:
        return ".".join(labels[-2:])
    return host


def _denied(url: str) -> bool:
    parts = urlsplit(url)
    if _DENY.search(parts.path or ""):
        return True
    query = (parts.query or "").lower()
    return "password=" in query or "passwd=" in query


def _is_material(url: str, download: bool) -> bool:
    if download:
        return True
    path = urlsplit(url).path.lower()
    extension = Path(path).suffix
    return extension in _MATERIAL_EXT or bool(_FILE_HINT.search(path))


def _is_lesson(url: str, text: str) -> bool:
    return bool(_LESSON.search(urlsplit(url).path) or _LESSON.search(text or ""))


def _cluster(page: str, anchors: list[dict]) -> list[str]:
    groups: dict[str, list[str]] = {}
    for anchor in anchors or []:
        if not isinstance(anchor, dict):
            continue
        href = public_url(urljoin(page, str(anchor.get("href") or "")))
        if not href or href == page or not same_school(page, href) or _denied(href):
            continue
        if _is_material(href, bool(anchor.get("download"))):
            continue
        parts = [part for part in urlsplit(href).path.split("/") if part]
        if len(parts) < 2:
            continue
        prefix = "/" + "/".join(parts[:-1])
        groups.setdefault(prefix, [])
        if href not in groups[prefix]:
            groups[prefix].append(href)
    if not groups:
        return []
    best = max(groups.values(), key=len)
    if len(best) < 3:
        return []
    return best


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^\w.Ёё-]+", "_", value or "", flags=re.UNICODE).strip("._")
    return cleaned[:120]


def _page_list(port: int) -> list[dict]:
    pages = json.loads(_http_get_loopback(port, "/json").decode("utf-8"))
    return [item for item in pages if item.get("type") == "page" and item.get("webSocketDebuggerUrl")]


def _http_get_loopback(port: int, path: str) -> bytes:
    """Читать только 127.0.0.1. urllib на macOS спрашивает системные прокси и локальную сеть."""
    if not isinstance(port, int) or not 0 < port < 65536 or not path.startswith("/"):
        raise OSError("devtools")
    sock = socket.create_connection(("127.0.0.1", port), timeout=3)
    try:
        sock.sendall(
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode("ascii")
        )
        data = b""
        while b"\r\n\r\n" not in data and len(data) < 1_000_000:
            piece = sock.recv(65536)
            if not piece:
                break
            data += piece
        head, _, body = data.partition(b"\r\n\r\n")
        length = None
        for line in head.split(b"\r\n")[1:]:
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":", 1)[1].strip() or b"0")
        if length is not None:
            while len(body) < length:
                piece = sock.recv(65536)
                if not piece:
                    break
                body += piece
    finally:
        sock.close()
    status = head.split(b"\r\n", 1)[0]
    if b" 200 " not in status or not body:
        raise OSError("devtools")
    return body


def _attach(port: int) -> Cdp:
    pages = _page_list(port)
    usable = [page for page in pages if not str(page.get("url") or "").startswith(("chrome://", "devtools://", "chrome-untrusted://"))]
    chosen = usable or pages
    http_pages = [page for page in chosen if str(page.get("url") or "").startswith("http")]
    if not (http_pages or chosen):
        raise IndexError("no page")
    return Cdp((http_pages or chosen)[0]["webSocketDebuggerUrl"])


def _goto(session: Cdp, port: int, url: str) -> Cdp:
    try:
        session.call("Page.navigate", {"url": url}, timeout=15)
    except (OSError, RuntimeError, TimeoutError):
        session.close()
        session = _attach(port)
        session.call("Page.navigate", {"url": url}, timeout=15)
    deadline = time.time() + 20
    while time.time() < deadline:
        time.sleep(0.35)
        try:
            state = session.evaluate("document.readyState")
            if state == "complete":
                time.sleep(0.25)
                return session
        except (OSError, RuntimeError, ValueError):
            try:
                session.close()
            except OSError:
                pass
            session = _attach(port)
    raise TimeoutError("page")


def _take_materials(session: Cdp, links: list[dict]) -> list[dict]:
    saved = []
    for link in links:
        if len(saved) >= MAX_MATERIALS:
            break
        try:
            got = _download(session, link["url"])
        except (OSError, RuntimeError, ValueError, TimeoutError):
            continue
        if not got:
            continue
        saved.append({"name": link["name"], "data": got["data"], "text": got.get("text")})
    return saved


def _download(session: Cdp, url: str) -> dict | None:
    expression = (
        "(() => { const url = %s; const maxBytes = %d; return (async () => {"
        " try {"
        "  const response = await fetch(url, {credentials: 'include'});"
        "  if (!response.ok) return {ok: false};"
        "  const buf = await response.arrayBuffer();"
        "  if (!buf.byteLength || buf.byteLength > maxBytes) return {ok: false};"
        "  const bytes = new Uint8Array(buf);"
        "  const parts = [];"
        "  for (let i = 0; i < bytes.length; i += 32768) {"
        "    let binary = '';"
        "    const slice = bytes.subarray(i, i + 32768);"
        "    for (let j = 0; j < slice.length; j++) binary += String.fromCharCode(slice[j]);"
        "    parts.push(btoa(binary));"
        "  }"
        "  return {ok: true, parts, type: (response.headers.get('content-type') || '').split(';')[0], size: buf.byteLength};"
        " } catch (error) { return {ok: false}; }"
        "})(); })()"
    ) % (json.dumps(url), MAX_MATERIAL_BYTES)
    value = session.evaluate(expression, await_promise=True, timeout=60)
    if not isinstance(value, dict) or not value.get("ok"):
        return None
    try:
        data = b"".join(base64.b64decode(part) for part in value.get("parts") or [])
    except (ValueError, TypeError):
        return None
    if not data or len(data) > MAX_MATERIAL_BYTES:
        return None
    content_type = str(value.get("type") or "")
    text = None
    if content_type in _TEXT_TYPES or Path(urlsplit(url).path).suffix.lower() in {".txt", ".md", ".markdown", ".csv"}:
        try:
            text = data.decode("utf-8")
        except UnicodeError:
            text = None
    return {"data": data, "text": text}


class Cdp:
    def __init__(self, ws_url: str):
        parts = urlsplit(ws_url)
        self.sock = socket.create_connection((parts.hostname, parts.port or 80), timeout=10)
        self.sock.settimeout(10)
        self._id = 0
        key = base64.b64encode(os.urandom(16)).decode()
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {parts.hostname}:{parts.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode())
        header = b""
        while b"\r\n\r\n" not in header:
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            header += chunk
        if b" 101 " not in header.split(b"\r\n", 1)[0]:
            raise RuntimeError("devtools")

    def evaluate(self, expression: str, await_promise: bool = False, timeout: int = 20):
        message = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": await_promise},
            timeout=timeout,
        )
        result = message.get("result") or {}
        if result.get("exceptionDetails"):
            raise RuntimeError("page")
        return (result.get("result") or {}).get("value")

    def call(self, method: str, params: dict | None = None, timeout: int = 20) -> dict:
        self._id += 1
        ident = self._id
        payload = json.dumps({"id": ident, "method": method, "params": params or {}}).encode()
        self.sock.settimeout(timeout)
        self.sock.sendall(_frame(payload))
        deadline = time.time() + timeout
        while time.time() < deadline:
            message = json.loads(self._read_message())
            if message.get("id") == ident:
                if message.get("error"):
                    raise RuntimeError("devtools")
                return message
        raise TimeoutError(method)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _read_message(self) -> str:
        chunks: list[bytes] = []
        while True:
            head = _recv_exact(self.sock, 2)
            fin = head[0] & 0x80
            opcode = head[0] & 0x0F
            length = head[1] & 0x7F
            if length == 126:
                length = int.from_bytes(_recv_exact(self.sock, 2), "big")
            elif length == 127:
                length = int.from_bytes(_recv_exact(self.sock, 8), "big")
            data = _recv_exact(self.sock, length) if length else b""
            if opcode == 8:
                raise OSError("devtools closed")
            if opcode == 9:
                self.sock.sendall(_frame(data, opcode=0xA))
                continue
            if opcode in {1, 2}:
                chunks = [data]
            elif opcode == 0:
                chunks.append(data)
            else:
                continue
            if fin:
                return b"".join(chunks).decode("utf-8", "replace")


def _frame(payload: bytes, opcode: int = 0x1) -> bytes:
    mask = os.urandom(4)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    length = len(payload)
    header = bytearray([0x80 | opcode])
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(length.to_bytes(2, "big"))
    else:
        header.append(0x80 | 127)
        header.extend(length.to_bytes(8, "big"))
    return bytes(header) + mask + masked


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    chunks = []
    got = 0
    while got < count:
        piece = sock.recv(count - got)
        if not piece:
            break
        chunks.append(piece)
        got += len(piece)
    if got < count:
        raise OSError("devtools closed")
    return b"".join(chunks)
