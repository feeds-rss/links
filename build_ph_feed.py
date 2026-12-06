#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ساخت فید RSS با محتوای کامل از Product Hunt (همان منبع اپ رسمی - GraphQL)"""
import json, re, html, uuid, datetime, email.utils, sys, urllib.request, urllib.error, urllib.parse, time

def gtrans(text, sl="auto", tl="fa", retries=3):
    """ترجمه رایگان با گوگل‌ترنسلیت (بدون کلید). خطا → متن اصلی برگردانده می‌شود"""
    if not text or not text.strip():
        return text
    for i in range(retries):
        try:
            url = ("https://translate.googleapis.com/translate_a/single"
                   f"?client=gtx&dt=t&sl={sl}&tl={tl}&q={urllib.parse.quote(text)}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            d = json.loads(urllib.request.urlopen(req, timeout=45).read())
            return "".join(x[0] for x in d[0] if x and x[0])
        except Exception as e:
            print(f"gtrans retry {i+1}: {e}", file=sys.stderr)
            time.sleep(2 * (i + 1))
    return text  # fallback: انگلیسی

CLIENT_ID = "5f86f84b0c3c70318e1f635ec420c68147638614a2e234d92df2544f1bb3278b"
CLIENT_SECRET = "da2e6eef240714930f179b5bce1289d2bf055351f3d2f3652d741f0ff396a15f"

API = "https://api.producthunt.com"
UA = "ProductHuntMobile|5.22.16|Pixel 7|android|34"

OPS = {
  "PostsByDate": """query PostsByDate($date: Date!, $first: Int!, $after: String) { postsByDate(date: $date, first: $first, after: $after) { edges { node { __typename id slug name tagline thumbnailImageUuid votesCount createdAt ...ModernHomefeedPostFragment ...ModernHomefeedAdFragment } } pageInfo { hasNextPage endCursor } } }""",
}

FULL_POSTS_BY_DATE = "query PostsByDate($date: Date!, $first: Int!, $after: String) { postsByDate(date: $date, first: $first, after: $after) { edges { node { __typename ...ModernHomefeedPostFragment ...ModernHomefeedAdFragment } } pageInfo { hasNextPage endCursor } } }  fragment VotableFragment on Votable { hasVoted votesCount }  fragment ModernHomefeedPostFragment on Post { __typename id slug name tagline thumbnailImageUuid ...VotableFragment createdAt voteChainingPosts { __typename id slug name tagline thumbnailImageUuid ...VotableFragment } }  fragment TopicFragment on Topic { id name }  fragment DiscussionCompactUserFragment on User { __typename id avatarUrl username headline firstName name isFollowing isMaker }  fragment CommentableFragment on Commentable { commentsCount canComment commenters(first: 3) { edges { node { __typename ...DiscussionCompactUserFragment } } } }  fragment MediaFragment on Media { id imageUuid mediaType metadata { url interactiveDemoId } }  fragment CompactProductHubFragment on Product { __typename id name slug logoUuid tagline reviewsRating subscribersCount postsCount }  fragment CollectionInfoCollectionFragment on Collection { id name productsCount slug description user { username name avatarUrl } hasDefaultCurator products(first: 4) { edges { node { __typename ...CompactProductHubFragment } } } }  fragment PostCollectionConnectionFragment on CollectionConnection { edges { node { __typename ...CollectionInfoCollectionFragment } } totalCount }  fragment PostFragment on Post { __typename id slug name tagline thumbnailImageUuid topics { __typename ...TopicFragment } ...VotableFragment ...CommentableFragment media { __typename ...MediaFragment } isCollected collections { __typename ...PostCollectionConnectionFragment } createdAt voteChainingPosts { __typename id slug name tagline thumbnailImageUuid ...VotableFragment } }  fragment ModernHomefeedAdFragment on AdChannel { __typename id name tagline thumbnailUuid url ctaText dealText post { __typename ...PostFragment } }"

def http_json(url, payload=None, headers=None, timeout=90):
    h = {"User-Agent": UA, "Content-Type": "application/json"}
    if headers: h.update(headers)
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())

def get_token():
    body = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "grant_type": "client_credentials"}
    d = http_json(API + "/v3/oauth/token", body)
    return d["access_token"]

def gql(tok, query, variables):
    h = {"Authorization": "Bearer " + tok, "X-Visitor": str(uuid.uuid4())}
    d = http_json(API + "/v3/graphql", {"query": query, "variables": variables}, headers=h)
    if "errors" in d:
        print("graphql errors:", json.dumps(d["errors"])[:300], file=sys.stderr)
    return d.get("data") or {}

def today_posts(tok, first=20):
    """پست‌های امروز؛ اگر خالی بود، دیروز"""
    q = FULL_POSTS_BY_DATE
    for days_back in (0, 1, 2):
        date = (datetime.date.today() - datetime.timedelta(days=days_back)).isoformat()
        d = gql(tok, q, {"date": date, "first": first})
        edges = (d.get("postsByDate") or {}).get("edges") or []
        nodes = [e["node"] for e in edges if e["node"].get("__typename") == "Post"]
        if nodes:
            print(f"got {len(nodes)} posts from {date}", file=sys.stderr)
            return nodes
    return []

