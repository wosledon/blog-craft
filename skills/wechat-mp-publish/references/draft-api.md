# WeChat Official Account draft API reference

Base URL: `https://api.weixin.qq.com`. All calls are server-side only.

## Endpoints used

| Purpose | Method | Endpoint |
|---|---|---|
| Access token | GET | `/cgi-bin/token?grant_type=client_credential&appid=APPID&secret=APPSECRET` |
| Upload an image used in article content | POST | `/cgi-bin/media/uploadimg?access_token=ACCESS_TOKEN` |
| Upload a permanent image (cover) | POST | `/cgi-bin/material/add_material?access_token=ACCESS_TOKEN&type=image` |
| Create a draft | POST | `/cgi-bin/draft/add?access_token=ACCESS_TOKEN` |
| Count drafts | GET | `/cgi-bin/draft/count?access_token=ACCESS_TOKEN` |
| Submit a draft for publishing | POST | `/cgi-bin/freepublish/submit?access_token=ACCESS_TOKEN` |

Official docs:

- Token: `https://developers.weixin.qq.com/doc/service/api/base/api_getaccesstoken.html`
- Article image upload: `https://developers.weixin.qq.com/doc/service/api/notify/message/api_uploadimage.html`
- Permanent material: `https://developers.weixin.qq.com/doc/service/api/material/permanent/api_addmaterial.html`
- Draft create: `https://developers.weixin.qq.com/doc/service/api/draftbox/draftmanage/api_draft_add.html`
- Draft count: `https://developers.weixin.qq.com/doc/service/api/draftbox/draftmanage/api_draft_count.html`
- Free publish: `https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_submit.html`

## Access token

- Response: `{"access_token": "...", "expires_in": 7200}`.
- Cache and reuse it; WeChat limits token calls.
- Refresh 5 minutes before expiry. Never expose the token in logs.

## Upload article image (`media/uploadimg`)

- `multipart/form-data` with field `media`.
- Formats: jpg, png.
- Size: under 1 MB.
- Does not consume the permanent material quota.
- Response: `{"url": "http://mmbiz.qpic.cn/...", "errcode": 0, "errmsg": "ok"}`.
- **Every image URL in article content must come from this endpoint.** External image URLs are filtered by WeChat.

## Upload cover (`material/add_material`)

- `type=image`, `multipart/form-data` with field `media`.
- Permanent image formats: bmp, png, jpeg, jpg, gif.
- Size: up to 10 MB.
- Response: `{"media_id": "...", "url": "..."}`.
- `media_id` is a permanent media ID and is what `thumb_media_id` expects.

## Create draft (`draft/add`)

Request body:

```json
{
  "articles": [
    {
      "article_type": "news",
      "title": "标题",
      "author": "作者",
      "digest": "摘要",
      "content": "<section>...</section>",
      "content_source_url": "https://example.com/post",
      "thumb_media_id": "PERMANENT_MEDIA_ID",
      "need_open_comment": 0,
      "only_fans_can_comment": 0
    }
  ]
}
```

Article fields:

| Field | Required | Limits / notes |
|---|---|---|
| `article_type` | No | `news` (default) or `newspic` |
| `title` | Yes | Max 32 characters |
| `author` | No | Max 16 characters |
| `digest` | No | Max 120 characters; defaults to the first ~54 characters of content |
| `content` | Yes | HTML; under 20,000 characters and under 1 MB; JavaScript is removed; image URLs must come from `uploadimg` |
| `content_source_url` | No | “阅读原文” URL; max 1 KB |
| `thumb_media_id` | Yes for `news` | Permanent image media ID |
| `need_open_comment` | No | `0` off (default), `1` on |
| `only_fans_can_comment` | No | `0` all (default), `1` fans only |
| `cover_info` | No | Optional crop percentages; `ratio` supports `2.35_1` and `1_1` for news |
| `image_info` | Required for `newspic` | Up to 20 permanent image media IDs |

Response: `{"media_id": "DRAFT_MEDIA_ID"}`.

## Publish restrictions

`freepublish/submit` takes `{"media_id": "DRAFT_MEDIA_ID"}` and returns a `publish_id`. It only submits a publish task; success is asynchronous and may still fail for originality review or platform review.

Since July 2025, personal accounts, unverified enterprise accounts, and accounts that cannot be verified lose access to `freepublish/submit`. This skill therefore creates drafts only; publish from the MP admin console.

## Error codes seen in practice

| Code | Meaning | Action |
|---|---|---|
| `40001` | Invalid credential / AppSecret | Check `WECHAT_MP_SECRET`; refresh token |
| `40013` | Invalid AppID | Check `WECHAT_MP_APPID` |
| `40007` | Invalid media_id | Re-upload the cover or omit `thumb_media_id` |
| `40164` | IP not in whitelist | Add the machine's public IP in 公众平台 -> 开发 -> 基本配置 |
| `45009` | API quota exceeded | Wait and reduce calls |
| `48001` | API unauthorized | The account type lacks the draft API permission |
| `53503` / `53504` / `53505` | Draft publish checks | Publish manually from the MP admin |

## Content notes

- WeChat strips `<style>` and many classes; use inline `style` attributes (the skill does this).
- External links in content may be stripped or made non-clickable; use `content_source_url` for the canonical link.
- Code blocks should wrap (`white-space: pre-wrap; word-break: break-all`) because WeChat does not provide comfortable horizontal scrolling on mobile.
- Keep images narrow enough for mobile; the skill caps very large images at 2400 px before compression.
