#!/usr/bin/env python3
"""Prepare a Markdown post for browser-based publishing.

Produces a platform-specific JSON manifest, a clean Markdown body for pasting
into CSDN/掘金, and a self-contained HTML preview for rich-text editors such as
知乎.
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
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


PLATFORMS = ("csdn", "juejin", "zhihu")
FIRST_H1_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.MULTILINE)
MD_IMAGE_RE = re.compile(
    r"!\[([^\]]*)\]\(\s*(<[^>]*>|[^\s)]+)(?:\s+(\"([^\"]*)\"|'([^']*)'))?\s*\)"
)
HTML_IMG_RE = re.compile(r'(<img\b[^>]*?\bsrc=)(["\'])(.*?)\2', re.IGNORECASE | re.DOTALL)
SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script\s*>", re.IGNORECASE | re.DOTALL)
IFRAME_RE = re.compile(r"<iframe\b[^>]*>.*?</iframe\s*>", re.IGNORECASE | re.DOTALL)
FRAME_SELF_RE = re.compile(r"<iframe\b[^>]*/>", re.IGNORECASE)
EVENT_ATTR_RE = re.compile(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*')", re.IGNORECASE)
JS_URL_RE = re.compile(r"(\b(?:href|src)\s*=\s*)([\"'])\s*javascript:[^\"']*\2", re.IGNORECASE)


class PrepareError(RuntimeError):
    pass


@dataclass
class Post:
    path: Path
    title: str
    body: str
    summary: str = ""
    tags: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    cover: str = ""
    canonical: str = ""
    slug: str = ""
    platforms: dict[str, Any] = field(default_factory=dict)


def eprint(*args: Any) -> None:
    print(*args, file=sys.stderr)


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
                raise PrepareError(f"Invalid YAML frontmatter: {exc}") from exc
            if not isinstance(meta, dict):
                raise PrepareError("YAML frontmatter must be a mapping")
            return meta, body.lstrip("\r\n")
    raise PrepareError("Unclosed YAML frontmatter: add a closing --- line")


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
        raise PrepareError(f"Post file not found: {path}")
    meta, body = split_frontmatter(path.read_text(encoding="utf-8"))
    platforms = meta.get("platforms") or {}
    if not isinstance(platforms, dict):
        platforms = {}
    meta_title = normalize_title(meta.get("title") or "")
    first_h1 = FIRST_H1_RE.search(body)
    inferred = normalize_title(first_h1.group(1)) if first_h1 else path.stem
    title = meta_title or inferred
    if first_h1 and (not meta_title or title_key(inferred) == title_key(meta_title)):
        body = body[: first_h1.start()] + body[first_h1.end() :]
        body = body.lstrip("\r\n")
    return Post(
        path=path.resolve(),
        title=title,
        body=body,
        summary=str(meta.get("summary") or "").strip(),
        tags=normalize_list(meta.get("tags")),
        categories=normalize_list(meta.get("categories")),
        cover=str(meta.get("cover") or "").strip(),
        canonical=str(meta.get("canonical") or "").strip(),
        slug=str(meta.get("slug") or "").strip() or slugify(title),
        platforms=platforms,
    )


def platform_manifest(post: Post, platform: str) -> dict[str, Any]:
    cfg = post.platforms.get(platform) or {}
    if not isinstance(cfg, dict):
        cfg = {}
    summary = str(cfg.get("summary") or post.summary or "").strip()
    tags = normalize_list(cfg.get("tags")) or post.tags
    category = str(cfg.get("category") or (post.categories[0] if post.categories else "")).strip()
    title = normalize_title(cfg.get("title") or post.title)
    manifest: dict[str, Any] = {
        "platform": platform,
        "title": title,
        "summary": summary,
        "tags": tags,
        "category": category,
        "cover": str(cfg.get("cover") or post.cover or "").strip(),
        "canonical": post.canonical,
    }
    if platform == "csdn":
        manifest["type"] = str(cfg.get("type") or "original")
    if platform == "zhihu":
        manifest["column"] = str(cfg.get("column") or "")
        manifest["topics"] = normalize_list(cfg.get("topics"))
    return manifest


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


def resolve_local_image(src: str, base_dir: Path) -> Path:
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


def find_local_images(body: str, base_dir: Path) -> list[str]:
    found: list[str] = []

    def add(src: str) -> None:
        if is_local_image(src):
            found.append(str(resolve_local_image(src, base_dir)))

    for match in MD_IMAGE_RE.finditer(body):
        add(match.group(2))
    for match in HTML_IMG_RE.finditer(body):
        add(match.group(3))
    return found


def sanitize_preview(html: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    cleaned, count = SCRIPT_RE.subn("", html)
    if count:
        warnings.append(f"removed {count} <script> block(s) from the preview")
    cleaned, count = IFRAME_RE.subn("", cleaned)
    if count:
        warnings.append(f"removed {count} <iframe> block(s) from the preview")
    cleaned, count = FRAME_SELF_RE.subn("", cleaned)
    if count:
        warnings.append(f"removed {count} self-closing <iframe> tag(s) from the preview")
    cleaned, count = EVENT_ATTR_RE.subn("", cleaned)
    if count:
        warnings.append(f"removed {count} inline event handler(s) from the preview")
    cleaned, count = JS_URL_RE.subn(r'\1\2#\2', cleaned)
    if count:
        warnings.append(f"neutralized {count} javascript: URL(s) from the preview")
    return cleaned, warnings


def rewrite_preview_images(html: str, base_dir: Path) -> str:
    def md_repl(match: re.Match[str]) -> str:
        alt, raw_src, title = match.group(1), match.group(2), match.group(4) or match.group(5)
        src = raw_src.strip()
        if src.startswith("<") and src.endswith(">"):
            src = src[1:-1].strip()
        if not is_local_image(src):
            return match.group(0)
        local = resolve_local_image(src, base_dir)
        suffix = f' "{title}"' if title else ""
        return f"![{alt}]({local.as_uri()}{suffix})"

    def html_repl(match: re.Match[str]) -> str:
        prefix, quote, src = match.group(1), match.group(2), match.group(3)
        if not is_local_image(src):
            return match.group(0)
        local = resolve_local_image(src, base_dir)
        return f"{prefix}{quote}{local.as_uri()}{quote}"

    html = MD_IMAGE_RE.sub(md_repl, html)
    return HTML_IMG_RE.sub(html_repl, html)


PREVIEW_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{
    margin: 0;
    background: #f3f4f6;
    color: #1f2937;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
      "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    line-height: 1.75;
  }}
  main {{
    max-width: 760px;
    margin: 40px auto;
    padding: 48px 56px;
    background: #fff;
    border-radius: 12px;
    box-shadow: 0 1px 3px rgb(0 0 0 / 8%);
  }}
  h1, h2, h3, h4 {{ line-height: 1.35; margin: 1.6em 0 0.6em; }}
  h1 {{ font-size: 1.9em; }}
  h2 {{ font-size: 1.5em; border-bottom: 1px solid #e5e7eb; padding-bottom: 0.3em; }}
  p {{ margin: 0 0 1em; }}
  a {{ color: #2563eb; }}
  img {{ max-width: 100%; height: auto; border-radius: 8px; }}
  pre {{
    background: #f6f8fa;
    padding: 16px;
    border-radius: 8px;
    overflow-x: auto;
    line-height: 1.55;
  }}
  code {{ font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.92em; }}
  :not(pre) > code {{ background: #f2f3f5; padding: 2px 5px; border-radius: 4px; }}
  blockquote {{
    margin: 1.2em 0;
    padding: 0.6em 1em;
    border-left: 4px solid #93c5fd;
    background: #f8fafc;
    color: #4b5563;
  }}
  table {{ border-collapse: collapse; width: 100%; margin: 1.2em 0; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; }}
  th {{ background: #f9fafb; }}
  hr {{ border: none; border-top: 1px solid #e5e7eb; margin: 2em 0; }}
</style>
</head>
<body>
<main>
{article}
</main>
</body>
</html>
"""


