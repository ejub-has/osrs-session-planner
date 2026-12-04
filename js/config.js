// Deployment settings. Edit this file, commit, and the site redeploys.
//
// hiscoresProxyUrl: leave empty to call the official hiscores directly from the browser.
// If the browser blocks that request (the hiscores service does not send CORS headers for
// every origin), point this at a small proxy that forwards `?player=NAME` to
//   https://secure.runescape.com/m=hiscore_oldschool/index_lite.json
// and adds `Access-Control-Allow-Origin`. See README.md, "Hiscores access".
export const CONFIG = {
  hiscoresProxyUrl: "",
  hiscoresDirectUrl: "https://secure.runescape.com/m=hiscore_oldschool/index_lite.json",
  wikiBase: "https://oldschool.runescape.wiki/w/",
};
