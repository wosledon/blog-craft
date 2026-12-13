# 博客园 MetaWeblog reference

## Endpoint and authentication

- Endpoint: `https://rpc.cnblogs.com/metaweblog/<blog-app>`
- `<blog-app>`: the last path segment of the blog URL, e.g. `https://www.cnblogs.com/stulzq/` -> `stulzq`.
- Username: the Cnblogs login username.
- Password: the **MetaWeblog access token** created in the blog admin, not the login password.
- Endpoint and token are both shown in the blog admin settings.

XML-RPC uses HTTPS. Keep certificate verification enabled.

## Methods used

| Method | Arguments | Returns |
|---|---|---|
| `blogger.getUsersBlogs` | `appkey, username, token` | list of blog structs (`blogid`, `blogName`, `url`, ...) |
| `metaWeblog.getCategories` | `blogid, username, token` | list of categories (`categoryId`, `categoryName`, ...) |
| `metaWeblog.getRecentPosts` | `blogid, username, token, count` | recent post structs |
| `metaWeblog.newPost` | `blogid, username, token, struct, publish` | new postid |
| `metaWeblog.editPost` | `postid, username, token, struct, publish` | boolean |
| `metaWeblog.getPost` | `postid, username, token` | post struct |
| `metaWeblog.newMediaObject` | `blogid, username, token, media_struct` | `{ "url": "..." }` |

`appkey` for `getUsersBlogs` is the blog app name. The returned `blogid` is used for the other calls.

## Post struct

| Field | Type | Meaning |
|---|---|---|
| `title` | string | Post title |
| `description` | string | Body content. With `[Markdown]`, pass raw Markdown. |
| `categories` | string[] | Category names plus special markers |
| `mt_keywords` | string | Comma-separated tags |
| `mt_excerpt` | string | Optional summary/excerpt |
| `wp_slug` | string | Optional URL slug |
| `dateCreated` | string | Optional ISO 8601 date |

`newPost` / `editPost` take a boolean `publish`: `false` saves an unpublished draft, `true` publishes.

## Categories and special markers

Cnblogs interprets bracket markers in the category list:

- `[Markdown]` — render the body as Markdown. Add it for every Markdown post.
- `[发布至博客园首页]` — request the homepage list (随笔 only).
- `[发布为文章]`, `[发布为日记]`, `[发布为新闻]` — choose the content type.
- `[随笔分类]...` — special draft/classification markers used by some clients.

Real category names are plain strings, for example `技术` or `Python`. Special markers can coexist with real categories. The script always adds `[Markdown]` and passes user categories through unchanged.

## Markdown rendering

Send raw Markdown in `description` and include `[Markdown]` in `categories`. Do not HTML-escape the body. Code fences, tables, and images are rendered by Cnblogs.

If a post appears with literal `#` or `**`, verify that `[Markdown]` is present in the category list.

## Image upload

`metaWeblog.newMediaObject` takes a struct:

```python
{
    "name": "blog-craft-<hash>-image.png",
    "type": "image/png",
    "bits": xmlrpc.client.Binary(data),
}
```

The response contains a `url`. Replace the local Markdown image path with that URL before calling `newPost`.

The script caches uploads by SHA-256 of the file content in `.blog-craft/cache/cnblogs-images.json`. Remote image URLs are not re-uploaded.

## Draft and publish behavior

- `publish=False` creates a draft visible in the Cnblogs draft box.
- `publish=True` publishes immediately.
- A published post cannot be saved back as a draft; Cnblogs returns an error such as `published post can not be saved as draft`.
- Drafts and published posts both have a postid; the admin edit URL is `https://i.cnblogs.com/EditPosts.aspx?postid=<id>`.

## Rate limits and duplicate checks

Cnblogs throttles rapid consecutive posts. Wait roughly 60 seconds between new posts. The script checks the latest 20 posts for an exact title match and returns exit code 4 when it finds one, to avoid accidental duplicates.

## Error handling

| Symptom | Likely cause |
|---|---|
| `用户名或密码错误` / fault on `getUsersBlogs` | Wrong username, blog app, or using the login password instead of the access token |
| Empty `getUsersBlogs` result | Blog app name mismatch |
| Fault on `newPost` | Invalid category, rate limit, or malformed struct |
| Fault on `newMediaObject` | Unsupported image type, oversized file, or invalid credentials |
| XML-RPC protocol error | Wrong endpoint; it must end in `/metaweblog/<blog-app>` |

Python's `xmlrpc.client.Fault` exposes `faultCode` and `faultString`. Do not disable SSL verification to work around certificate errors.
