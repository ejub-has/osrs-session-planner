// Deployment settings. Edit this file, commit, and the site redeploys.
//
// hiscoresProxyUrl: the Cloudflare Worker in proxy/cloudflare-worker.js (deployed by the
// "Deploy hiscores proxy" workflow). The official hiscores send no CORS header, so the browser
// cannot read them directly. The worker only answers https://ejub-has.github.io.
// See README.md, "Hiscores access".
export const CONFIG = {
  hiscoresProxyUrl: "https://osrs-hiscores-proxy.ejub983.workers.dev",
  hiscoresDirectUrl: "https://secure.runescape.com/m=hiscore_oldschool/index_lite.json",
  wikiBase: "https://oldschool.runescape.wiki/w/",
};