def markdown_to_html(body_file: Path) -> str:
    node = shutil.which("node")
    if not node:
        raise PrepareError("Node.js is required for the Markdown preview converter.")
    converter = Path(__file__).resolve().parent / "md2html.cjs"
    if not converter.is_file():
        raise PrepareError(f"Markdown converter missing: {converter}")
    proc = subprocess.run(
        [node, str(converter), str(body_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if proc.returncode != 0:
        raise PrepareError(
            f"Markdown conversion failed: {proc.stderr.strip() or proc.stdout.strip()}"
        )
    return proc.stdout


def build_warnings(post: Post, manifests: list[dict[str, Any]], local_images: list[str]) -> list[str]:
    warnings: list[str] = []
    if local_images:
        warnings.append(
            "Browser platforms do not upload local images automatically. "
            "Use remote image URLs or upload the images manually in the editor."
        )
    if len(post.title) < 5:
        warnings.append("Title is shorter than 5 characters; CSDN may reject it.")
    if len(post.title) > 100:
        warnings.append("Title is longer than 100 characters; some editors may reject it.")
    for manifest in manifests:
        platform = manifest["platform"]
        if platform in ("csdn", "juejin") and not manifest["tags"]:
            warnings.append(f"{platform}: at least one tag is usually required.")
        if platform in ("csdn", "juejin") and len(manifest["tags"]) > 5:
            warnings.append(f"{platform}: more than 5 tags; the editor may keep only 5.")
        if platform == "csdn" and not manifest["category"]:
            warnings.append("csdn: no category selected; choose one in the publish dialog.")
        if platform == "zhihu" and len(manifest.get("topics", [])) > 3:
            warnings.append("zhihu: more than 3 topics; the editor may keep only 3.")
        if platform == "zhihu" and not manifest.get("topics"):
            warnings.append("zhihu: no topics configured; add 1-3 topics in the publish dialog.")
        if platform == "zhihu" and not manifest.get("column"):
            warnings.append("zhihu: no column configured; select or create one when publishing.")
    if not post.summary:
        warnings.append("No summary; many editors auto-generate one from the first paragraphs.")
    return warnings


def cmd_prepare(args: argparse.Namespace) -> int:
    post = parse_post(Path(args.file))
    requested = list(PLATFORMS) if args.platform == "all" else [args.platform]
    manifests = [platform_manifest(post, platform) for platform in requested]
    local_images = find_local_images(post.body, post.path.parent)

    out_dir = (
        Path(args.out).expanduser().resolve()
        if args.out
        else (Path.cwd() / ".blog-craft" / "out" / post.slug).resolve()
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    body_file = out_dir / "body.md"
    body_file.write_text(post.body, encoding="utf-8")

    preview_md = rewrite_preview_images(post.body, post.path.parent)
    preview_body_file = out_dir / "preview-body.md"
    preview_body_file.write_text(preview_md, encoding="utf-8")
    preview_html_raw = markdown_to_html(preview_body_file)
    preview_body_file.unlink(missing_ok=True)
    safe_html, sanitize_warnings = sanitize_preview(preview_html_raw)
    preview_file = out_dir / "preview.html"
    preview_file.write_text(
        PREVIEW_TEMPLATE.format(
            title=html_lib.escape(post.title),
            article=safe_html,
        ),
        encoding="utf-8",
    )

    warnings = build_warnings(post, manifests, local_images) + sanitize_warnings
    manifest: dict[str, Any] = {
        "ok": True,
        "source": str(post.path),
        "slug": post.slug,
        "title": post.title,
        "summary": post.summary,
        "tags": post.tags,
        "categories": post.categories,
        "cover": post.cover,
        "canonical": post.canonical,
        "local_images": local_images,
        "warnings": warnings,
        "files": {
            "body": str(body_file),
            "preview": str(preview_file),
            "manifest": str(out_dir / "post.json"),
        },
    }
    if args.platform == "all":
        manifest["platforms"] = {item["platform"]: item for item in manifests}
    else:
        manifest["platform"] = manifests[0]

    (out_dir / "post.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if args.json:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        print(f"Prepared:    {post.title}")
        print(f"Platform:    {args.platform}")
        print(f"Body:        {body_file}")
        print(f"Preview:     {preview_file}")
        print(f"Manifest:    {out_dir / 'post.json'}")
        for warning in warnings:
            print(f"warning: {warning}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare a Markdown post for CSDN, 掘金, or 知乎 browser publishing."
    )
    parser.add_argument("file", help="Markdown file with YAML frontmatter")
    parser.add_argument(
        "--platform",
        choices=(*PLATFORMS, "all"),
        default="all",
        help="Target platform (default: all)",
    )
    parser.add_argument("--out", help="Output directory")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    parser.set_defaults(func=cmd_prepare)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except PrepareError as exc:
        eprint(f"error: {exc}")
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    except KeyboardInterrupt:
        eprint("cancelled")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
