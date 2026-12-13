---
title: "blog-craft：把 Markdown 发到 5 个中文技术平台的通用 Agent 技能"
summary: "介绍 blog-craft 的设计、5 个独立技能、统一 frontmatter、默认草稿策略和安装方式。"
tags: [Agent Skills, Markdown, 自动化]
categories: [开源项目, 工具]
slug: "blog-craft-intro"
platforms:
  cnblogs:
    tags: [Agent Skills, Markdown, 自动化]
    categories: [开源项目, 工具]
---

写博客最麻烦的往往不是写，而是把同一篇 Markdown 发到不同平台：博客园、CSDN、掘金、知乎、公众号，每个平台的编辑器、标签、分类和草稿规则都不一样。

`blog-craft` 是一组通用 Agent Skills（`SKILL.md` 格式），可用于 Codex、Qwen Code 以及任何支持该格式的 Agent 运行时。目标是把这条发布链路收敛成一套可复用的流程：一次准备，按平台分发，默认先存草稿。

## 五个独立技能

项目没有做成一个“大而全”的脚本，而是按平台拆成 5 个独立技能：

| 技能 | 平台 | 发布方式 |
|---|---|---|
| `cnblogs-publish` | 博客园 | MetaWeblog XML-RPC |
| `csdn-publish` | CSDN | Playwright 驱动真实浏览器 |
| `juejin-publish` | 掘金 | Playwright 驱动真实浏览器 |
| `zhihu-publish` | 知乎 | Playwright 驱动富文本编辑器 |
| `wechat-mp-publish` | 微信公众号 | 官方 `draft/add` API |

这样每个技能都可以单独安装、单独维护。浏览器类技能各自内置了 Markdown 转换器、预览生成和剪贴板粘贴脚本，不会因为只装一个平台而缺依赖。技能格式是通用的 `SKILL.md`，`agents/openai.yaml` 只是可选的 UI 元数据，其他 Agent 可以忽略。

## 一套统一的文章格式

所有平台共用一份 YAML frontmatter：

```yaml
---
title: "文章标题"
summary: "一句话摘要"
tags: [Python, 后端]
categories: [工具]
canonical: "https://example.com/post"
platforms:
  cnblogs:
    categories: [开源项目]
  csdn:
    category: 开发工具
    tags: [Python, CSDN]
  juejin:
    category: 开发工具
  zhihu:
    column: "我的专栏"
    topics: [Python]
  wechat:
    title: "公众号短标题"
---
正文...
```

公共字段只写一次，平台差异放在 `platforms` 下面。比如公众号标题最多 32 个字，可以用 `platforms.wechat.title` 单独覆盖；知乎需要专栏和话题，也可以在这里声明。

## 默认草稿，发布需要确认

发布是不可逆、对外可见的操作，所以这些技能默认都先存草稿：

- 博客园脚本默认 `publish=False`，只有显式传 `--publish` 才会公开。
- CSDN、掘金、知乎走真实浏览器，点击最终“发布”前需要用户明确确认。
- 微信公众号只创建草稿，不调用 `freepublish/submit`。2025 年 7 月起，个人号和未认证账号已经失去该接口权限，发布留在公众号后台手动完成。

Token、AppSecret、Cookie 都只放在环境变量或 `.blog-craft/` 目录里，这个目录已经被 `.gitignore` 排除。

## 安装

从 GitHub 安装单个技能：

```bash
python ~/.agents/skills/skill-installer/scripts/install-skill-from-github.py \
  --repo wosledon/blog-craft \
  --path skills/cnblogs-publish \
  --dest "<your-project>/.agents/skills"
```

上面的命令以 Codex 的 `skill-installer` 为例；其他运行时直接把 `skills/<name>` 复制到自己的技能目录即可。

如果要装全部 5 个，把 `--path` 换成：

```text
skills/cnblogs-publish
skills/csdn-publish
skills/juejin-publish
skills/zhihu-publish
skills/wechat-mp-publish
```

在本仓库内开发时，可以运行 `scripts/link-skills.ps1` 创建 `.agents/skills` 目录联接，让支持项目级技能发现的 Agent（例如 Codex、Qwen Code）直接发现技能，同时不复制第二份文件；其他运行时按自己的技能目录约定放置即可。

## 当前状态

博客园和公众号的 API 链路已经用本地 mock 服务做过端到端测试，包括草稿、发布、更新、图片上传和参数校验。浏览器链路验证到登录页和剪贴板粘贴，真实账号发布还需要逐个平台跑一遍。

仓库地址：

```text
https://github.com/wosledon/blog-craft
```

如果你也在维护多平台博客，欢迎直接拿去改。下一步我打算补上真实账号的发布测试记录，以及一个更完整的跨平台同步示例。
