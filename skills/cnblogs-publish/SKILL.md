---
name: cnblogs-publish
description: "Publish or draft Markdown posts to 博客园 (Cnblogs) through the MetaWeblog XML-RPC API. Use when the user asks to 发博客到博客园, update or edit an existing Cnblogs post, list blog categories, upload local images, or configure a MetaWeblog access token. Drafts by default, posts native Markdown through the [Markdown] category, and rewrites local images to uploaded URLs."
---

# 博客园发布（Cnblogs）

Publish Markdown to 博客园 through the official MetaWeblog XML-RPC endpoint. Drafts by default; publishing requires an explicit `--publish` and user confirmation.

## Prerequisites

- Python 3 with PyYAML.
- A Cnblogs account with MetaWeblog enabled.
- The blog app name: the last path segment of `https://www.cnblogs.com/<blog>/`.
- A MetaWeblog access token, not the login password.

## Paths

Set the skill directory (adjust if installed elsewhere):

```bash
SKILL_DIR="${SKILL_DIR:-$HOME/.agents/skills/cnblogs-publish}"
```

## Setup

1. Open the Cnblogs blog admin -> 设置 -> MetaWeblog访问令牌 (some versions place it under 其他设置). Enable MetaWeblog client access and create/copy the token.
2. Configure with environment variables (preferred):

```bash
export CNBLOGS_BLOG="your-blog-app"
export CNBLOGS_USERNAME="your-login-name"
export CNBLOGS_TOKEN="the-metaweblog-access-token"
```

or with a project-local `.blog-craft/cnblogs.json` (never commit it):

```json
{
  "blog": "your-blog-app",
  "username": "your-login-name",
  "token": "the-metaweblog-access-token"
}
```

3. Verify:

```bash
python "$SKILL_DIR/scripts/cnblogs.py" check
```

The check prints the endpoint, blogid, and categories. The token is masked.

## Input contract

```yaml
---
title: "文章标题"
summary: "摘要（可选）"
tags: [Python, 后端]
categories: [技术]
slug: "optional-slug"
date: "2026-12-14T10:00:00+08:00"
platforms:
  cnblogs:
    tags: [Python]
    categories: [技术]
---
正文...
```

- `title` is required unless the body starts with an H1 (then the H1 is used and removed from the body) or the file name is acceptable.
- `[Markdown]` is added automatically so Cnblogs renders the raw Markdown, including code fences and tables.
- Local images (`./images/x.png`, `C:/.../x.png`) are uploaded through `metaWeblog.newMediaObject` and the Markdown links are rewritten to the returned URLs. Uploads are cached by content hash under `.blog-craft/cache/`.
- Remote image URLs are left unchanged.
- `summary` becomes `mt_excerpt`; `slug` becomes `wp_slug`; `tags` becomes `mt_keywords`.

## Commands

```bash
# Parse and print without network calls
python "$SKILL_DIR/scripts/cnblogs.py" post post.md --dry-run

# Create a draft (default)
python "$SKILL_DIR/scripts/cnblogs.py" post post.md

# Create and publish immediately
python "$SKILL_DIR/scripts/cnblogs.py" post post.md --publish

# Update an existing post; exactly one of --draft / --publish is required
python "$SKILL_DIR/scripts/cnblogs.py" update post.md --post-id 12345 --draft
python "$SKILL_DIR/scripts/cnblogs.py" update post.md --post-id 12345 --publish

# List categories
python "$SKILL_DIR/scripts/cnblogs.py" categories
```

Useful flags: `--config`, `--blog`, `--username`, `--token`, `--endpoint`, `--json`, `--force`, `--no-upload-images`, `--allow-missing-images`.

`--json` emits a stable object with `postid`, `draft`, `edit_url`, and `public_url`.

## Behavior

- New posts are drafts unless `--publish` is passed.
- Before creating a post, the script checks the latest 20 posts for the same title. A match returns exit code 4 and prints the existing `postid` / edit URL. Use `update`, or `--force` to create a duplicate intentionally.
- Cnblogs does not allow a published post to be saved back as a draft. `update` therefore requires an explicit `--draft` or `--publish`.
- Cnblogs rate-limits rapid new posts. Leave roughly 60 seconds between new posts.
- The edit URL is `https://i.cnblogs.com/EditPosts.aspx?postid=<id>`; the public URL is `https://www.cnblogs.com/<blog>/p/<id>.html`.

## Safety

- Treat the MetaWeblog token like a password. Do not print it, paste it into chat, or commit it.
- Draft first. Get explicit user confirmation before `--publish`.
- Do not retry a failed create blindly; the first call may have succeeded. Check the edit URL or recent posts.
- If an image upload fails, fix the path/format instead of bypassing it with `--allow-missing-images`.

## Troubleshooting

- `用户名或密码错误`: you used the login password instead of the MetaWeblog access token, or the token was revoked.
- `getUsersBlogs returned no blogs`: the blog app name or username is wrong.
- Image upload failed: check that the file exists and is an image; leave `--no-upload-images` only for posts that already use remote URLs.
- `published post can not be saved as draft`: update it with `--publish`, or create a new draft with a different title.
- Network/SSL errors: check the endpoint and your network; do not disable SSL verification.

## Reference

MetaWeblog methods, fields, categories, and image upload details: [references/metaweblog.md](references/metaweblog.md).
