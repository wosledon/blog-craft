# CSDN publishing reference

> Commands assume `SKILL_DIR` points to the `csdn-publish` skill directory.

## URLs

- Login / creator center: `https://mp.csdn.net/`
- New editor: `https://mp.csdn.net/mp_blog/creation/editor`
- Content management: `https://mp.csdn.net/mp_blog/manage/article`
- Legacy Markdown editor (fallback): `https://editor.csdn.net/md/`

The new editor opens even before login but shows a login layer over it. Snapshot for “登录可享更多权益” or a “登录” link; if present, stop and hand the browser to the user.

## Login

The login layer offers 微信登录, 验证码登录, and APP登录. Let the user choose one and finish. After the creator center loads, save state:

```bash
"$PWCLI" --session blog state-save .blog-craft/auth/csdn.json
```

## Editor layout

Text labels are more stable than CSS classes:

- Title input: placeholder contains 请输入文章标题, usually 5–100 characters.
- Editor mode: tabs or toolbar entries for 富文本 / Markdown.
- Body: the large editor below the title.
- Tags: 文章标签 / 添加文章标签, press Enter after each tag.
- Category: 文章分类 / 博客分类 / 专栏.
- Draft: 保存草稿.
- Publish: 发布文章.
- Import: 导入 in the toolbar may accept a local Markdown file.

Always `snapshot` or `find "标签"` after the editor loads; the layout changes between versions.

## Draft workflow

1. Open the editor.
2. Snapshot. If login is layered over the editor, stop.
3. Fill the title from `post.json` (`platform.title`).
4. Select the Markdown mode if the editor shows 富文本 / Markdown tabs.
5. Click inside the body editor, then paste `body.md`:
   ```bash
   powershell -NoProfile -ExecutionPolicy Bypass -File \
     "$SKILL_DIR/scripts/clipboard.ps1" \
     -Path .blog-craft/out/<slug>/body.md
   ```
   ```bash
   "$PWCLI" press Control+V
   "$PWCLI" snapshot
   ```
6. Verify headings, code fences, lists, and images rendered. If the paste appears as plain text, undo, switch to Markdown mode, and paste again.
7. Add tags from `platform.tags` (CSDN usually keeps up to 5).
8. Choose `platform.category` if it exists in the list.
9. Click 保存草稿. Wait for the success toast and snapshot.
10. Open the content management page and confirm the draft with the same title exists.

If paste fails, try the 导入 button: click it, then use:

```bash
"$PWCLI" upload .blog-craft/out/<slug>/body.md
```

Then confirm the import dialog and verify the content.

## Publish workflow

Only after the user explicitly confirms:

1. Click 发布文章.
2. Snapshot the publish dialog.
3. Check title, tags, category, type (原创/转载/翻译), summary, and cover.
4. Click the final 发布 button in the dialog (not the toolbar button).
5. Wait for the success page and capture the article URL.
6. Verify the post appears under 已发布 in content management.

## Common issues

- Login layer over the editor: do not try to dismiss it; ask the user to log in.
- Title rejection: CSDN requires roughly 5–100 characters. Use `platforms.csdn.title` to override.
- Missing tag or category: the publish dialog may block. Fill both.
- Paste did nothing: click the editor body first; use `Shift+Insert` as a fallback.
- Duplicate draft: check content management before retrying.
- Anti-bot or captcha: stop automation and let the user interact.
- Markdown mode missing: use the legacy editor URL or the 导入 feature.
