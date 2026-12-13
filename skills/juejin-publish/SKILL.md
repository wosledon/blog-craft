---
name: juejin-publish
description: "Publish or draft Markdown posts to 掘金 (Juejin) through its real web editor with Playwright. Use when the user asks to 发文章到掘金, 同步文章到掘金, save a 掘金 draft, log in to the 掘金 editor, or verify a 掘金 post. Covers frontmatter preparation, login-state handling, Markdown paste, category/tags, draft-first safety, and verification."
---

# 掘金发布

Publish Markdown to 掘金 through the real web editor with Playwright. Draft first; click the final 发布 button only after the user explicitly confirms.

## Prerequisites

- Playwright CLI from the `playwright` skill.
- Python 3 with PyYAML, and Node.js for the bundled Markdown converter.
- A logged-in 掘金 session. The user completes phone/微信/GitHub login; never ask for or type a password.

## Paths

```bash
SKILL_DIR="${SKILL_DIR:-$HOME/.agents/skills/juejin-publish}"
export PWCLI="$HOME/.agents/skills/playwright/scripts/playwright_cli.sh"
```

Adjust `SKILL_DIR` if the skill is installed elsewhere.

## Prepare the post

```bash
python "$SKILL_DIR/scripts/prepare_post.py" post.md --platform juejin
```

This writes `.blog-craft/out/<slug>/`:

- `body.md` — paste-ready Markdown
- `preview.html` — sanitized HTML preview
- `post.json` — resolved title, summary, tags, category, and warnings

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
  juejin:
    title: "可选的掘金标题"
    tags: [Python, 掘金]
    category: 后端
---
正文...
```

The category should match one of the visible 掘金 categories (for example 后端, 前端, Android, iOS, 人工智能, 开发工具, 代码人生, 阅读). If it does not, pick the closest one in the publish dialog and tell the user.

## Login

```bash
"$PWCLI" --session blog open https://juejin.cn/ --headed
# The user completes phone code / 微信 / GitHub login.
mkdir -p .blog-craft/auth
"$PWCLI" --session blog state-save .blog-craft/auth/juejin.json
```

On a fresh session, load the saved state before opening the editor:

```bash
"$PWCLI" --session blog state-load .blog-craft/auth/juejin.json
```

State files contain cookies. Keep them under `.blog-craft/` and never commit them.

## Draft workflow

1. Open `https://juejin.cn/editor/drafts/new`.
2. If redirected to `/login?to=...`, stop and hand the browser to the user.
3. Fill the title from `post.json` (`platform.title`).
4. Click inside the Markdown editor body and paste:

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File \
  "$SKILL_DIR/scripts/clipboard.ps1" \
  -Path .blog-craft/out/<slug>/body.md
```

```bash
"$PWCLI" press Control+V
"$PWCLI" snapshot
```

5. Verify the preview pane shows headings, code fences, lists, and images.
6. Add up to 5 tags from `platform.tags` and choose `platform.category`.
7. Click 存草稿 and wait for the success toast.
8. Open the avatar menu -> 草稿, or `https://juejin.cn/user/center/drafts`, and confirm the title exists.

If paste does nothing, click the body again and retry. If the editor treats pasted Markdown as plain text, switch it to Markdown mode and paste again.

## Publish

Only after the user explicitly confirms:

1. Click 发布.
2. Snapshot the publish dialog.
3. Fill category, tags, summary, cover, and 原创声明 as needed.
4. Click the final 发布 button inside the dialog.
5. Wait for the success dialog and click 查看文章, or capture the post URL.
6. Verify the post in the user's article list.

## Safety

- Draft first; publishing is visible to others and hard to undo.
- Never enter passwords or solve captchas for the user.
- Re-snapshot after navigation or dialogs; refs go stale.
- Do not retry a publish click blindly; check the draft list first.
- Save screenshots to `output/playwright/juejin/` when debugging.
- If the editor UI changed, use `find` on visible Chinese labels and adapt.
- Do not commit `.blog-craft/`, auth state, cookies, or drafts.

## References

- 掘金-specific URLs, labels, and troubleshooting: [references/juejin.md](references/juejin.md)
- Shared Playwright mechanics: [references/browser-workflow.md](references/browser-workflow.md)
