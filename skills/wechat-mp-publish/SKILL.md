---
name: wechat-mp-publish
description: "Create WeChat Official Account (微信公众号) drafts from Markdown through the official draft/add API. Use when the user asks to 发公众号/创建公众号草稿/上传公众号文章, prepare WeChat-ready HTML, upload inline images or a cover, or verify MP API credentials. Handles token caching, image normalization, inline styling, and API limits. Creates drafts only; publishing stays manual."
---

# 公众号草稿（WeChat MP）

Create a WeChat Official Account draft from Markdown with the official API. This skill intentionally stops at the draft: publishing is irreversible and, since July 2025, `freepublish/submit` is restricted to verified accounts. The user finishes the publish step in the MP admin console.

## Prerequisites

- Python 3 with PyYAML and Pillow.
- Node.js for the bundled Markdown converter (`marked` is vendored).
- A WeChat Official Account / Service Account with `draft/add` permission.
- AppID and AppSecret from 公众平台 -> 开发 -> 基本配置.
- The machine's public IP added to the account's IP whitelist.

## Paths

Set the skill directory (adjust if installed elsewhere):

```bash
SKILL_DIR="${SKILL_DIR:-$HOME/.agents/skills/wechat-mp-publish}"
```

## Setup

Environment variables (preferred):

```bash
export WECHAT_MP_APPID="wx..."
export WECHAT_MP_SECRET="..."
export WECHAT_MP_AUTHOR="作者名"
```

or `.blog-craft/wechat.json` (never commit it):

```json
{
  "appid": "wx...",
  "secret": "...",
  "author": "作者名"
}
```

Verify credentials and draft API access:

```bash
python "$SKILL_DIR/scripts/wechat_draft.py" doctor
```

The doctor prints a masked AppID and the draft count. It never prints the secret or access token.

## Input contract

```yaml
---
title: "公众号文章标题"
summary: "摘要，最多 120 字"
author: "作者名"
cover: "./cover.png"
canonical: "https://example.com/post"
platforms:
  wechat:
    title: "更短的公众号标题"
    digest: "自定义摘要"
    author: "作者名"
    cover: "./cover.png"
    thumb_media_id: "optional-permanent-media-id"
    source_url: "https://example.com/post"
    need_open_comment: 0
    only_fans_can_comment: 0
---
正文...
```

- If `platforms.wechat.title` is absent, the top-level `title` is used. WeChat allows at most 32 characters.
- `cover` or `platforms.wechat.cover` is uploaded as permanent image material (`material/add_material`). If no cover is given, the first image in the post is used as the cover.
- `thumb_media_id` bypasses the cover upload when a permanent media ID is already available.
- `canonical` / `source_url` becomes `content_source_url` (the “阅读原文” link).
- `summary` / `digest` becomes the article digest; longer values are truncated to 120 characters with a warning.
- Local and remote images in the body are downloaded/normalized and uploaded with `media/uploadimg`; their URLs are replaced in the final HTML. WeChat filters external image URLs, so do not skip this step.

## Commands

```bash
# Render offline and write a browser preview
python "$SKILL_DIR/scripts/wechat_draft.py" render post.md --preview

# Validate limits and show the payload without API calls
python "$SKILL_DIR/scripts/wechat_draft.py" draft post.md --dry-run

# Upload images/cover and create the draft
python "$SKILL_DIR/scripts/wechat_draft.py" draft post.md
```

Useful flags: `--config`, `--appid`, `--secret`, `--author`, `--cover-media-id`, `--api-base`, `--out`, `--json`, `--allow-missing-images`.

Outputs are written to `.blog-craft/out/<slug>/`: `wechat.html`, `body.md`, `metadata.json`, and `draft-result.json` after a successful draft.

## Processing

1. Parse frontmatter and strip a matching leading H1.
2. Convert Markdown to HTML with the vendored `marked` build.
3. Add inline styles (`section`, headings, paragraphs, code blocks, quotes, tables, images, links) because WeChat strips stylesheets.
4. Normalize every body image:
   - jpg/png under 1 MB: reuse.
   - png/jpg over 1 MB or other formats: resize/convert, then compress to under 1 MB.
   - remote images are downloaded with a timeout and a 20 MB cap.
5. Upload body images to `media/uploadimg` and replace their `src`.
6. Resolve the cover:
   - `thumb_media_id` or `WECHAT_MP_COVER_MEDIA_ID` if present.
   - Otherwise upload the cover/first image as permanent material.
7. Validate title (32), author (16), digest (120), content (<20,000 chars and <1 MB), and source URL (<1 KB).
8. POST to `draft/add` and print the returned `media_id`.

Access tokens are cached in `.blog-craft/cache/wechat-token.json` until 5 minutes before expiry. Cover media IDs are cached by content hash in `.blog-craft/cache/wechat-covers.json`.

## Safety

- Draft only. Do not call `freepublish/submit`; publishing stays in the MP admin.
- Never print, commit, or paste the AppSecret or access token.
- Keep `.blog-craft/cache/` out of git.
- If the account lacks `draft/add` permission, stop and report it. Do not retry with another account.
- Review the generated HTML in a browser before creating the draft:
  `render --preview` rewrites local image paths to `file://` URIs so the preview displays them.

## Troubleshooting

- `40164`: the public IP is not in the account's IP whitelist.
- `40001` / `40013`: wrong AppSecret / AppID.
- `48001`: the account type does not have the draft API permission.
- `40007`: invalid `thumb_media_id`; omit it and let the script upload the cover.
- Title error: shorten the title or set `platforms.wechat.title`.
- Content too large: split the post; WeChat rejects HTML over 1 MB or 20,000 characters.
- Image upload failure: only jpg/png under 1 MB are accepted by `uploadimg`. The script converts and compresses when Pillow can decode the image; unsupported formats fail with the file path.
- Cover required: add `cover`, set `WECHAT_MP_COVER_MEDIA_ID`, or include an image in the post.
- 2025-07 account policy: personal and unverified accounts lost `freepublish/submit`; draft creation is still the supported path.

## Reference

Endpoints, payload schema, limits, and error codes: [references/draft-api.md](references/draft-api.md).
