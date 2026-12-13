#!/usr/bin/env python3
"""Create WeChat Official Account (公众号) drafts from Markdown.

The official draft/add API is used. Publishing is intentionally not automated:
WeChat restricts freepublish/submit to verified accounts, and publishing is
irreversible, so finish the publish step in the MP admin console.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html as html_lib
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    sys.stderr.write(
        "PyYAML is required. Install it with: python -m pip install --user PyYAML\n"
    )
    raise SystemExit(2)

try:
    from PIL import Image, UnidentifiedImageError
except ImportError:
    sys.stderr.write(
        "Pillow is required. Install it with: python -m pip install --user Pillow\n"
    )
    raise SystemExit(2)


for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


USER_AGENT = "blog-craft/1.0 (+wechat-mp-publish)"
DEFAULT_API_BASE = "https://api.weixin.qq.com"
CONFIG_NAME = "wechat.json"
MAX_TITLE = 32
MAX_AUTHOR = 16
MAX_DIGEST = 120
MAX_CONTENT_CHARS = 19_900
MAX_CONTENT_BYTES = 1_000_000
MAX_INLINE_IMAGE_BYTES = 1_000_000
MAX_COVER_IMAGE_BYTES = 10_000_000
MAX_DOWNLOAD_BYTES = 20_000_000
IMG_RE = re.compile(r'<img\b[^>]*?\bsrc=(["\'])(.*?)\1', re.IGNORECASE | re.DOTALL)
FIRST_H1_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.MULTILINE)

TAG_STYLES = {
    "p": "margin:0 0 16px;letter-spacing:0.4px;",
    "h1": "margin:32px 0 16px;font-size:24px;font-weight:700;line-height:1.4;color:#111;",
    "h2": "margin:28px 0 14px;font-size:21px;font-weight:700;line-height:1.4;color:#111;",
    "h3": "margin:24px 0 12px;font-size:18px;font-weight:700;line-height:1.5;color:#222;",
    "h4": "margin:20px 0 10px;font-size:17px;font-weight:700;line-height:1.5;color:#222;",
    "h5": "margin:18px 0 10px;font-size:16px;font-weight:700;color:#222;",
    "h6": "margin:18px 0 10px;font-size:15px;font-weight:700;color:#555;",
    "blockquote": "margin:20px 0;padding:12px 16px;border-left:4px solid #07c160;background:#f7f7f7;color:#555;",
    "ul": "margin:0 0 16px;padding-left:24px;",
    "ol": "margin:0 0 16px;padding-left:24px;",
    "li": "margin:6px 0;",
    "pre": "margin:20px 0;padding:16px;background:#f6f8fa;border-radius:8px;overflow-x:auto;font-size:13px;line-height:1.6;white-space:pre-wrap;word-break:break-all;",
    "code": "font-family:Consolas,Monaco,monospace;font-size:13px;background:#f2f3f5;padding:2px 5px;border-radius:3px;",
    "table": "width:100%;border-collapse:collapse;margin:20px 0;font-size:14px;",
    "th": "border:1px solid #e5e6eb;padding:8px;background:#f7f8fa;font-weight:600;text-align:left;",
    "td": "border:1px solid #e5e6eb;padding:8px;",
    "img": "max-width:100%;height:auto;display:block;margin:20px auto;border-radius:6px;",
    "a": "color:#576b95;text-decoration:none;border-bottom:1px solid #576b95;",
    "hr": "border:none;border-top:1px solid #e5e6eb;margin:28px 0;",
}
CODE_BLOCK_STYLE = (
    "font-family:Consolas,Monaco,monospace;font-size:13px;background:transparent;"
    "padding:0;border-radius:0;white-space:pre-wrap;word-break:break-all;"
)
WRAPPER_STYLE = "font-size:16px;line-height:1.75;color:#333;word-break:break-word;"

ERROR_HINTS = {
    40001: "AppSecret 无效或已刷新；检查 WECHAT_MP_SECRET。",
    40013: "AppID 无效；检查 WECHAT_MP_APPID。",
    40164: "调用 IP 不在公众号 IP 白名单中；到公众平台 -> 开发 -> 基本配置添加出口 IP。",
    45009: "接口调用次数超限；稍后再试。",
    48001: "该账号没有此接口权限；draft/add 需要已认证的公众号或服务号。",
    40007: "thumb_media_id 无效；请提供有效的永久图片素材 ID。",
}


class WeChatError(RuntimeError):
    def __init__(self, errcode: int | None, message: str, status: int = 1) -> None:
        super().__init__(message)
        self.errcode = errcode
        self.status = status


@dataclass
class Post:
    path: Path
    title: str
    body: str
    summary: str | None = None
    author: str | None = None
    cover: str | None = None
    source_url: str | None = None
    thumb_media_id: str | None = None
    need_open_comment: int = 0
    only_fans_can_comment: int = 0
    slug: str | None = None
    tags: list[str] = field(default_factory=list)
    platform: dict[str, Any] = field(default_factory=dict)


def eprint(*args: Any) -> None:
    print(*args, file=sys.stderr)


def json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            raw = "".join(lines[1:i])
            body = "".join(lines[i + 1 :])
            try:
                meta = yaml.safe_load(raw) or {}
            except yaml.YAMLError as exc:
                raise WeChatError(None, f"Invalid YAML frontmatter: {exc}", 2) from exc
            if not isinstance(meta, dict):
                raise WeChatError(None, "YAML frontmatter must be a mapping", 2)
            return meta, body.lstrip("\r\n")
    raise WeChatError(None, "Unclosed YAML frontmatter: add a closing --- line", 2)


def normalize_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,，;；]", value) if item.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value).strip()]


def normalize_title(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip()


def title_key(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


def slugify(value: str) -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", value.strip().lower())
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    if not slug:
        slug = "post-" + hashlib.sha1(value.encode("utf-8")).hexdigest()[:8]
    return slug[:80]


def parse_post(path: Path) -> Post:
    if not path.is_file():
        raise WeChatError(None, f"Post file not found: {path}", 2)
    text = path.read_text(encoding="utf-8")
    meta, body = split_frontmatter(text)
    platforms = meta.get("platforms") or {}
    if not isinstance(platforms, dict):
        platforms = {}
    platform = platforms.get("wechat") or {}
    if not isinstance(platform, dict):
        platform = {}

    meta_title = normalize_title(platform.get("title") or meta.get("title") or "")
    first_h1 = FIRST_H1_RE.search(body)
    inferred = normalize_title(first_h1.group(1)) if first_h1 else path.stem
    title = meta_title or inferred
    if first_h1 and (not meta_title or title_key(inferred) == title_key(meta_title)):
        body = body[: first_h1.start()] + body[first_h1.end() :]
        body = body.lstrip("\r\n")

    def first(*values: Any) -> Any:
        for value in values:
            if value not in (None, ""):
                return value
        return None

    return Post(
        path=path.resolve(),
        title=title,
        body=body,
        summary=str(first(platform.get("digest"), meta.get("summary"), meta.get("digest")) or ""),
        author=str(first(platform.get("author"), meta.get("author")) or ""),
        cover=str(first(platform.get("cover"), meta.get("cover")) or ""),
        source_url=str(
            first(platform.get("source_url"), meta.get("canonical"), meta.get("source_url"))
            or ""
        ),
        thumb_media_id=str(
            first(platform.get("thumb_media_id"), meta.get("thumb_media_id")) or ""
        ),
        need_open_comment=int(platform.get("need_open_comment", 0) or 0),
        only_fans_can_comment=int(platform.get("only_fans_can_comment", 0) or 0),
        slug=str(meta.get("slug") or "") or None,
        tags=normalize_list(meta.get("tags")),
        platform=platform,
    )


def candidate_config_paths() -> list[Path]:
    home = Path.home()
    return [
        Path.cwd() / ".blog-craft" / CONFIG_NAME,
        home / ".config" / "blog-craft" / CONFIG_NAME,
        home / ".blog-craft" / CONFIG_NAME,
    ]


def find_config_file(explicit: str | None) -> Path | None:
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise WeChatError(None, f"Config file not found: {path}", 2)
        return path
    for path in candidate_config_paths():
        if path.is_file():
            return path
    return None


def load_config(args: argparse.Namespace) -> dict[str, Any]:
    config: dict[str, Any] = {}
    config_path = find_config_file(args.config)
    if config_path:
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise WeChatError(None, f"Invalid JSON in {config_path}: {exc}", 2) from exc
        if not isinstance(loaded, dict):
            raise WeChatError(None, f"Config must be a JSON object: {config_path}", 2)
        config = loaded

    def pick(arg_value: Any, env_name: str, key: str) -> Any:
        if arg_value not in (None, ""):
            return arg_value
        env_value = os.environ.get(env_name)
        if env_value:
            return env_value
        return config.get(key)

    return {
        "appid": str(pick(args.appid, "WECHAT_MP_APPID", "appid") or ""),
        "secret": str(pick(args.secret, "WECHAT_MP_SECRET", "secret") or ""),
        "author": str(pick(args.author, "WECHAT_MP_AUTHOR", "author") or ""),
        "cover_media_id": str(
            pick(args.cover_media_id, "WECHAT_MP_COVER_MEDIA_ID", "cover_media_id") or ""
        ),
        "api_base": str(
            pick(args.api_base, "WECHAT_MP_API_BASE", "api_base") or DEFAULT_API_BASE
        ).rstrip("/"),
        "timeout": float(args.timeout or config.get("timeout") or 30),
        "cache_dir": config.get("cache_dir"),
        "config_path": str(config_path) if config_path else None,
    }


def require_credentials(config: dict[str, Any]) -> None:
    if not config.get("appid") or not config.get("secret"):
        raise WeChatError(
            None,
            "Missing WeChat credentials. Set WECHAT_MP_APPID and WECHAT_MP_SECRET.",
            2,
        )


def mask(value: str) -> str:
    if not value:
        return "(not set)"
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


def cache_dir(config: dict[str, Any]) -> Path:
    if config.get("cache_dir"):
        return Path(str(config["cache_dir"])).expanduser()
    return Path.cwd() / ".blog-craft" / "cache"


def request_json(
    url: str,
    *,
    method: str = "GET",
    payload: Any = None,
    timeout: float = 30,
) -> dict[str, Any]:
    data = None
    headers = {"User-Agent": USER_AGENT}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
    except urllib.error.URLError as exc:
        raise WeChatError(None, f"Cannot reach the WeChat API: {exc.reason}") from exc
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WeChatError(None, f"Invalid JSON from WeChat: {raw[:200]!r}") from exc
    errcode_raw = result.get("errcode")
    errcode = int(errcode_raw) if errcode_raw is not None else 0
    if errcode != 0:
        message = str(result.get("errmsg") or "unknown error")
        hint = ERROR_HINTS.get(errcode)
        if hint:
            message = f"{message} ({hint})"
        raise WeChatError(errcode, message, 3)
    return result


def multipart_bytes(field: str, path: Path) -> tuple[bytes, str]:
    boundary = "----blogcraft" + uuid.uuid4().hex
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    chunks = [
        f"--{boundary}\r\n".encode("ascii"),
        (
            f'Content-Disposition: form-data; name="{field}"; '
            f'filename="{path.name}"\r\n'
        ).encode("utf-8"),
        f"Content-Type: {mime}\r\n\r\n".encode("ascii"),
        path.read_bytes(),
        f"\r\n--{boundary}--\r\n".encode("ascii"),
    ]
    return b"".join(chunks), boundary


def post_multipart(url: str, path: Path, *, timeout: float = 60) -> dict[str, Any]:
    body, boundary = multipart_bytes("media", path)
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
    except urllib.error.URLError as exc:
        raise WeChatError(None, f"Cannot reach the WeChat API: {exc.reason}") from exc
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WeChatError(None, f"Invalid JSON from WeChat: {raw[:200]!r}") from exc
    errcode = int(result.get("errcode") or 0)
    if errcode != 0:
        message = str(result.get("errmsg") or "unknown error")
        hint = ERROR_HINTS.get(errcode)
        if hint:
            message = f"{message} ({hint})"
        raise WeChatError(errcode, message, 3)
    return result


def get_access_token(config: dict[str, Any], *, force: bool = False) -> str:
    cache_file = cache_dir(config) / "wechat-token.json"
    key = f"{config['appid']}|{config['api_base']}"
    cache: dict[str, Any] = {}
    if cache_file.is_file() and not force:
        try:
            loaded = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cache = loaded
        except (OSError, json.JSONDecodeError):
            cache = {}
        entry = cache.get(key)
        if isinstance(entry, dict) and entry.get("access_token"):
            if float(entry.get("expires_at") or 0) > time.time() + 300:
                return str(entry["access_token"])

    query = urllib.parse.urlencode(
        {
            "grant_type": "client_credential",
            "appid": config["appid"],
            "secret": config["secret"],
        }
    )
    result = request_json(
        f"{config['api_base']}/cgi-bin/token?{query}", timeout=config["timeout"]
    )
    token = result.get("access_token")
    if not token:
        raise WeChatError(None, f"No access_token in response: {result!r}", 3)
    expires_in = int(result.get("expires_in") or 7200)
    cache[key] = {
        "access_token": str(token),
        "expires_at": time.time() + max(0, expires_in - 300),
        "saved_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(cache_file)
    return str(token)


def node_binary() -> str:
    node = shutil.which("node")
    if not node:
        raise WeChatError(
            None,
            "Node.js is required for the Markdown renderer. Install Node.js and retry.",
            2,
        )
    return node


def markdown_to_html(body: str, work_dir: Path) -> str:
    converter = Path(__file__).resolve().parent / "md2html.cjs"
    if not converter.is_file():
        raise WeChatError(None, f"Markdown converter missing: {converter}", 2)
    work_dir.mkdir(parents=True, exist_ok=True)
    body_file = work_dir / "body.md"
    body_file.write_text(body, encoding="utf-8")
    proc = subprocess.run(
        [node_binary(), str(converter), str(body_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if proc.returncode != 0:
        raise WeChatError(
            None,
            f"Markdown conversion failed: {proc.stderr.strip() or proc.stdout.strip()}",
        )
    return proc.stdout


def add_tag_style(html: str, tag: str) -> str:
    style = TAG_STYLES[tag]
    pattern = re.compile(rf"<{tag}(\s[^>]*)?>", re.IGNORECASE)

    def repl(match: re.Match[str]) -> str:
        attrs = match.group(1) or ""
        if re.search(r"\bstyle\s*=", attrs, re.IGNORECASE):
            return match.group(0)
        return f'<{tag} style="{style}"{attrs}>'

    return pattern.sub(repl, html)


def style_wechat_html(html: str) -> str:
    html = re.sub(
        r"<pre><code(\s[^>]*)?>",
        lambda m: f'<pre><code style="{CODE_BLOCK_STYLE}"{m.group(1) or ""}>',
        html,
        flags=re.IGNORECASE,
    )
    for tag in TAG_STYLES:
        html = add_tag_style(html, tag)
    return f'<section style="{WRAPPER_STYLE}">{html}</section>'


def local_image_path(src: str, base_dir: Path) -> Path | None:
    value = src.strip()
    if not value or value.startswith("#") or value.startswith("//"):
        return None
    if value.startswith("data:"):
        return None
    if re.match(r"^[A-Za-z]:[\\/]", value):
        return Path(value).resolve()
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme in ("http", "https"):
        return None
    if parsed.scheme == "file":
        value = urllib.request.url2pathname(parsed.path)
    value = urllib.parse.unquote(value)
    path = Path(value)
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def download_image(src: str, timeout: float) -> tuple[bytes, str]:
    parsed = urllib.parse.urlparse(src)
    headers = {"User-Agent": USER_AGENT}
    if parsed.scheme and parsed.netloc:
        headers["Referer"] = f"{parsed.scheme}://{parsed.netloc}/"
    request = urllib.request.Request(src, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
    except urllib.error.URLError as exc:
        raise WeChatError(None, f"Cannot download image {src}: {exc.reason}") from exc
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise WeChatError(None, f"Image is larger than {MAX_DOWNLOAD_BYTES} bytes: {src}")
    suffix = Path(parsed.path).suffix or ".img"
    return data, suffix


def flatten(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        background = Image.new("RGB", img.size, (255, 255, 255))
        rgba = img.convert("RGBA")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img.convert("RGB")


def encode_image(img: Image.Image, fmt: str, quality: int | None = None) -> bytes:
    buffer = io.BytesIO()
    if fmt == "JPEG":
        flatten(img).save(buffer, format="JPEG", quality=quality or 85, optimize=True)
    else:
        img.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def prepare_image(
    src: str,
    base_dir: Path,
    work_dir: Path,
    *,
    max_bytes: int,
    timeout: float,
    kind: str,
) -> tuple[Path, bytes]:
    work_dir.mkdir(parents=True, exist_ok=True)
    if src.startswith("data:"):
        raise WeChatError(
            None,
            "data: image URIs are not supported. Save the image as a file or use a URL.",
        )
    local = local_image_path(src, base_dir)
    if local is not None:
        if not local.is_file():
            raise WeChatError(None, f"Image not found: {local}")
        raw = local.read_bytes()
        suffix = local.suffix
        original_name = local.name
    else:
        raw, suffix = download_image(src, timeout)
        original_name = Path(urllib.parse.urlparse(src).path).name or "image"

    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise WeChatError(None, f"Cannot decode image {src}: {exc}") from exc

    fmt = (img.format or "").upper()
    has_alpha = img.mode in ("RGBA", "LA") or (
        img.mode == "P" and "transparency" in img.info
    )
    if max(img.size) > 2400:
        scale = 2400 / max(img.size)
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))

    if fmt in ("JPEG", "PNG") and len(raw) <= max_bytes and (fmt == "PNG" or not has_alpha):
        if img.format in ("PNG", "JPEG"):
            digest = hashlib.sha256(raw).hexdigest()[:16]
            out = work_dir / f"{digest}{'.png' if fmt == 'PNG' else '.jpg'}"
            out.write_bytes(raw)
            return out, raw

    candidates: list[tuple[str, bytes]] = []
    if has_alpha:
        candidates.append(("PNG", encode_image(img, "PNG")))
    for quality in (85, 75, 65, 55, 45):
        candidates.append(("JPEG", encode_image(img, "JPEG", quality)))
    for out_fmt, data in candidates:
        if len(data) <= max_bytes:
            digest = hashlib.sha256(data).hexdigest()[:16]
            out = work_dir / f"{digest}{'.png' if out_fmt == 'PNG' else '.jpg'}"
            out.write_bytes(data)
            return out, data

    if kind == "cover":
        raise WeChatError(
            None,
            f"Cover image is still larger than {max_bytes} bytes after compression: {original_name}",
        )
    raise WeChatError(
        None,
        f"Image is still larger than {max_bytes} bytes after compression: {original_name}",
    )


def image_srcs(html: str) -> list[str]:
    return [match.group(2) for match in IMG_RE.finditer(html)]


def upload_inline_images(
    html: str,
    post: Post,
    config: dict[str, Any],
    token: str,
    work_dir: Path,
    allow_missing: bool,
) -> tuple[str, int, list[str]]:
    uploaded = 0
    warnings: list[str] = []
    seen: set[str] = set()
    for src in image_srcs(html):
        if src in seen:
            continue
        seen.add(src)
        if src.startswith("https://mmbiz.qpic.cn/") or src.startswith("http://mmbiz.qpic.cn/"):
            continue
        try:
            image_path, data = prepare_image(
                html_lib.unescape(src),
                post.path.parent,
                work_dir / "images",
                max_bytes=MAX_INLINE_IMAGE_BYTES,
                timeout=config["timeout"],
                kind="inline",
            )
            result = post_multipart(
                f"{config['api_base']}/cgi-bin/media/uploadimg?access_token={urllib.parse.quote(token)}",
                image_path,
                timeout=max(60, config["timeout"]),
            )
            url = result.get("url")
            if not url:
                raise WeChatError(None, f"uploadimg returned no url for {src}")
            html = html.replace(src, str(url))
            uploaded += 1
        except WeChatError as exc:
            if not allow_missing:
                raise
            warnings.append(f"image skipped: {src}: {exc}")
            eprint(f"warning: {warnings[-1]}")
    return html, uploaded, warnings


def upload_cover(
    src: str,
    post: Post,
    config: dict[str, Any],
    token: str,
    work_dir: Path,
) -> str:
    if post.thumb_media_id:
        return post.thumb_media_id
    if config.get("cover_media_id"):
        return str(config["cover_media_id"])
    if not src:
        raise WeChatError(
            None,
            "A cover image is required. Add cover: ./cover.png to the frontmatter, "
            "set WECHAT_MP_COVER_MEDIA_ID, or include an image in the post.",
            2,
        )
    image_path, data = prepare_image(
        src,
        post.path.parent,
        work_dir / "cover",
        max_bytes=MAX_COVER_IMAGE_BYTES,
        timeout=config["timeout"],
        kind="cover",
    )
    digest = hashlib.sha256(data).hexdigest()
    cache_file = cache_dir(config) / "wechat-covers.json"
    cache: dict[str, Any] = {}
    if cache_file.is_file():
        try:
            loaded = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cache = loaded
        except (OSError, json.JSONDecodeError):
            cache = {}
    cache_key = f"{config['appid']}|{digest}"
    cached = cache.get(cache_key)
    if isinstance(cached, dict) and cached.get("media_id"):
        return str(cached["media_id"])

    result = post_multipart(
        f"{config['api_base']}/cgi-bin/material/add_material"
        f"?access_token={urllib.parse.quote(token)}&type=image",
        image_path,
        timeout=max(60, config["timeout"]),
    )
    media_id = result.get("media_id")
    if not media_id:
        raise WeChatError(None, f"add_material returned no media_id: {result!r}")
    cache[cache_key] = {
        "media_id": str(media_id),
        "url": str(result.get("url") or ""),
        "uploaded_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(cache_file)
    return str(media_id)


def validate_payload(payload: dict[str, Any]) -> list[str]:
    article = payload["articles"][0]
    warnings: list[str] = []
    title = article.get("title") or ""
    if len(title) > MAX_TITLE:
        raise WeChatError(
            None,
            f"Title is {len(title)} characters; WeChat allows at most {MAX_TITLE}. "
            "Set platforms.wechat.title to a shorter title.",
            2,
        )
    author = article.get("author") or ""
    if len(author) > MAX_AUTHOR:
        raise WeChatError(
            None,
            f"Author is {len(author)} characters; WeChat allows at most {MAX_AUTHOR}.",
            2,
        )
    digest = article.get("digest") or ""
    if len(digest) > MAX_DIGEST:
        article["digest"] = digest[:MAX_DIGEST]
        warnings.append(
            f"digest truncated from {len(digest)} to {MAX_DIGEST} characters"
        )
    content = article.get("content") or ""
    if len(content) > MAX_CONTENT_CHARS:
        raise WeChatError(
            None,
            f"Content is {len(content)} characters; WeChat allows fewer than "
            f"{MAX_CONTENT_CHARS + 100}. Split the post or trim it.",
            2,
        )
    if len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
        raise WeChatError(
            None,
            "Content is larger than 1 MB after rendering; WeChat rejects it.",
            2,
        )
    source = article.get("content_source_url") or ""
    if len(source.encode("utf-8")) > 1024:
        raise WeChatError(None, "content_source_url is larger than 1 KB.", 2)
    if not article.get("thumb_media_id"):
        raise WeChatError(None, "thumb_media_id is required for a news draft.", 2)
    return warnings


def build_payload(
    post: Post,
    config: dict[str, Any],
    html: str,
    thumb_media_id: str,
) -> dict[str, Any]:
    article: dict[str, Any] = {
        "article_type": "news",
        "title": post.title,
        "content": html,
        "thumb_media_id": thumb_media_id,
        "need_open_comment": 1 if post.need_open_comment else 0,
        "only_fans_can_comment": 1 if post.only_fans_can_comment else 0,
    }
    author = post.author or config.get("author") or ""
    if author:
        article["author"] = author
    if post.summary:
        article["digest"] = post.summary
    if post.source_url:
        article["content_source_url"] = post.source_url
    return {"articles": [article]}


def output_dir_for(post: Post, out: str | None) -> Path:
    if out:
        return Path(out).expanduser().resolve()
    slug = post.slug or slugify(post.title)
    return (Path.cwd() / ".blog-craft" / "out" / slug).resolve()


def render_post(
    post: Post,
    config: dict[str, Any],
    out_dir: Path,
    *,
    preview: bool = False,
) -> tuple[str, dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_html = markdown_to_html(post.body, out_dir)
    html = style_wechat_html(raw_html)
    if preview:
        def repl(match: re.Match[str]) -> str:
            quote, src = match.group(1), match.group(2)
            local = local_image_path(src, post.path.parent)
            if local is None:
                return match.group(0)
            return f'src={quote}{local.as_uri()}{quote}'

        html = re.sub(r'src=(["\'])(.*?)\1', repl, html, flags=re.IGNORECASE)
    (out_dir / "wechat.html").write_text(html, encoding="utf-8")
    (out_dir / "body.md").write_text(post.body, encoding="utf-8")
    meta = {
        "title": post.title,
        "author": post.author or config.get("author") or "",
        "digest": post.summary or "",
        "source_url": post.source_url or "",
        "slug": post.slug or slugify(post.title),
        "source": str(post.path),
        "html_file": str(out_dir / "wechat.html"),
        "body_file": str(out_dir / "body.md"),
        "content_chars": len(html),
        "content_bytes": len(html.encode("utf-8")),
        "images": len(image_srcs(html)),
        "cover": post.cover or "",
        "warnings": [] if not any(local_image_path(s, post.path.parent) for s in image_srcs(html)) else [
            "local images will be uploaded only in the draft command"
        ],
    }
    (out_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return html, meta


def save_draft_html(out_dir: Path, html: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "wechat.html"
    path.write_text(html, encoding="utf-8")
    return path


def save_draft_metadata(
    out_dir: Path,
    post: Post,
    payload: dict[str, Any],
    warnings: list[str],
    *,
    media_id: str | None = None,
    uploaded: int = 0,
) -> Path:
    article = payload["articles"][0]
    meta = {
        "title": article.get("title") or post.title,
        "author": article.get("author") or "",
        "digest": article.get("digest") or "",
        "source_url": article.get("content_source_url") or "",
        "slug": post.slug or slugify(post.title),
        "source": str(post.path),
        "html_file": str(out_dir / "wechat.html"),
        "content_chars": len(article.get("content") or ""),
        "content_bytes": len((article.get("content") or "").encode("utf-8")),
        "images_uploaded": uploaded,
        "media_id": media_id,
        "thumb_media_id": article.get("thumb_media_id") or "",
        "warnings": warnings,
    }
    path = out_dir / "metadata.json"
    path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def cmd_doctor(args: argparse.Namespace) -> int:
    config = load_config(args)
    require_credentials(config)
    token = get_access_token(config)
    count = request_json(
        f"{config['api_base']}/cgi-bin/draft/count?access_token={urllib.parse.quote(token)}",
        timeout=config["timeout"],
    )
    payload = {
        "ok": True,
        "config_path": config.get("config_path"),
        "api_base": config["api_base"],
        "appid": mask(config["appid"]),
        "draft_count": count.get("total_count", count.get("count", 0)),
        "publishing": "manual",
        "note": "The draft/create API works. Publish manually in the MP admin console.",
    }
    if args.json:
        print(json_dump(payload))
    else:
        print(f"Config:      {config.get('config_path') or 'env / CLI flags'}")
        print(f"API base:    {config['api_base']}")
        print(f"AppID:       {mask(config['appid'])}")
        print(f"Drafts:      {payload['draft_count']}")
        print("Connection OK. Publishing is manual (draft only).")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    config = load_config(args)
    post = parse_post(Path(args.file))
    out_dir = output_dir_for(post, args.out)
    _, meta = render_post(post, config, out_dir, preview=args.preview)
    if args.json:
        print(json_dump({"ok": True, **meta}))
    else:
        print(f"Rendered:    {meta['html_file']}")
        print(f"Body:        {meta['body_file']}")
        print(f"Title:       {post.title} ({len(post.title)}/{MAX_TITLE} chars)")
        print(f"Content:     {meta['content_chars']} chars, {meta['content_bytes']} bytes")
        print(f"Images:      {meta['images']}")
        if args.preview:
            print("Preview:     local images rewritten to file:// URIs")
    return 0


def cmd_draft(args: argparse.Namespace) -> int:
    config = load_config(args)
    post = parse_post(Path(args.file))
    out_dir = output_dir_for(post, args.out)

    if args.dry_run:
        raw_html = markdown_to_html(post.body, out_dir)
        html = style_wechat_html(raw_html)
        payload = {
            "articles": [
                {
                    "article_type": "news",
                    "title": post.title,
                    "author": post.author or config.get("author") or "",
                    "digest": post.summary,
                    "content": html,
                    "content_source_url": post.source_url or None,
                    "thumb_media_id": post.thumb_media_id
                    or config.get("cover_media_id")
                    or "<uploaded cover media_id>",
                    "need_open_comment": 1 if post.need_open_comment else 0,
                    "only_fans_can_comment": 1 if post.only_fans_can_comment else 0,
                }
            ]
        }
        warnings = validate_payload(payload)
        save_draft_html(out_dir, html)
        save_draft_metadata(out_dir, post, payload, warnings)
        if args.json:
            print(
                json_dump(
                    {
                        "ok": True,
                        "dry_run": True,
                        "title": post.title,
                        "title_chars": len(post.title),
                        "content_chars": len(html),
                        "content_bytes": len(html.encode("utf-8")),
                        "images": len(image_srcs(html)),
                        "warnings": warnings,
                        "payload_preview": payload,
                    }
                )
            )
        else:
            print(f"Title:       {post.title} ({len(post.title)}/{MAX_TITLE} chars)")
            print(f"Content:     {len(html)} chars, {len(html.encode('utf-8'))} bytes")
            print(f"Images:      {len(image_srcs(html))} (not uploaded in dry-run)")
            print(f"Cover:       {post.cover or '(none; first image will be used)'}")
            for warning in warnings:
                print(f"warning: {warning}")
            print(f"Output:      {out_dir}")
        return 0

    require_credentials(config)
    token = get_access_token(config)
    raw_html = markdown_to_html(post.body, out_dir)
    html = style_wechat_html(raw_html)
    original_srcs = image_srcs(html)
    html, uploaded, warnings = upload_inline_images(
        html,
        post,
        config,
        token,
        out_dir,
        args.allow_missing_images,
    )
    cover_src = post.cover
    if not cover_src and not post.thumb_media_id and not config.get("cover_media_id"):
        cover_src = original_srcs[0] if original_srcs else ""
    thumb_media_id = upload_cover(cover_src, post, config, token, out_dir)
    payload = build_payload(post, config, html, thumb_media_id)
    warnings.extend(validate_payload(payload))
    save_draft_html(out_dir, html)
    result = request_json(
        f"{config['api_base']}/cgi-bin/draft/add?access_token={urllib.parse.quote(token)}",
        method="POST",
        payload=payload,
        timeout=max(60, config["timeout"]),
    )
    media_id = result.get("media_id")
    if not media_id:
        raise WeChatError(None, f"draft/add returned no media_id: {result!r}")
    save_draft_metadata(
        out_dir, post, payload, warnings, media_id=str(media_id), uploaded=uploaded
    )
    (out_dir / "draft-result.json").write_text(
        json.dumps(
            {
                "media_id": str(media_id),
                "title": post.title,
                "images_uploaded": uploaded,
                "thumb_media_id": thumb_media_id,
                "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    payload_out = {
        "ok": True,
        "action": "draft",
        "media_id": str(media_id),
        "title": post.title,
        "images_uploaded": uploaded,
        "thumb_media_id": thumb_media_id,
        "html_file": str(out_dir / "wechat.html"),
        "metadata_file": str(out_dir / "metadata.json"),
        "warnings": warnings,
        "next_step": "Open 公众平台 -> 草稿箱, preview, and publish manually.",
    }
    if args.json:
        print(json_dump(payload_out))
    else:
        print(f"Created WeChat draft: {post.title}")
        print(f"media_id:    {media_id}")
        print(f"Images:      {uploaded} uploaded")
        print(f"Preview:     {out_dir / 'wechat.html'}")
        for warning in warnings:
            print(f"warning: {warning}")
        print("Next: open 公众平台 -> 草稿箱, preview, and publish manually.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="Path to wechat.json")
    common.add_argument("--appid", help="WeChat AppID")
    common.add_argument("--secret", help="WeChat AppSecret")
    common.add_argument("--author", help="Default article author (max 16 chars)")
    common.add_argument("--cover-media-id", help="Permanent image media_id to use as cover")
    common.add_argument("--api-base", help=f"API base (default: {DEFAULT_API_BASE})")
    common.add_argument("--timeout", type=float, default=30, help="Network timeout in seconds")
    common.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    parser = argparse.ArgumentParser(
        description="Create WeChat Official Account drafts from Markdown. Drafts only."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doctor = sub.add_parser(
        "doctor", parents=[common], help="Verify credentials and draft API access"
    )
    p_doctor.set_defaults(func=cmd_doctor)

    p_render = sub.add_parser(
        "render", parents=[common], help="Render Markdown to WeChat-styled HTML"
    )
    p_render.add_argument("file", help="Markdown file with YAML frontmatter")
    p_render.add_argument("--out", help="Output directory")
    p_render.add_argument(
        "--preview",
        action="store_true",
        help="Rewrite local image paths to file:// URIs for browser preview",
    )
    p_render.set_defaults(func=cmd_render)

    p_draft = sub.add_parser(
        "draft", parents=[common], help="Upload images and create a draft"
    )
    p_draft.add_argument("file", help="Markdown file with YAML frontmatter")
    p_draft.add_argument("--out", help="Output directory")
    p_draft.add_argument("--dry-run", action="store_true", help="Render and validate without API calls")
    p_draft.add_argument(
        "--allow-missing-images",
        action="store_true",
        help="Keep going when an image cannot be downloaded or uploaded",
    )
    p_draft.set_defaults(func=cmd_draft)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except WeChatError as exc:
        short = f"WeChat error {exc.errcode}: {exc}" if exc.errcode else str(exc)
        eprint(f"error: {short}")
        if getattr(args, "json", False):
            print(json_dump({"ok": False, "error": str(exc), "errcode": exc.errcode}))
        return exc.status
    except KeyboardInterrupt:
        eprint("cancelled")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
