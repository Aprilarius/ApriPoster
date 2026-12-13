---
name: vk-api-autoposter
description: >-
  Best practices and implementation rules for fetching, filtering, and cleaning
  VKontakte wall posts (own and foreign public pages) via VK API v5.199 for ApriPoster.
---

# VK API Autoposter Skill (`v=5.199`)

Use this skill when implementing or modifying VK wall fetching, attachment filtering, text cleaning, or catch-up window logic in ApriPoster.

## 1. Fetching Posts (`wall.get`)
- **Endpoint:** `https://api.vk.com/method/wall.get`
- **API Version:** Always pass `v=5.199`.
- **Target identification:**
  - Numeric group/public IDs use negative `owner_id` (e.g., `-12345678`).
  - User pages use positive `owner_id`.
  - Screen names / URLs (`https://vk.com/my_public` or `my_public`) are resolved via `domain` parameter or `utils.resolveScreenName` once on source creation and cached as `owner_id`.
- **Rate limiting:** Enforce a shared async rate limiter (≤ 3 requests/sec per token) and exponential backoff on VK error codes `6` (Too many requests per second) and `29` (Rate limit reached).
- **Skip pinned posts:** Check `is_pinned == 1`. A pinned old post must not block newer posts or be re-imported repeatedly; process it normally against deduplication or skip pinned posts if configured, while never using a pinned post's timestamp to stop pagination.

## 2. Strict Content Filtering (Text & Photo Only)
Apply filters in this exact order before downloading any media or saving a `PostRecord`:
1. **Deduplication:** Check `(pipeline_id, owner_id, post_id)` in DB. If already seen (even if skipped/rejected earlier), ignore.
2. **Reposts:** If `"copy_history" in post` and `post["copy_history"]` is non-empty → **SKIP** (`skip_reason="repost"`).
3. **Ads:** If `post.get("marked_as_ads") == 1` → **SKIP** (`skip_reason="ad"`).
4. **Attachments Allowlist:**
   - Extract `attachments = post.get("attachments", [])`.
   - If any attachment has `att.get("type") != "photo"` → **SKIP** (`skip_reason=f"unsupported_attachment:{att.get('type')}"`).
   - If `attachments` is empty AND `not post.get("text", "").strip()` → **SKIP** (`skip_reason="empty"`).
5. **Text Filters (on raw/cleaned text):**
   - Stop-words / regex blacklist (case-insensitive).
   - External/VK link filter (if enabled on pipeline).
6. **Catch-up Safety Window:**
   - Only accept posts newer than `now - max_age_hours` (default `24h` on catch-up / manual fetch) and cap at `fetch_limit` (default `20` posts per `wall.get`).

## 3. Extracting Maximum-Resolution Photos
For each `att` where `att["type"] == "photo"`:
- Read `sizes = att["photo"].get("sizes", [])`.
- Prefer largest dimensions (`width * height`), or fallback by VK size type priority: `w` > `z` > `y` > `x` > `r` > `q` > `p` > `o` > `m` > `s`.
- Store the direct `url` (or download bytes in memory via `httpx.AsyncClient` when sending to Telegram if VK CDN URLs fail direct Telegram fetch).

## 4. Cleaning VK-Specific Text Artifacts
Clean text deterministically before preview/publishing:
- Replace VK mentions `[club123|Display Name]` and `[id123|Display Name]` → `Display Name` (or strip completely if configured).
- Strip group-bound hashtags: `#tag@group_name` → `#tag` (or remove entirely if configured).
- Optional tail-cutting: truncate everything from a configured stop-phrase (e.g., `"Подписывайся на"`).
- Normalize excessive blank lines (`\n{3,}` → `\n\n`) and trim leading/trailing whitespace.
