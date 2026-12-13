# 掘金 (Juejin) publishing reference

> Commands assume `SKILL_DIR` points to the `juejin-publish` skill directory.

## URLs

- Login: `https://juejin.cn/login`
- New draft editor: `https://juejin.cn/editor/drafts/new`
- Creator center: `https://juejin.cn/user/center`
- Draft list (verify in the avatar menu): `https://juejin.cn/user/center/drafts`

The editor redirects to `/login?to=...` when the session is missing. If that happens, stop and hand the browser to the user.

## Login

The login page offers phone verification code, 微信, and GitHub. Let the user complete it. Then save state:

```bash
"$PWCLI" --session blog state-save .blog-craft/auth/juejin.json
```

## Editor layout

- Title input: top of the editor, placeholder contains 输入文章标题.
- Body: ByteMD/CodeMirror Markdown editor; it accepts pasted Markdown and renders a preview.
- Top bar: 发布 and 存草稿.
- Publish dialog: 分类 (required), 标签 (usually up to 5), 摘要, 封面, 原创声明, and publish/schedule controls.
- The editor autosaves; do not close the tab until the draft is visibly saved.

Use `snapshot` and `find` after the editor loads; the toolbar changes between versions.

## Draft workflow

1. Open the editor.
2. If redirected to login, stop.
3. Fill the title from `post.json` (`platform.title`).
4. Click inside the Markdown editor body. Paste `body.md`:
   ```bash
   powershell -NoProfile -ExecutionPolicy Bypass -File \
     "$SKILL_DIR/scripts/clipboard.ps1" \
     -Path .blog-craft/out/<slug>/body.md
   ```
   ```bash
   "$PWCLI" press Control+V
   "$PWCLI" snapshot
   ```
5. Verify headings, code fences, and lists in the preview pane. If paste did nothing, click the body again and retry.
6. Add `platform.tags` (usually up to 5). Choose `platform.category`; if it is not in the list, pick the closest visible category and tell the user.
7. Click 存草稿. Wait for the success toast.
8. Open the avatar menu -> 草稿 (or `/user/center/drafts`) and confirm the title exists.

## Publish workflow

Only after the user explicitly confirms:

1. Click 发布.
2. Snapshot the publish dialog.
3. Fill category, tags, summary, cover, and 原创声明 as needed.
4. Click the final 发布 button in the dialog.
5. Wait for the success dialog and click 查看文章, or capture the post URL from the page.
6. Verify the post is visible on the user's article list.

## Common issues

- Login redirect: treat as a stop condition; do not attempt credentials.
- Category required: the publish dialog blocks until a category is selected.
- Tag limit: keep 5 or fewer; extra tags may be dropped.
- Draft not saved: wait for the toast and verify in the draft list before navigating away.
- Duplicate draft: check the draft list before retrying.
- Paste rendered as plain text: switch the editor to Markdown mode if a toggle exists, then paste again.
- Anti-bot or captcha: stop automation and let the user interact.
