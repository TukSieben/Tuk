import json
import re
import time
import urllib.request
from html import escape

ROLES_TV_USER = "tuk7"
TWITCH_GQL_URL = "https://gql.twitch.tv/gql"
TWITCH_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"
VERIFIED_BADGE_URL = "https://static-cdn.jtvnw.net/badges/v1/d12a2e27-16f6-41d0-ab77-b780518f00a3/2"


def fetch_json(url, data=None, headers=None):
    hdrs = {"User-Agent": "Mozilla/5.0"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_roles_tv_mods():
    items = []
    cursor = None
    for _ in range(15):
        url = f"https://roles.tv/api/stats/user/moderators/login/{ROLES_TV_USER}?per_page=100&include_inactive=true"
        if cursor:
            url += f"&after={cursor}"
        data = fetch_json(url)
        batch = data.get("data", [])
        items.extend(batch)
        cursor = data.get("cursor")
        if not cursor or not batch:
            break
        time.sleep(0.25)

    unique = {}
    for m in items:
        login = (m.get("login") or "").lower()
        if not login:
            continue
        if login not in unique or (m.get("active") and not unique[login].get("active")):
            unique[login] = m
    return list(unique.values())


def fetch_twitch_gql_details(logins):
    results = {}
    chunk_size = 80
    for i in range(0, len(logins), chunk_size):
        chunk = logins[i : i + chunk_size]
        payload = [
            {
                "operationName": "GetChannelDetails",
                "query": (
                    "query GetChannelDetails($logins: [String!]) { "
                    "users(logins: $logins) { "
                    "id login displayName profileImageURL(width: 300) "
                    "followers { totalCount } roles { isPartner } "
                    "} }"
                ),
                "variables": {"logins": chunk},
            }
        ]
        res = fetch_json(
            TWITCH_GQL_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Client-ID": TWITCH_CLIENT_ID,
                "Content-Type": "application/json",
            },
        )
        users = (res[0].get("data") or {}).get("users") or []
        for u in users:
            if u and u.get("login"):
                results[u["login"].lower()] = u
    return results


