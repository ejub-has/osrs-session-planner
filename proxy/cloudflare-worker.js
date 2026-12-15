// Hiscores proxy for the OSRS Session Planner (required: the official hiscores send no CORS header).
//
// It forwards one request type and nothing else:
//   GET <worker-url>?player=NAME  ->  Jagex index_lite.json for NAME (regular accounts only)
// Only the origin in ALLOWED_ORIGIN (https://ejub-has.github.io) may call it; responses are cached for 60 seconds.
//
// Deploy, either way:
//   - Actions > "Deploy hiscores proxy" (needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID secrets; settings
//     come from proxy/wrangler.toml), or
//   - Cloudflare dashboard > Workers & Pages > Create > Worker > paste this file > set the ALLOWED_ORIGIN variable.
// Then put the worker URL in js/config.js as hiscoresProxyUrl, or paste it under Connection in the app to test first.

const UPSTREAM = "https://secure.runescape.com/m=hiscore_oldschool/index_lite.json";
const NAME_RE = /^[A-Za-z0-9 _-]{1,12}$/;

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "";
    const allowed = env.ALLOWED_ORIGIN || "";
    const cors = {
      "Access-Control-Allow-Origin": origin && origin === allowed ? origin : allowed,
      "Vary": "Origin",
    };
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: { ...cors, "Access-Control-Allow-Methods": "GET", "Access-Control-Max-Age": "86400" } });
    }
    if (request.method !== "GET") return new Response("Method not allowed", { status: 405, headers: cors });
    if (!allowed || origin !== allowed) return new Response("Forbidden origin", { status: 403, headers: cors });

    const player = new URL(request.url).searchParams.get("player") || "";
    if (!NAME_RE.test(player)) return new Response("Invalid player name", { status: 400, headers: cors });

    const upstream = await fetch(`${UPSTREAM}?player=${encodeURIComponent(player.replace(/_/g, " "))}`, {
      headers: { "User-Agent": "osrs-session-planner-proxy/1.0 (+https://github.com/ejub-has/osrs-session-planner)" },
      cf: { cacheTtl: 60, cacheEverything: true },
    });
    const body = upstream.status === 200 ? await upstream.text() : "";
    return new Response(body, {
      status: upstream.status,
      headers: { ...cors, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "public, max-age=60" },
    });
  },
};