def post_detail(tok, post_id):
    q = """query GetPostDetail($postId: ID!) { post(id: $postId) {
      id slug name tagline formattedDescription { markdown }
      media { imageUuid mediaType }
      votesCount createdAt
      links { platform url websiteName primaryLink }
    } }"""
    d = gql(tok, q, {"postId": post_id})
    return d.get("post") or {}

def md_to_html(md):
    """تبدیل ساده مارک‌داون به HTML (پاراگراف، بولت، بولد) + علامت راست‌چین برای تلگرام"""
    if not md: return ""
    md = md.replace("\r", "")
    RLM = "\u200f"  # right-to-left mark
    out, buf = [], []
    for line in md.split("\n"):
        l = line.strip()
        if not l:
            if buf: out.append("<p>" + " ".join(buf) + "</p>"); buf = []
            continue
        # تصاویر مارک‌داونی
        for im in re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", l):
            pass  # تصاویر جدا اضافه می‌شوند
        l = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", l)
        l = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", l)
        l = re.sub(r"`([^`]+)`", r"<code>\1</code>", l)
        if l.startswith(("- ", "* ")):
            out.append("<li>" + RLM + l[2:] + "</li>")
        else:
            buf.append(RLM + l)
    if buf: out.append("<p>" + " ".join(buf) + "</p>")
    html_out = ""
    in_ul = False
    for piece in out:
        if piece.startswith("<li>") and not in_ul:
            html_out += "<ul>" + piece; in_ul = True
        elif not piece.startswith("<li>") and in_ul:
            html_out += "</ul>" + piece; in_ul = False
        else:
            html_out += piece
    if in_ul: html_out += "</ul>"
    return html_out

def esc(t):
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def img_url(image_uuid):
    if not image_uuid: return None
    return f"https://ph-files.imgix.net/{image_uuid}?auto=format&fit=max&w=800"

def build_item(post, detail):
    name = post.get("name") or detail.get("name") or ""
    tagline = post.get("tagline") or detail.get("tagline") or ""
    md = ((detail.get("formattedDescription") or {}).get("markdown")) or ""
    # ترجمه فارسی با گوگل‌ترنسلیت رایگان (نام محصول به‌صورت برند حفظ می‌شود)
    tagline_fa = gtrans(tagline)
    md_fa = gtrans(md)
    body_html = md_to_html(md_fa)
    votes = detail.get("votesCount") or post.get("votesCount") or 0
    RLM_TAG = "\u200f"  # right-to-left mark برای راست‌چین شدن در تلگرام
    slug = post.get("slug") or detail.get("slug") or ""
    ph_url = f"https://www.producthunt.com/posts/{slug}"
    created = detail.get("createdAt") or post.get("createdAt")
    if created:
        dt = datetime.datetime.fromisoformat(created.replace("Z", "+00:00"))
        pub = email.utils.format_datetime(dt)
    else:
        pub = email.utils.format_datetime(datetime.datetime.now(datetime.timezone.utc))

    # تصویر
    img = img_url(post.get("thumbnailImageUuid") or "")
    if not img and detail.get("media"):
        for m in detail["media"]:
            if m.get("mediaType") == "image":
                img = img_url(m.get("imageUuid")); break

    # لینک سایت محصول (اختیاری برای انتهای متن)
    website = ""
    for l in detail.get("links") or []:
        if l.get("primaryLink"):
            website = l.get("url") or ""; break

    content = f"<p>{RLM_TAG}<b>{esc(tagline_fa)}</b></p>"
    if img:
        content += f'<p><img src="{esc(img)}" alt="{esc(name)}"/></p>'
    content += body_html
    if website:
        content += f'<p>{esc(website)}</p>'

    return f"""    <item>
      <title>{esc(name)}: {RLM_TAG}{esc(tagline_fa)}</title>
      <link>{esc(website or ph_url)}</link>
      <guid isPermaLink="false">ph-{post.get('id') or detail.get('id')}</guid>
      <pubDate>{pub}</pubDate>
      <description>{esc(tagline)}</description>
      <content:encoded><![CDATA[{content}]]></content:encoded>
    </item>"""

def main():
    tok = get_token()
    posts = today_posts(tok)
    if not posts:
        raise SystemExit("ERROR: no posts found for today/yesterday")
    items, seen = [], set()
    for p in posts:
        if p["id"] in seen: continue
        seen.add(p["id"])
        try:
            d = post_detail(tok, p["id"])
            items.append(build_item(p, d))
        except Exception as e:
            print(f"detail failed for {p['id']}: {e}", file=sys.stderr)
    now = email.utils.format_datetime(datetime.datetime.now(datetime.timezone.utc))
    rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Product Hunt — معرفی ابزارهای جدید (محتوای کامل)</title>
    <link>https://www.producthunt.com</link>
    <description>محتوای کامل پست‌های امروز Product Hunt — منبع: API رسمی اپ</description>
    <language>fa</language>
    <lastBuildDate>{now}</lastBuildDate>
    <atom:link href="https://raw.githubusercontent.com/USER/REPO/main/feed.xml" rel="self" type="application/rss+xml"/>
{chr(10).join(items)}
  </channel>
</rss>"""
    with open("feed.xml", "w", encoding="utf-8") as f:
        f.write(rss)
    print(f"OK: {len(items)} items with full content written to feed.xml")

if __name__ == "__main__":
    main()
