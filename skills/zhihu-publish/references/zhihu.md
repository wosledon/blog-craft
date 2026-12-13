# 知乎 (Zhihu) publishing reference

> Commands assume `SKILL_DIR` points to the `zhihu-publish` skill directory.

## URLs

- Login: `https://www.zhihu.com/signin`
- Article editor: `https://zhuanlan.zhihu.com/write`
- Creator center: `https://www.zhihu.com/creator`
- Content management (verify the current path): `https://www.zhihu.com/creator/manage/creation/all`

`/write` redirects to `/signin?next=...` when the session is missing. If that happens, stop and hand the browser to the user.

## Login

知乎 supports phone/email password, 微信, QQ, and 微博. It may also show a captcha or slider. Let the user complete it. Then save state:

```bash
"$PWCLI" --session blog state-save .blog-craft/auth/zhihu.json
```

## Editor layout

- Title input: top of the editor.
- Body: rich-text editor, not a Markdown source editor. Markdown pasted as plain text stays plain text.
- Toolbar: may include 导入 for importing a document. Check the “更多” menu if it is not visible.
- Top-right 发布 button opens a dialog for 专栏, 话题, and 声明.
- 知乎 autosaves drafts. A “保存草稿” action may appear in the publish dialog or the editor menu.

Use `snapshot` and `find` after the editor loads.

## Draft workflow

1. Open the editor.
2. If redirected to sign-in, stop.
3. Fill the title from `post.json` (`platform.title`).
4. Insert the body using one of these strategies:
   - **Markdown paste**: copy `body.md`, click the body, `press Control+V`. If headings or emphasis stay as literal `#`/`**`, undo (`Control+Z`) and use rich HTML.
   - **Rich HTML paste** (preferred): open the prepared preview in a new tab, copy the rendered article, switch back, click the body, and paste.
   - **Import**: if the toolbar offers 导入, use it with `body.md` or the rendered HTML and follow the import dialog.
5. Rich HTML paste commands:
   ```bash
   "$PWCLI" tab-new file:///E:/repos/blog-craft/.blog-craft/out/<slug>/preview.html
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
   - If the editor shows 保存草稿, use it.
   - Otherwise rely on autosave, then open the creator center -> 内容管理 -> 草稿 and confirm the title exists.
8. Do not click the final 发布 button unless the user explicitly asks to publish.

## Publish workflow

Only after the user explicitly confirms:

1. Click 发布.
2. Snapshot the dialog.
3. Select a 专栏. If none exists, ask the user whether to create one; do not invent a column name.
4. Add 1–3 topics (`platform.topics`).
5. Choose the declaration (原创/转载) consistent with `canonical`.
6. Click the final 发布 button.
7. Wait for the success state and capture the article URL.
8. Verify the article appears in the creator center.

## Images and links

- Local `file://` images display in the preview but do not upload to 知乎. For a real post, use remote image URLs or upload images manually in the editor.
- External links may be converted to cards or stripped. Use `canonical` in the source metadata for attribution.
- `preview.html` is sanitized before writing: scripts, iframes, inline event handlers, and `javascript:` URLs are removed.

## Common issues

- Sign-in redirect, captcha, or slider: stop and let the user interact. Do not automate credentials.
- Markdown stays literal: use rich HTML paste.
- Clipboard paste does nothing: click inside the body first; try `Shift+Insert`.
- Publish blocked: a column or topic is missing. Ask the user to choose or create one.
- Draft not visible: check creator center -> 内容管理 -> 草稿; 知乎 may take a moment to autosave.
- Duplicate draft: check the draft list before retrying.
- Anti-bot: use a headed browser, avoid rapid navigation, and pause on unusual dialogs.
