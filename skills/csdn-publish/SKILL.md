---
name: csdn-publish
description: "Publish or draft Markdown posts to CSDN through its real web editor with Playwright. Use when the user asks to 发文章到 CSDN, 同步文章到 CSDN, save a CSDN draft, log in to the CSDN editor, or verify a CSDN post. Covers frontmatter preparation, login-state handling, Markdown paste, tags/category, draft-first safety, and verification."
---

# CSDN 发布

Publish Markdown to CSDN through the real web editor with Playwright. Draft first; click the final 发布 button only after the user explicitly confirms.

## Prerequisites

- Playwright CLI from the `playwright` skill.
- Python 3 with PyYAML, and Node.js for the bundled Markdown converter.
- A logged-in CSDN session. The user completes QR/code login; never ask for or type a password.

## Paths

```bash
SKILL_DIR="${SKILL_DIR:-$HOME/.agents/skills/csdn-publish}"
export PWCLI="$HOME/.agents/skills/playwright/scripts/playwright_cli.sh"
```

Adjust `SKILL_DIR` if the skill is installed elsewhere.

## Prepare the post

```bash
python "$SKILL_DIR/scripts/prepare_post.py" post.md --platform csdn
```

This writes `.blog-craft/out/<slug>/`:

- `body.md` — paste-ready Markdown
- `preview.html` — sanitized HTML preview
- `post.json` — resolved title, summary, tags, category, type, and warnings

Read `post.json` before opening the editor. Local images are not uploaded by browser platforms; use remote image URLs or upload them manually in the editor.

## Input contract

```yaml
---
title: "文章标题"
summary: "一句话摘要"
tags: [Python, 后端]
categories: [后端]
cover: "https://example.com/cover.png"
canonical: "https://example.com/post"
platforms:
  csdn:
    title: "可选的 CSDN 标题"
    tags: [Python, CSDN]
    category: 后端开发
    type: original
---
正文...
```

`type` is usually `original`, `repost`, or `translated`. `category` should match a visible CSDN category; otherwise choose the closest one in the publish dialog.

## Login

```bash
"$PWCLI" --session blog open https://mp.csdn.net/ --headed
# The user completes 微信/验证码/APP login or a captcha.
mkdir -p .blog-craft/auth
"$PWCLI" --session blog state-save .blog-craft/auth/csdn.json
```

On a fresh session, load the saved state before opening the editor:

```bash
"$PWCLI" --session blog state-load .blog-craft/auth/csdn.json
```

State files contain cookies. Keep them under `.blog-craft/` and never commit them.

## Draft workflow

1. Open `https://mp.csdn.net/mp_blog/creation/editor`.
2. Snapshot. If a login layer covers the editor (“登录可享更多权益” or a 登录 link), stop and hand the browser to the user.
3. Fill the title from `post.json` (`platform.title`).
4. Switch to Markdown mode if the editor shows 富文本 / Markdown tabs.
5. Copy the body:

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File \
  "$SKILL_DIR/scripts/clipboard.ps1" \
  -Path .blog-craft/out/<slug>/body.md
```

6. Click inside the editor body, then paste:

```bash
"$PWCLI" press Control+V
"$PWCLI" snapshot
```

7. Verify headings, code fences, lists, and links in the rendering.
8. Add tags from `platform.tags` (CSDN usually keeps up to 5) and select `platform.category`.
9. Click 保存草稿. Wait for the success toast.
10. Open `https://mp.csdn.net/mp_blog/manage/article` and confirm the draft with the same title exists.

If paste fails, try the toolbar 导入 feature and upload `body.md`, or switch to Markdown mode and paste again.

## Publish

Only after the user explicitly confirms:

1. Click 发布文章.
2. Snapshot the publish dialog.
3. Check title, tags, category, type (原创/转载/翻译), summary, and cover.
4. Click the final 发布 button inside the dialog.
5. Wait for the success page and capture the article URL.
6. Verify the post under 已发布 in content management.

## Safety

- Draft first; publishing is visible to others and hard to undo.
- Never enter passwords or solve captchas for the user.
- Re-snapshot after navigation or dialogs; refs go stale.
- Do not retry a publish click blindly; check whether a draft or post already exists.
- Save screenshots to `output/playwright/csdn/` when debugging.
- If the editor UI changed, use `find` on visible Chinese labels and adapt; do not guess selectors.
- Do not commit `.blog-craft/`, auth state, cookies, or drafts.

## References

- CSDN-specific URLs, labels, and troubleshooting: [references/csdn.md](references/csdn.md)
- Shared Playwright mechanics: [references/browser-workflow.md](references/browser-workflow.md)
