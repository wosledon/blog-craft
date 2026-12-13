---
name: zhihu-publish
description: "Publish or draft Markdown posts to 知乎 (Zhihu) through its real rich-text article editor with Playwright. Use when the user asks to 发文章到知乎, 同步文章到知乎, save a 知乎 draft, log in to the 知乎 editor, or verify a 知乎 article. Covers frontmatter preparation, rich HTML paste, column/topics, draft-first safety, and verification."
---

# 知乎发布

Publish Markdown to 知乎 through the real rich-text article editor with Playwright. Draft first; click the final 发布 button only after the user explicitly confirms.

## Prerequisites

- Playwright CLI from the `playwright` skill.
- Python 3 with PyYAML, and Node.js for the bundled Markdown converter.
- A logged-in 知乎 session. The user completes phone/email/微信/QQ login and any captcha; never ask for or type a password.

## Paths

```bash
SKILL_DIR="${SKILL_DIR:-$HOME/.agents/skills/zhihu-publish}"
export PWCLI="$HOME/.agents/skills/playwright/scripts/playwright_cli.sh"
```

Adjust `SKILL_DIR` if the skill is installed elsewhere.

## Prepare the post

```bash
python "$SKILL_DIR/scripts/prepare_post.py" post.md --platform zhihu
```

This writes `.blog-craft/out/<slug>/`:

- `body.md` — source Markdown
- `preview.html` — sanitized HTML for rich-text paste
- `post.json` — resolved title, summary, column, topics, and warnings

知乎's editor is rich text, not a Markdown source editor. Prefer the rich HTML paste flow below.

## Input contract

```yaml
---
title: "文章标题"
summary: "一句话摘要"
tags: [Python, 后端]
canonical: "https://example.com/post"
platforms:
  zhihu:
    title: "可选的知乎标题"
    column: "我的专栏"
    topics: [Python, 编程]
---
正文...
```

`column` should be an existing 知乎 column. If it is missing or does not exist, ask the user whether to create one; do not invent a column name. `topics` are added in the publish dialog, usually up to 3.

## Login

```bash
"$PWCLI" --session blog open https://zhuanlan.zhihu.com/write --headed
# The user completes login and any captcha/slider.
mkdir -p .blog-craft/auth
"$PWCLI" --session blog state-save .blog-craft/auth/zhihu.json
```

If the editor redirects to `/signin?next=...`, stop and hand the browser to the user. On a fresh session, load the saved state first:

```bash
"$PWCLI" --session blog state-load .blog-craft/auth/zhihu.json
```

State files contain cookies. Keep them under `.blog-craft/` and never commit them.

## Draft workflow

1. Open `https://zhuanlan.zhihu.com/write`.
2. If redirected to sign-in, stop.
3. Fill the title from `post.json` (`platform.title`).
4. Insert the body using one of these strategies:
   - **Markdown paste first**: copy `body.md`, click the body, `press Control+V`. If headings stay literal (`#`, `**`), undo with `Control+Z` and use rich HTML.
   - **Rich HTML paste (preferred)**: open `preview.html` in a new tab, copy the rendered article, switch back, click the body, and paste.
   - **Import**: if the toolbar has 导入, use it with `body.md` or the rendered HTML and follow the dialog.
5. Rich HTML paste commands:

```bash
"$PWCLI" tab-new "file:///E:/repos/blog-craft/.blog-craft/out/<slug>/preview.html"
"$PWCLI" tab-list
"$PWCLI" tab-select <preview-tab>
"$PWCLI" press Control+A
"$PWCLI" press Control+C
"$PWCLI" tab-select <editor-tab>
"$PWCLI" click <body-ref>
"$PWCLI" press Control+V
"$PWCLI" snapshot
```

6. Verify headings, code blocks, lists, and at least one image in the editor.
7. Save as a draft:
   - Use 保存草稿 if the editor shows it.
   - Otherwise rely on autosave, then open the creator center -> 内容管理 -> 草稿 and confirm the title exists.
8. Do not click the final 发布 button unless the user explicitly asks to publish.

## Publish

Only after the user explicitly confirms:

1. Click 发布.
2. Snapshot the dialog.
3. Select a 专栏. If none exists, ask the user whether to create one.
4. Add 1–3 topics from `platform.topics`.
5. Choose the declaration (原创/转载) consistent with `canonical`.
6. Click the final 发布 button.
7. Wait for the success state and capture the article URL.
8. Verify the article in the creator center.

## Images and links

- Local `file://` images display in the preview but do not upload to 知乎. For a real post, use remote image URLs or upload images manually in the editor.
- External links may be converted to cards or stripped. Use `canonical` for attribution.
- `preview.html` is sanitized before writing: scripts, iframes, inline event handlers, and `javascript:` URLs are removed.

## Safety

- Draft first; publishing is visible to others and hard to undo.
- Never automate credentials, captchas, or sliders.
- Re-snapshot after navigation or dialogs; refs go stale.
- Do not retry a publish click blindly; check the draft list first.
- Save screenshots to `output/playwright/zhihu/` when debugging.
- If the editor UI changed, use `find` on visible Chinese labels and adapt.
- Do not commit `.blog-craft/`, auth state, cookies, or drafts.

## References

- 知乎-specific URLs, labels, and troubleshooting: [references/zhihu.md](references/zhihu.md)
- Shared Playwright mechanics: [references/browser-workflow.md](references/browser-workflow.md)
