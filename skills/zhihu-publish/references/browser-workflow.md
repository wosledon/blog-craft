# Playwright workflow for blog editors

## Wrapper

```bash
export PWCLI="${PWCLI:-$HOME/.agents/skills/playwright/scripts/playwright_cli.sh}"
```

Set `SKILL_DIR` to this skill's directory and keep it exported for the commands below:

```bash
SKILL_DIR="${SKILL_DIR:-$HOME/.agents/skills/zhihu-publish}"
```

Use a named session so login state and tabs stay together:

```bash
export PLAYWRIGHT_CLI_SESSION=blog
```

## Interaction loop

```bash
"$PWCLI" open <editor-url> --headed
"$PWCLI" snapshot
"$PWCLI" find "发布"
"$PWCLI" click e12
"$PWCLI" snapshot
```

Rules:

- Snapshot before using refs. Refs change after navigation, dialogs, tab switches, and editor mode changes.
- Prefer `find "中文标签"` to locate controls; it tolerates layout changes better than a saved ref.
- Use `--headed` for login and publishing. Headless browsers are more likely to hit anti-bot checks.
- Read the snapshot, not just the screenshot. Editor toolbars often hide controls behind “更多”.

## Login and state

```bash
"$PWCLI" --session blog open https://zhuanlan.zhihu.com/write --headed
# user scans the QR code or enters the verification code
"$PWCLI" --session blog snapshot
"$PWCLI" --session blog state-save .blog-craft/auth/zhihu.json
```

Restore in a later session:

```bash
"$PWCLI" --session blog state-load .blog-craft/auth/zhihu.json
"$PWCLI" --session blog goto https://zhuanlan.zhihu.com/write
```

Logout or reset a broken session:

```bash
"$PWCLI" --session blog delete-data
```

State files contain cookies. Never paste them into chat, commit them, or upload them.

## Markdown paste

1. Click inside the editor body. Do not rely on `focus` alone; a real click gives the page user activation.
2. Put the Markdown on the clipboard:

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File \
  "$SKILL_DIR/scripts/clipboard.ps1" \
  -Path .blog-craft/out/<slug>/body.md
```

3. Paste:

```bash
"$PWCLI" press Control+V
"$PWCLI" snapshot
```

4. Check that headings, code fences, and lists rendered. If the editor shows a “粘贴为纯文本” prompt, choose the option that preserves Markdown.

## Rich HTML paste

Use this as a fallback when Markdown paste fails, or when the editor is rich-text only.

1. Prepare a preview:

```bash
python "$SKILL_DIR/scripts/prepare_post.py" post.md --platform zhihu
```

2. Open the preview in a new tab and copy the rendered article:

```bash
"$PWCLI" tab-new file:///E:/path/to/project/.blog-craft/out/<slug>/preview.html
"$PWCLI" tab-list
"$PWCLI" tab-select <preview-tab>
"$PWCLI" press Control+A
"$PWCLI" press Control+C
```

3. Switch back to the editor tab, click the body, and paste:

```bash
"$PWCLI" tab-select <editor-tab>
"$PWCLI" click <body-ref>
"$PWCLI" press Control+V
"$PWCLI" snapshot
```

The preview converter strips `<script>`, `<iframe>`, inline event handlers, and `javascript:` URLs before writing `preview.html`.

## Verify before leaving

- Snapshot the editor and confirm the title, headings, code block, and at least one tag/category.
- Take a screenshot for the user:

```bash
"$PWCLI" screenshot
```

- Open the platform's content-management page and confirm the draft exists.
- Capture the draft or published URL. Do not report success based only on a toast message.

## Troubleshooting

- Redirected to login: pause and ask the user to sign in. Save state afterward.
- Ref not found: re-snapshot. The editor may have re-rendered.
- Paste did nothing: click directly inside the body, then paste again. On Windows, `Shift+Insert` is a fallback.
- Content appears as plain text: undo, then use the rich HTML paste flow or the editor's import feature.
- Publish dialog is blocking: snapshot the dialog, fill required fields, and confirm the buttons; do not press Escape blindly.
- Duplicate draft risk: before retrying, check the content-management page for the title.
- Anti-bot or captcha: stop automation and let the user interact with the browser.
