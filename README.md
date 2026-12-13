# blog-craft

用通用 Agent Skills 把 Markdown 发布到中文技术平台：博客园、CSDN、掘金、知乎、微信公众号。

默认先存草稿；公开或群发动作必须得到明确确认。微信公众号只创建草稿，发布留在公众平台后台完成。

## 兼容性

核心是通用的 `SKILL.md` + `scripts/`，不绑定特定 Agent。任何能加载 `SKILL.md` 并执行 Python/Node 脚本的运行时都可以使用，例如 Codex、Qwen Code 等。`agents/openai.yaml` 只是可选的 UI 元数据，其他运行时可以忽略。

## 技能

| 技能 | 平台 | 发布方式 | 默认行为 |
|---|---|---|---|
| `cnblogs-publish` | 博客园 | MetaWeblog XML-RPC | 草稿 |
| `csdn-publish` | CSDN | Playwright 真实浏览器 | 草稿 |
| `juejin-publish` | 掘金 | Playwright 真实浏览器 | 草稿 |
| `zhihu-publish` | 知乎 | Playwright 富文本编辑器 | 草稿 |
| `wechat-mp-publish` | 微信公众号 | 官方 `draft/add` API | 仅草稿 |

## 环境要求

- Python 3.10+
- Node.js 18+（浏览器技能和公众号技能内置了 `marked` 转换器）
- Playwright CLI（浏览器类技能，`@playwright/cli`）
- Python 依赖：

```bash
python -m pip install -r requirements.txt
```

## 安装

### 安装到某个项目（推荐）

```bash
python ~/.agents/skills/skill-installer/scripts/install-skill-from-github.py \
  --repo wosledon/blog-craft \
  --path skills/cnblogs-publish \
         skills/csdn-publish \
         skills/juejin-publish \
         skills/zhihu-publish \
         skills/wechat-mp-publish \
  --dest "<your-project>/.agents/skills"
```

只装一个平台就只传对应的 `--path`。上面的命令以 Codex 的 `skill-installer` 为例；如果使用 Codex 默认技能目录，可以省略 `--dest`（默认 `~/.codex/skills`）。其他运行时把 `--dest` 换成对应的技能目录，或者直接把 `skills/<name>` 复制过去。

### 在本仓库内开发

```powershell
powershell -ExecutionPolicy Bypass -File scripts/link-skills.ps1
```

脚本会创建 `.agents/skills/<name>` 目录联接（junction），指向 `skills/<name>`。这样支持项目级技能发现的 Agent（例如 Codex、Qwen Code）能发现技能，同时不会复制出第二份文件；其他运行时按自己的技能目录约定放置即可。Unix 环境用 `scripts/link-skills.sh`。

### 手动安装

把 `skills/<name>` 复制到该运行时的技能目录，例如 Codex 的 `~/.codex/skills/<name>`、Qwen Code 的 `~/.agents/skills/<name>`，或项目的 `.agents/skills/<name>`。

## 配置

### 博客园

```bash
export CNBLOGS_BLOG="your-blog-app"
export CNBLOGS_USERNAME="your-name"
export CNBLOGS_TOKEN="metaweblog-token"
```

或使用 `.blog-craft/cnblogs.json`：

```json
{
  "blog": "your-blog-app",
  "username": "your-name",
  "token": "metaweblog-token"
}
```

### 微信公众号

```bash
export WECHAT_MP_APPID="wx..."
export WECHAT_MP_SECRET="..."
export WECHAT_MP_AUTHOR="作者名"
```

或使用 `.blog-craft/wechat.json`：

```json
{
  "appid": "wx...",
  "secret": "...",
  "author": "作者名"
}
```

### 浏览器平台

首次使用先登录并保存状态：

```bash
export PWCLI="$HOME/.agents/skills/playwright/scripts/playwright_cli.sh"
"$PWCLI" --session blog open https://mp.csdn.net/ --headed
"$PWCLI" --session blog state-save .blog-craft/auth/csdn.json
```

把 URL 换成掘金/知乎的登录页和对应的状态文件。状态文件包含 Cookie，不要提交。

## 文章格式

```yaml
---
title: "文章标题"
summary: "一句话摘要"
tags: [Python, 后端]
categories: [后端]
cover: "./cover.png"
canonical: "https://example.com/post"
platforms:
  csdn:
    tags: [Python, CSDN]
    category: 后端开发
    type: original
  juejin:
    tags: [Python, 掘金]
    category: 后端
  zhihu:
    column: "我的专栏"
    topics: [Python]
  cnblogs:
    categories: [技术]
  wechat:
    title: "更短的公众号标题"
    need_open_comment: 0
---
正文...
```

完整示例见 [`examples/post.md`](examples/post.md)。

## 安全

- 默认草稿；发布前必须得到明确确认。
- 公众号只创建草稿，不调用 `freepublish/submit`。
- 浏览器技能不处理密码或验证码，登录由用户在浏览器里完成。
- Token、AppSecret、Cookie 只放在环境变量或 `.blog-craft/`，不要提交。
- 平台 UI 可能变化；技能会先快照，再用中文标签定位。遇到未知界面时应停下来让用户处理。

## 已验证范围

- 博客园：本地 XML-RPC mock 端到端测试（草稿/发布/更新、图片上传、重复标题检测、缓存）。
- 公众号：本地 HTTP mock 端到端测试（Token 缓存、图片压缩、封面、`draft/add` 参数）。
- 浏览器平台：验证到登录页和剪贴板粘贴链路；真实登录后的发布需要你的账号，平台改版时可能需要调整选择器。

## 第三方与许可

- `marked` 以 MIT 许可证内置在 `skills/*/scripts/vendor/`，见 `LICENSE.marked`。
- PyYAML、Pillow 通过 pip 安装。
- 本项目使用 MIT 许可证，见 [`LICENSE`](LICENSE)。
