#!/usr/bin/env python3
"""Publish Markdown posts to 博客园 (Cnblogs) through the MetaWeblog XML-RPC API.

Draft-first by default. Local images are uploaded with metaWeblog.newMediaObject
and the Markdown links are rewritten to the returned URLs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import mimetypes
import os
import re
import socket
import sys
import urllib.parse
import urllib.request
import xmlrpc.client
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


for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass


USER_AGENT = "blog-craft/1.0 (+cnblogs-publish)"
SPECIAL_CATEGORIES = {
    "[Markdown]",
    "[发布至博客园首页]",
    "[发布为文章]",
    "[发布为日记]",
    "[发布为新闻]",
}
CONFIG_NAME = "cnblogs.json"
CACHE_NAME = "cnblogs-images.json"

MD_IMAGE_RE = re.compile(
    r"!\[([^\]]*)\]\(\s*(<[^>]*>|[^\s)]+)(?:\s+(\"([^\"]*)\"|'([^']*)'))?\s*\)"
)
HTML_IMG_RE = re.compile(r'(<img\b[^>]*?\bsrc=)(["\'])(.*?)\2', re.IGNORECASE | re.DOTALL)
FIRST_H1_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.MULTILINE)


class BlogCraftError(RuntimeError):
    """Expected, user-facing failure."""


@dataclass
class Post:
    path: Path
    title: str
    body: str
    slug: str | None = None
    summary: str | None = None
    tags: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    date: str | None = None
    cover: str | None = None
    canonical: str | None = None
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
                raise BlogCraftError(f"Invalid YAML frontmatter: {exc}") from exc
            if not isinstance(meta, dict):
                raise BlogCraftError("YAML frontmatter must be a mapping")
            return meta, body.lstrip("\r\n")
    raise BlogCraftError("Unclosed YAML frontmatter: add a closing --- line")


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


def iso_date(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    return str(value)


def parse_post(path: Path) -> Post:
    if not path.is_file():
        raise BlogCraftError(f"Post file not found: {path}")
    text = path.read_text(encoding="utf-8")
    meta, body = split_frontmatter(text)
    platform = meta.get("platforms") or {}
    if not isinstance(platform, dict):
        platform = {}
    platform_cfg = platform.get("cnblogs") or {}
    if not isinstance(platform_cfg, dict):
        platform_cfg = {}

    meta_title = normalize_title(meta["title"]) if meta.get("title") else ""
    first_h1 = FIRST_H1_RE.search(body)
    inferred_title = normalize_title(first_h1.group(1)) if first_h1 else path.stem
    title = meta_title or inferred_title

    if first_h1 and (not meta_title or title_key(inferred_title) == title_key(meta_title)):
        body = body[: first_h1.start()] + body[first_h1.end() :]
        body = body.lstrip("\r\n")

    tags = normalize_list(platform_cfg.get("tags", meta.get("tags")))
    categories = normalize_list(platform_cfg.get("categories", meta.get("categories")))
    return Post(
        path=path.resolve(),
        title=title,
        body=body,
        slug=str(meta["slug"]).strip() if meta.get("slug") else None,
        summary=str(meta["summary"]).strip() if meta.get("summary") else None,
        tags=tags,
        categories=categories,
        date=iso_date(meta.get("date")),
        cover=str(meta["cover"]).strip() if meta.get("cover") else None,
        canonical=str(meta["canonical"]).strip() if meta.get("canonical") else None,
        platform=platform_cfg,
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
            raise BlogCraftError(f"Config file not found: {path}")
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
            raise BlogCraftError(f"Invalid JSON in {config_path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise BlogCraftError(f"Config must be a JSON object: {config_path}")
        config = loaded

    def pick(arg_value: Any, env_name: str, key: str, fallback: Any = None) -> Any:
        if arg_value not in (None, ""):
            return arg_value
        env_value = os.environ.get(env_name)
        if env_value:
            return env_value
        return config.get(key, fallback)

    blog = pick(args.blog, "CNBLOGS_BLOG", "blog")
    if not blog:
        raise BlogCraftError(
            "Missing blog app name. Set CNBLOGS_BLOG, pass --blog, or add "
            f'"blog" to {config_path or "a config file"}.'
        )
    blog = str(blog).strip().strip("/")
    if blog.startswith("http"):
        blog = urllib.parse.urlparse(blog).path.strip("/").split("/")[0]

    username = pick(args.username, "CNBLOGS_USERNAME", "username")
    token = pick(args.token, "CNBLOGS_TOKEN", "token")
    if not username:
        raise BlogCraftError("Missing username. Set CNBLOGS_USERNAME or pass --username.")
    if not token:
        raise BlogCraftError(
            "Missing MetaWeblog access token. Set CNBLOGS_TOKEN or pass --token. "
            "Create one in 博客园后台 -> 设置 -> MetaWeblog访问令牌."
        )

    endpoint = pick(args.endpoint, "CNBLOGS_ENDPOINT", "endpoint")
    if not endpoint:
        endpoint = f"https://rpc.cnblogs.com/metaweblog/{blog}"

    return {
        "blog": blog,
        "username": str(username),
        "token": str(token),
        "endpoint": str(endpoint),
        "blogid": config.get("blogid") or args.blogid,
        "timeout": args.timeout or config.get("timeout") or 30,
        "default_categories": normalize_list(config.get("default_categories")),
        "default_tags": normalize_list(config.get("default_tags")),
        "cache_dir": config.get("cache_dir"),
        "config_path": str(config_path) if config_path else None,
    }


def mask_secret(value: str) -> str:
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


def make_server(config: dict[str, Any]) -> xmlrpc.client.ServerProxy:
    timeout = float(config.get("timeout") or 30)
    socket.setdefaulttimeout(timeout)
    endpoint = config["endpoint"]
    headers = (("User-Agent", USER_AGENT),)
    if endpoint.startswith("https://"):
        transport = xmlrpc.client.SafeTransport(use_builtin_types=True, headers=headers)
    else:
        transport = xmlrpc.client.Transport(use_builtin_types=True, headers=headers)
    return xmlrpc.client.ServerProxy(
        endpoint,
        transport=transport,
        allow_none=True,
        use_builtin_types=True,
    )


def discover_blog(server: xmlrpc.client.ServerProxy, config: dict[str, Any]) -> str:
    try:
        blogs = server.blogger.getUsersBlogs(
            config["blog"], config["username"], config["token"]
        )
    except xmlrpc.client.Fault as exc:
        raise BlogCraftError(
            "博客园 rejected the credentials. Check the username and MetaWeblog "
            f"access token (not the login password). Server said: {exc.faultString}"
        ) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise BlogCraftError(f"Cannot reach {config['endpoint']}: {exc}") from exc

    if not blogs:
        raise BlogCraftError("getUsersBlogs returned no blogs for this account")
    for blog in blogs:
        if not isinstance(blog, dict):
            continue
        blogid = str(blog.get("blogid") or "")
        url = str(blog.get("url") or "")
        name = str(blog.get("blogName") or "")
        if blogid == config["blog"] or url.rstrip("/").endswith("/" + config["blog"]):
            return blogid
        if name == config["blog"]:
            return blogid
    first = blogs[0]
    if isinstance(first, dict) and first.get("blogid"):
        return str(first["blogid"])
    if config.get("blogid"):
        return str(config["blogid"])
    return config["blog"]


def build_categories(post: Post, config: dict[str, Any]) -> list[str]:
    result: list[str] = ["[Markdown]"]
    for item in post.categories + config.get("default_categories", []):
        if item and item not in result:
            result.append(item)
    return result


def build_tags(post: Post, config: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for item in post.tags + config.get("default_tags", []):
        if item and item not in result:
            result.append(item)
    return result


def cache_path(config: dict[str, Any]) -> Path:
    if config.get("cache_dir"):
        base = Path(str(config["cache_dir"])).expanduser()
    else:
        base = Path.cwd() / ".blog-craft" / "cache"
    return base / CACHE_NAME


def load_cache(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_cache(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def is_local_image(src: str) -> bool:
    value = src.strip()
    if value.startswith("<") and value.endswith(">"):
        value = value[1:-1].strip()
    if not value or value.startswith("#") or value.startswith("//"):
        return False
    if re.match(r"^[A-Za-z]:[\\/]", value):
        return True
    parsed = urllib.parse.urlparse(value)
    return not parsed.scheme or parsed.scheme.lower() == "file"


def resolve_image_path(src: str, base_dir: Path) -> Path:
    value = src.strip()
    if value.startswith("<") and value.endswith(">"):
        value = value[1:-1].strip()
    if value.lower().startswith("file:"):
        parsed = urllib.parse.urlparse(value)
        value = urllib.request.url2pathname(parsed.path)
    value = urllib.parse.unquote(value)
    path = Path(value)
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def find_local_images(content: str, base_dir: Path) -> list[str]:
    found: list[str] = []

    def add(src: str) -> None:
        if is_local_image(src):
            found.append(str(resolve_image_path(src, base_dir)))

    for match in MD_IMAGE_RE.finditer(content):
        add(match.group(2))
    for match in HTML_IMG_RE.finditer(content):
        add(match.group(3))
    return found


def upload_image(
    path: Path,
    server: xmlrpc.client.ServerProxy,
    config: dict[str, Any],
    blogid: str,
    cache: dict[str, Any],
    cache_file: Path,
) -> str:
    if not path.is_file():
        raise BlogCraftError(f"Image not found: {path}")
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    cached = cache.get(digest)
    if isinstance(cached, dict) and cached.get("url"):
        return str(cached["url"])

    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if not mime.startswith("image/"):
        raise BlogCraftError(f"Not an image file: {path} ({mime})")
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", path.name).strip("-") or "image"
    name = f"blog-craft-{digest[:12]}-{safe_name}"
    try:
        result = server.metaWeblog.newMediaObject(
            blogid,
            config["username"],
            config["token"],
            {
                "name": name,
                "type": mime,
                "bits": xmlrpc.client.Binary(data),
            },
        )
    except xmlrpc.client.Fault as exc:
        raise BlogCraftError(
            f"Image upload failed for {path}: {exc.faultString}"
        ) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise BlogCraftError(f"Image upload failed for {path}: {exc}") from exc

    url = result.get("url") if isinstance(result, dict) else None
    if not url:
        raise BlogCraftError(f"Image upload returned no URL for {path}: {result!r}")
    cache[digest] = {
        "url": str(url),
        "name": name,
        "size": len(data),
        "uploaded_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    save_cache(cache_file, cache)
    return str(url)


def rewrite_images(
    content: str,
    base_dir: Path,
    server: xmlrpc.client.ServerProxy,
    config: dict[str, Any],
    blogid: str,
    cache: dict[str, Any],
    cache_file: Path,
    allow_missing: bool,
) -> tuple[str, int]:
    seen: dict[str, str] = {}
    uploaded = 0

    def upload(src: str) -> str:
        nonlocal uploaded
        if src in seen:
            return seen[src]
        path = resolve_image_path(src, base_dir)
        try:
            url = upload_image(path, server, config, blogid, cache, cache_file)
        except BlogCraftError as exc:
            if allow_missing:
                eprint(f"warning: {exc}; leaving the original path in place")
                seen[src] = src
                return src
            raise
        seen[src] = url
        uploaded += 1
        return url

    def md_repl(match: re.Match[str]) -> str:
        alt = match.group(1)
        raw_src = match.group(2)
        title = match.group(4) or match.group(5)
        if not is_local_image(raw_src):
            return match.group(0)
        url = upload(raw_src)
        suffix = f' "{title}"' if title else ""
        return f"![{alt}]({url}{suffix})"

    def html_repl(match: re.Match[str]) -> str:
        prefix, quote, src = match.group(1), match.group(2), match.group(3)
        if not is_local_image(src):
            return match.group(0)
        url = upload(src)
        return f"{prefix}{quote}{url}{quote}"

    content = MD_IMAGE_RE.sub(md_repl, content)
    content = HTML_IMG_RE.sub(html_repl, content)
    return content, uploaded


def build_struct(post: Post, content: str, config: dict[str, Any]) -> dict[str, Any]:
    struct: dict[str, Any] = {
        "title": post.title,
        "description": content,
        "categories": build_categories(post, config),
    }
    tags = build_tags(post, config)
    if tags:
        struct["mt_keywords"] = ",".join(tags)
    if post.summary:
        struct["mt_excerpt"] = post.summary
    if post.slug:
        struct["wp_slug"] = post.slug
    if post.date:
        struct["dateCreated"] = post.date
    return struct


def edit_url(postid: str) -> str:
    return f"https://i.cnblogs.com/EditPosts.aspx?postid={urllib.parse.quote(postid)}"


def public_url(blog: str, postid: str) -> str:
    return f"https://www.cnblogs.com/{blog}/p/{urllib.parse.quote(postid)}.html"


def find_recent_match(
    server: xmlrpc.client.ServerProxy,
    config: dict[str, Any],
    blogid: str,
    title: str,
) -> dict[str, Any] | None:
    try:
        posts = server.metaWeblog.getRecentPosts(
            blogid, config["username"], config["token"], 20
        )
    except (xmlrpc.client.Fault, OSError, http.client.HTTPException):
        return None
    target = title_key(title)
    for item in posts or []:
        if not isinstance(item, dict):
            continue
        if title_key(str(item.get("title") or "")) == target:
            return item
    return None


def connect(config: dict[str, Any]) -> tuple[xmlrpc.client.ServerProxy, str]:
    server = make_server(config)
    blogid = discover_blog(server, config)
    return server, blogid


def cmd_check(args: argparse.Namespace) -> int:
    config = load_config(args)
    server, blogid = connect(config)
    try:
        blogs = server.blogger.getUsersBlogs(
            config["blog"], config["username"], config["token"]
        )
        categories = server.metaWeblog.getCategories(
            blogid, config["username"], config["token"]
        )
    except xmlrpc.client.Fault as exc:
        raise BlogCraftError(f"MetaWeblog call failed: {exc.faultString}") from exc

    payload = {
        "ok": True,
        "config_path": config.get("config_path"),
        "endpoint": config["endpoint"],
        "blog": config["blog"],
        "blogid": blogid,
        "username": config["username"],
        "token": mask_secret(config["token"]),
        "blogs": blogs,
        "categories": categories,
    }
    if args.json:
        print(json_dump(payload))
    else:
        print(f"Config:      {config.get('config_path') or 'env / CLI flags'}")
        print(f"Endpoint:    {config['endpoint']}")
        print(f"Blog:        {config['blog']} (blogid={blogid})")
        print(f"Username:    {config['username']}")
        print(f"Token:       {mask_secret(config['token'])}")
        names = [
            str(c.get("categoryName"))
            for c in categories or []
            if isinstance(c, dict) and c.get("categoryName")
        ]
        print(f"Categories:  {', '.join(names) if names else '(none)'}")
        print("Connection OK.")
    return 0


def cmd_categories(args: argparse.Namespace) -> int:
    config = load_config(args)
    server, blogid = connect(config)
    try:
        categories = server.metaWeblog.getCategories(
            blogid, config["username"], config["token"]
        )
    except xmlrpc.client.Fault as exc:
        raise BlogCraftError(f"getCategories failed: {exc.faultString}") from exc
    if args.json:
        print(json_dump(categories))
        return 0
    for item in categories or []:
        if isinstance(item, dict):
            print(
                f"{item.get('categoryId', ''):>8}  {item.get('categoryName', '')}"
            )
    return 0


def print_post_summary(post: Post, config: dict[str, Any] | None, content: str, images: list[str]) -> None:
    categories = build_categories(post, config or {})
    tags = build_tags(post, config or {})
    print(f"Title:       {post.title}")
    print(f"Source:      {post.path}")
    print(f"Categories:  {', '.join(categories)}")
    print(f"Tags:        {', '.join(tags) if tags else '(none)'}")
    print(f"Summary:     {post.summary or '(none)'}")
    print(f"Local images:{' ' + str(len(images)) if images else ' none'}")
    for image in images:
        print(f"  - {image}")
    print(f"Content:     {len(content)} chars")


def cmd_post(args: argparse.Namespace) -> int:
    post = parse_post(Path(args.file))
    if not post.title:
        raise BlogCraftError("Post title is empty")
    images = find_local_images(post.body, post.path.parent)

    if args.dry_run:
        print_post_summary(post, None, post.body, images)
        print("\n--- Markdown body (images are not uploaded in dry-run) ---")
        print(post.body)
        return 0

    config = load_config(args)
    server, blogid = connect(config)

    if not args.force:
        match = find_recent_match(server, config, blogid, post.title)
        if match:
            postid = str(match.get("postid") or "")
            eprint(
                f"warning: a post titled {post.title!r} already exists "
                f"(postid={postid})."
            )
            eprint(f"Edit it with --post-id {postid} and the update command, or pass --force.")
            if args.json:
                print(
                    json_dump(
                        {
                            "ok": False,
                            "error": "duplicate_title",
                            "postid": postid,
                            "edit_url": edit_url(postid),
                        }
                    )
                )
            return 4

    cache_file = cache_path(config)
    cache = load_cache(cache_file)
    if args.no_upload_images:
        content = post.body
        uploaded = 0
    else:
        content, uploaded = rewrite_images(
            post.body,
            post.path.parent,
            server,
            config,
            blogid,
            cache,
            cache_file,
            args.allow_missing_images,
        )

    struct = build_struct(post, content, config)
    publish = bool(args.publish)
    try:
        postid = server.metaWeblog.newPost(
            blogid, config["username"], config["token"], struct, publish
        )
    except xmlrpc.client.Fault as exc:
        raise BlogCraftError(f"newPost failed: {exc.faultString}") from exc
    postid = str(postid)

    result = {
        "ok": True,
        "action": "post",
        "postid": postid,
        "draft": not publish,
        "title": post.title,
        "categories": struct["categories"],
        "tags": build_tags(post, config),
        "images_uploaded": uploaded,
        "edit_url": edit_url(postid),
        "public_url": public_url(config["blog"], postid),
        "config_path": config.get("config_path"),
    }
    if args.json:
        print(json_dump(result))
    else:
        print(f"Created {'draft' if not publish else 'published post'}: {post.title}")
        print(f"Post ID:     {postid}")
        print(f"Edit:        {result['edit_url']}")
        print(f"Public URL:  {result['public_url']}")
        print(f"Images:      {uploaded} uploaded")
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    post = parse_post(Path(args.file))
    if not post.title:
        raise BlogCraftError("Post title is empty")
    if args.publish == args.draft:
        raise BlogCraftError("update requires exactly one of --publish or --draft")
    publish = bool(args.publish)

    if args.dry_run:
        images = find_local_images(post.body, post.path.parent)
        print_post_summary(post, None, post.body, images)
        print(f"Post ID:     {args.post_id}")
        print(f"Target:      {'published' if publish else 'draft'}")
        return 0

    config = load_config(args)
    server, blogid = connect(config)
    cache_file = cache_path(config)
    cache = load_cache(cache_file)
    if args.no_upload_images:
        content = post.body
        uploaded = 0
    else:
        content, uploaded = rewrite_images(
            post.body,
            post.path.parent,
            server,
            config,
            blogid,
            cache,
            cache_file,
            args.allow_missing_images,
        )
    struct = build_struct(post, content, config)
    try:
        ok = server.metaWeblog.editPost(
            str(args.post_id), config["username"], config["token"], struct, publish
        )
    except xmlrpc.client.Fault as exc:
        raise BlogCraftError(f"editPost failed: {exc.faultString}") from exc
    if not ok:
        raise BlogCraftError("editPost returned false")

    result = {
        "ok": True,
        "action": "update",
        "postid": str(args.post_id),
        "draft": not publish,
        "title": post.title,
        "images_uploaded": uploaded,
        "edit_url": edit_url(str(args.post_id)),
        "public_url": public_url(config["blog"], str(args.post_id)),
    }
    if args.json:
        print(json_dump(result))
    else:
        print(f"Updated {'draft' if not publish else 'published post'}: {post.title}")
        print(f"Post ID:     {args.post_id}")
        print(f"Edit:        {result['edit_url']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="Path to cnblogs.json")
    common.add_argument("--endpoint", help="Override the MetaWeblog XML-RPC endpoint")
    common.add_argument("--blog", help="Blog app name, e.g. 'stulzq'")
    common.add_argument("--username", help="Cnblogs login username")
    common.add_argument("--token", help="MetaWeblog access token")
    common.add_argument("--blogid", help="Override the discovered blogid")
    common.add_argument("--timeout", type=float, default=30, help="Network timeout in seconds")
    common.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    parser = argparse.ArgumentParser(
        description="Publish Markdown to 博客园 through MetaWeblog. Drafts by default."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser(
        "check", parents=[common], help="Verify config and MetaWeblog connectivity"
    )
    p_check.set_defaults(func=cmd_check)

    p_categories = sub.add_parser(
        "categories", parents=[common], help="List blog categories"
    )
    p_categories.set_defaults(func=cmd_categories)

    def add_post_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("file", help="Markdown file with YAML frontmatter")
        p.add_argument("--publish", action="store_true", help="Publish immediately (default: draft)")
        p.add_argument("--dry-run", action="store_true", help="Parse and print without network calls")
        p.add_argument("--force", action="store_true", help="Create even if a post with the same title exists")
        p.add_argument("--no-upload-images", action="store_true", help="Leave local image paths unchanged")
        p.add_argument(
            "--allow-missing-images",
            action="store_true",
            help="Keep going when an image cannot be uploaded",
        )

    p_post = sub.add_parser(
        "post", parents=[common], help="Create a new post (draft by default)"
    )
    add_post_args(p_post)
    p_post.set_defaults(func=cmd_post)

    p_update = sub.add_parser(
        "update", parents=[common], help="Update an existing post"
    )
    add_post_args(p_update)
    p_update.add_argument("--post-id", required=True, help="Cnblogs postid to update")
    p_update.add_argument("--draft", action="store_true", help="Save as draft")
    p_update.set_defaults(func=cmd_update, force=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except BlogCraftError as exc:
        eprint(f"error: {exc}")
        if getattr(args, "json", False):
            print(json_dump({"ok": False, "error": str(exc)}))
        return 1
    except KeyboardInterrupt:
        eprint("cancelled")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