def main():
    print("Fetching moderator roles from roles.tv...")
    raw_mods = fetch_roles_tv_mods()

    candidates = [
        m for m in raw_mods if not m.get("isBanned") and (m.get("active") or m.get("isPartner"))
    ]
    logins = [m["login"].lower() for m in candidates]

    print(f"Fetching live Twitch GQL details for {len(logins)} channels...")
    gql_map = fetch_twitch_gql_details(logins)

    streamers = []
    for m in candidates:
        login = m["login"].lower()
        is_active = bool(m.get("active"))
        g = gql_map.get(login)
        if not g:
            continue
        is_partner = bool((g.get("roles") or {}).get("isPartner"))
        if not is_active and not is_partner:
            continue
        followers = (g.get("followers") or {}).get("totalCount")
        if followers is None:
            followers = m.get("followers") or 0
        avatar = g.get("profileImageURL") or (m.get("avatar") or "").replace("150x150.png", "300x300.png")
        display_name = g.get("displayName") or m.get("displayName") or g["login"]
        streamers.append(
            {
                "login": g["login"],
                "displayName": display_name,
                "followers": followers,
                "avatar": avatar,
                "isPartner": is_partner,
                "active": is_active,
            }
        )

    streamers.sort(key=lambda x: x["followers"], reverse=True)
    total_followers = sum(s["followers"] for s in streamers)
    millions_str = f"{total_followers / 1_000_000:.1f}M+"
    partner_count = sum(1 for s in streamers if s["isPartner"])

    badge_html = f' <img src="{VERIFIED_BADGE_URL}" alt="Verified" class="verified-badge">'

    cards = []
    for i, s in enumerate(streamers):
        delay = (i % 2) + 1
        login_esc = escape(s["login"], quote=True)
        name_esc = escape(s["displayName"], quote=True)
        avatar_esc = escape(s["avatar"], quote=True)
        badge = badge_html if s["isPartner"] else ""
        lazy_attr = ' loading="lazy"' if i >= 12 else ""
        active_str = "true" if s["active"] else "false"
        partner_str = "true" if s["isPartner"] else "false"

        card = (
            f'                <a href="https://twitch.tv/{login_esc}" target="_blank" rel="noopener noreferrer" '
            f'class="streamer-card fade-up delay-{delay}" data-followers="{s["followers"]}" '
            f'data-active-mod="{active_str}" data-partner="{partner_str}">\n'
            f'                    <div class="avatar-wrapper">\n'
            f'                        <img src="{avatar_esc}" alt="{name_esc}" class="streamer-avatar"{lazy_attr}>\n'
            f'                    </div>\n'
            f'                    <div class="streamer-info">\n'
            f'                        <h3>{name_esc}{badge}</h3>\n'
            f'                        <p class="followers"><span class="follower-num">{s["followers"]:,}</span> '
            f'<span class="follower-label">followers</span></p>\n'
            f'                    </div>\n'
            f'                    <div class="card-right">\n'
            f'                        <svg class="streamer-arrow" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            f'<line x1="7" y1="17" x2="17" y2="7"></line><polyline points="7 7 17 7 17 17"></polyline></svg>\n'
            f'                    </div>\n'
            f'                </a>'
        )
        cards.append(card)

    grid_html = "\n\n".join(cards)

    # 1. Update roles/index.html
    with open("roles/index.html", "r", encoding="utf-8") as f:
        roles_html = f.read()

    start_marker = '<div class="streamers-grid" id="streamersGrid">'
    end_marker = '<div id="emptyFilterState"'
    start_idx = roles_html.find(start_marker)
    end_idx = roles_html.find(end_marker)
    if start_idx == -1 or end_idx == -1:
        raise RuntimeError("Could not locate streamersGrid markers in roles/index.html")

    closing_div_idx = roles_html.rfind("</div>", start_idx, end_idx)
    roles_html = (
        roles_html[: start_idx + len(start_marker)]
        + "\n"
        + grid_html
        + "\n            "
        + roles_html[closing_div_idx:]
    )

    roles_html = re.sub(r'id="allTabCount">\d+<', f'id="allTabCount">{len(streamers)}<', roles_html)
    roles_html = re.sub(r'id="partnersTabCount">\d+<', f'id="partnersTabCount">{partner_count}<', roles_html)
    roles_html = re.sub(r'id="totalTwitchFollowers">[^<]+<', f'id="totalTwitchFollowers">{millions_str}<', roles_html)

    with open("roles/index.html", "w", encoding="utf-8") as f:
        f.write(roles_html)

    # 2. Update top 5 featured creator chips + stats on index.html
    top5 = streamers[:5]
    chips = []
    for s in top5:
        login_esc = escape(s["login"].lower(), quote=True)
        name_esc = escape(s["displayName"], quote=True)
        avatar_esc = escape(s["avatar"], quote=True)
        chips.append(
            f'                        <a href="https://twitch.tv/{login_esc}" target="_blank" rel="noopener noreferrer" class="creator-chip" data-twitch-login="{login_esc}">\n'
            f'                            <div class="creator-chip-avatar-wrap">\n'
            f'                                <img src="{avatar_esc}" alt="{name_esc}" class="creator-chip-avatar">\n'
            f'                                <img src="{VERIFIED_BADGE_URL}" alt="Verified" class="creator-chip-verified">\n'
            f'                                <span class="creator-chip-live-tag">LIVE</span>\n'
            f'                            </div>\n'
            f'                            <span class="creator-chip-name">{name_esc}</span>\n'
            f'                        </a>'
        )
    chips_html = "\n".join(chips)

    with open("index.html", "r", encoding="utf-8") as f:
        index_html = f.read()

    featured_pattern = re.compile(r'(<div class="creator-chips-grid" id="featuredCreatorsGrid">)(.*?)(</div>\s*</div>)', re.DOTALL)
    if not featured_pattern.search(index_html):
        raise RuntimeError("Could not locate featuredCreatorsGrid in index.html")
    index_html = featured_pattern.sub(rf'\1\n{chips_html}\n                                \3', index_html)
    index_html = re.sub(r'id="homeTotalFollowers">[^<]+<', f'id="homeTotalFollowers">{millions_str}<', index_html)
    index_html = re.sub(r'id="homeTotalChannelsLink">[^<]+<', f'id="homeTotalChannelsLink">View all {len(streamers)} &rarr;<', index_html)
    index_html = re.sub(r'id="desktopRolesBadge">\d+<', f'id="desktopRolesBadge">{len(streamers)}<', index_html)

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(index_html)

    print(
        f"Updated roles/index.html ({len(streamers)} channels, {partner_count} partners, {millions_str} followers) "
        f"and index.html (top 5: {', '.join(s['displayName'] for s in top5)})."
    )


if __name__ == "__main__":
    main()
