// Drives the real control panel (panel.html + settings.js) in a headless browser, with no TwoFace behind it:
// messages from TwoFace are handed to window.TwoFace.emit. Used by tests/test_settings_page_js.py.
//   node settings_page.cjs <scenario> <hello.json>   prints a JSON result
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const STATIC = path.join(__dirname, "..", "..", "twoface", "static");
const ORIGIN = "http://twoface.test:8765";
const NEW_ORIGIN = "http://twoface.test:9001";
const [scenario, helloFile] = process.argv.slice(2);
const hello = JSON.parse(fs.readFileSync(helloFile, "utf-8"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function serve(route, rel) {
  const file = path.join(STATIC, rel);
  if (!fs.existsSync(file)) return route.fulfill({ status: 404, body: "" });
  const type = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml" }[path.extname(file)];
  return route.fulfill({ status: 200, contentType: type || "application/octet-stream", body: fs.readFileSync(file) });
}

async function staticRoutes(page, origin, isUp = () => true, seen = []) {
  await page.route(origin + "/**", (route) => {
    const url = new URL(route.request().url());
    seen.push({ path: url.pathname, up: isUp() });
    if (!isUp()) return route.abort("connectionrefused");
    if (url.pathname === "/panel") return serve(route, "panel.html");
    if (url.pathname.startsWith("/static/")) return serve(route, url.pathname.slice("/static/".length));
    return route.fulfill({ status: 404, body: "" });
  });
}

const barText = (page) => page.locator("#set-bar .msg").textContent();

async function openSettings(page) {
  await page.goto(ORIGIN + "/panel");
  await page.evaluate((h) => window.TwoFace.emit(h), hello);
  await page.click("#open-settings");
}

const scenarios = {
  async heard_friend(page) {
    // A TwoFace that sends the hello, then a friend's line from the Discord call.
    await page.routeWebSocket(/.*/, (ws) => {
      ws.send(JSON.stringify({ ...hello, transcript: [] }));
      ws.send(JSON.stringify({ type: "transcript", t: 1, text: "push b", source: "Sam", to_chat: false }));
      ws.send(JSON.stringify({ type: "transcript", t: 2, text: "chat left", source: "you", to_chat: true }));
    });
    await page.goto(ORIGIN + "/panel");
    await page.waitForFunction(() => document.querySelectorAll("#heard .line").length >= 2, null, { timeout: 5000 });
    return { lines: await page.locator("#heard .line").allTextContents() };
  },

  async discord_picker(page) {
    await openSettings(page);
    await page.evaluate(() => window.TwoFace.emit({ type: "discord_people", people: [
      { id: "111111111111111111", name: "Jeki", channel: "Gaming" }] }));
    const options = await page.locator('.field[data-key="discord.me"] select option').allTextContents();
    await page.selectOption('.field[data-key="discord.me"] select', "111111111111111111");
    return { options, bar: await barText(page) };
  },

  async save_while_disconnected(page) {
    await openSettings(page);
    await page.fill('.field[data-key="streamer.name"] input', "Someone else");
    await page.click("#set-bar button.primary");
    await sleep(200);
    return { bar: await barText(page), sendResult: await page.evaluate(() => window.TwoFace.send({ type: "x" })) };
  },

  async error_bar_clears(page) {
    await openSettings(page);
    await page.fill('.field[data-key="streamer.name"] input', "x");
    await page.fill('.field[data-key="chat.min_gap"] input', "999");
    await page.evaluate(() => window.TwoFace.emit({
      type: "settings_result", ok: false, message: "Some settings need fixing, so nothing was saved.",
      errors: { "streamer.name": "Too short.", "chat.min_gap": "Too big." }, applied: [], restart: [],
    }));
    const before = await barText(page);
    await page.fill('.field[data-key="streamer.name"] input', "Better name");
    const oneFixed = await barText(page);
    await page.fill('.field[data-key="chat.min_gap"] input', "5");
    const allFixed = await barText(page);
    return { before, oneFixed, allFixed };
  },

  async secret_autocomplete(page) {
    await openSettings(page);
    return { autocomplete: await page.$$eval('input[type="password"]', (els) => els.map((e) => e.autocomplete)) };
  },

  async port_change_waits_for_new_address(page) {
    let up = false;
    const seen = [];
    await staticRoutes(page, NEW_ORIGIN, () => up, seen);
    await openSettings(page);
    await page.evaluate(() => window.TwoFace.emit({ type: "restarting", new_port: 9001 }));
    await sleep(3000);  // longer than the old fixed wait: TwoFace is still restarting
    const urlWhileDown = page.url();
    up = true;
    await page.waitForURL(NEW_ORIGIN + "/panel", { timeout: 5000 }).catch(() => {});
    await page.waitForLoadState("load");
    return {
      urlWhileDown, urlAfter: page.url(), title: await page.title(),
      pollsWhileDown: seen.filter((s) => !s.up && s.path === "/static/logo.svg").length,
      pagesWhileDown: seen.filter((s) => !s.up && s.path === "/panel").length,
    };
  },
};

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await staticRoutes(page, ORIGIN);
    // No TwoFace: the panel's WebSocket can't connect (so TwoFace.send can't send).
    await page.routeWebSocket(/.*/, (ws) => ws.close());
    const result = await scenarios[scenario](page);
    process.stdout.write(JSON.stringify(result));
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
