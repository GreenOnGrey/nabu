// Run from the disposable web snapshot with its pinned Playwright dependency.
import assert from "node:assert/strict";
import { once } from "node:events";
import { readFileSync, realpathSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { extname, join, resolve, sep } from "node:path";

const { chromium, expect } = createRequire(resolve("package.json"))("@playwright/test");
const [scenario, option] = process.argv.slice(2);
const capture = scenario === "queue" && option;
const voicePath = option === "--legacy-voice" ? "/api/v1/chat/voice/stream" : "/api/v1/voice/stream";
assert(["audit", "queue", "dictation"].includes(scenario), "Unknown browser scenario");
const wire = capture ? JSON.parse(readFileSync(capture, "utf8")) : null;
if (capture) {
  for (const key of ["conversationId", "cancelled", "started", "sse"]) {
    assert(typeof wire?.[key] === "string" && wire[key].length, "Missing wire field " + key);
  }
}
const { conversationId, cancelled, started } = wire ?? {
  conversationId: "main", cancelled: "a", started: "b",
};
const dist = realpathSync("dist");
const model = {
  connectionId: "m", model: "test", name: "test", connection: "test",
  caps: { tools: true, image: false, reasoning: false, contextWindow: 100000 },
};
const at = "2026-10-11T10:42:00Z";
const msg = (id, text, fields = {}) => ({
  id, conversationId, text, role: "user", createdAt: at, channel: "web", status: "done",
  attachments: [], toolSteps: [], queued: true, ...fields,
});
const frame = (type, data) => "event: " + type + "\ndata: " + JSON.stringify(data) + "\n\n";
const synthetic = frame("message.cancelled", { conversationId, id: cancelled }) +
  frame("message.created", msg("r", "Started", { role: "assistant", replyTo: started, queued: false }));

// The server and all test data are independent of the application's own e2e mocks.
function fixtures(timezone) {
  return {
    "/config.json": {},
    "/api/v1/config": {
      voice: true, voiceStream: { enabled: true, languages: ["ru"] },
      authProvider: "github", languages: ["en", "ru"], defaultLanguage: "en", channels: {},
      uploadMaxBytes: 20000000, version: "1.0.0", turnStaleSeconds: 1860,
    },
    "/api/v1/me": {
      id: "u", email: "tester@example.org", name: "Tester", isAdmin: true,
      language: "ru", theme: "light", channels: [], timezone,
    },
    "/api/v1/agent": {
      name: "Nabu", tone: "business", model, defaultModel: model, availableModels: [model],
      chosen: false, context: { tokens: 10, window: 100000 },
    },
    "/api/v1/conversations": { items: [{
      id: conversationId, kind: "main", title: null, archivedAt: null, source: "chat",
      lastMessageAt: at, createdAt: at, unreadCount: 0, writesRequireConfirmation: false,
    }] },
    ["/api/v1/conversations/" + conversationId + "/messages"]: {
      items: [msg(cancelled, "AlphaQueued"), msg(started, "BetaQueued"), msg("c", "GammaQueued")],
      nextCursor: null,
    },
    "/api/v1/confirmations": { items: [] },
    "/admin/api/v1/audit": { items: [{
      id: 12, at, agentKind: "personal", agent: "Nabu", userEmail: "tester@example.org",
      channel: "web", server: "nabu", tool: "read", argsSummary: "{}", result: "ok", error: null,
    }], nextCursor: null },
  };
}

const streams = new Set();
const mime = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };
function serve(req, res) {
  if (req.headers.origin === origin) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Access-Control-Allow-Credentials", "true");
  }
  const path = new URL(req.url, "http://localhost").pathname;
  if (path === "/api/v1/events") {
    res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" });
    res.write(": ready\n\n");
    streams.add(res);
    res.on("close", () => streams.delete(res));
    return;
  }
  const zone = req.headers.cookie?.includes("zone=msk") ? "Europe/Moscow" : "Asia/Yekaterinburg";
  const data = fixtures(zone)[path];
  if (path === "/config.json" && req.headers.cookie?.includes("host=split")) {
    data.apiBaseUrl = api;
  }
  if (data) {
    res.writeHead(200, { "Content-Type": "application/json" });
    return res.end(JSON.stringify(data));
  }
  try {
    const file = realpathSync(join(dist, ["/", "/admin/audit"].includes(path) ? "index.html" : path));
    assert(file.startsWith(dist + sep));
    const content = readFileSync(file);
    res.writeHead(200, { "Content-Type": mime[extname(file)] ?? "application/octet-stream" });
    res.end(content);
  } catch {
    res.writeHead(404).end();
  }
}

async function openProfile(page, url, base) {
  const [response] = await Promise.all([
    page.waitForResponse(base + "/api/v1/me"),
    page.goto(url, { waitUntil: "domcontentloaded" }),
  ]);
  return response.json();
}

async function audit(page, trace) {
  const times = {};
  const failed = [];
  for (const [region, expected] of [["Asia/Yekaterinburg", "15:42"], ["Europe/Moscow", "13:42"]]) {
    const value = region === "Europe/Moscow" ? "msk" : "ekb";
    await page.context().addCookies([{ name: "zone", value, url: origin }]);
    trace.stage = region + ".profile";
    assert.equal((await openProfile(page, origin + "/admin/audit", origin)).timezone, region);
    assert.equal(await page.evaluate(() => Intl.DateTimeFormat().resolvedOptions().timeZone), "UTC");
    trace.stage = region + ".audit-row";
    const cell = page.locator("tbody tr").first().locator("td").first();
    await expect(cell).toContainText(/\d{2}:\d{2}/);
    times[region] = (await cell.innerText()).match(/\d{2}:\d{2}/)[0];
    if (times[region] !== expected) failed.push(region);
  }
  return { times, failed };
}

async function queue(page, trace) {
  trace.stage = "initial-markers";
  await page.goto(origin, { waitUntil: "domcontentloaded" });
  const messages = ["AlphaQueued", "BetaQueued", "GammaQueued"]
    .map(hasText => page.locator(".m.u").filter({ hasText }));
  const [a, b, c] = messages;
  const mark = m => m.locator(".qmark");
  await Promise.all(messages.map(m => expect(mark(m)).toHaveCount(1)));
  trace.stage = "sse-connection";
  await expect.poll(() => streams.size).toBe(1);
  // A foreign conversation may reuse an ID. A final message is an ordering
  // barrier, so negative assertions need no sleeps or fixed delay.
  const [stream] = streams;
  stream.write(frame("message.cancelled", { conversationId: "other", id: "c" }));
  stream.write(wire ? wire.sse : synthetic);
  stream.write(frame("message.created", msg("last", "BarrierReached", { role: "assistant", queued: false })));
  trace.stage = "sse-delivery";
  await expect(page.getByText("BarrierReached", { exact: true })).toBeVisible();
  const counts = { alpha: await a.count(), beta: await b.count(), betaQueued: await mark(b).count(),
    gamma: await c.count(), gammaQueued: await mark(c).count() };
  const failed = [];
  if (counts.alpha !== 0) failed.push("cancel");
  if (counts.beta !== 1 || counts.betaQueued !== 0) failed.push("start");
  if (counts.gamma !== 1 || counts.gammaQueued !== 1) failed.push("isolated");
  return { counts, failed };
}

// Route the WebSocket inside Playwright. Chromium uses a synthetic audio
// device. Only loopback HTTP traffic is allowed and no audio leaves the test.
async function dictation(page, trace) {
  // A silent in-memory audio source guarantees the test never opens a microphone.
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new AudioContext();
      const output = ctx.createMediaStreamDestination();
      const source = ctx.createOscillator();
      const gain = ctx.createGain();
      gain.gain.value = 0;
      source.connect(gain).connect(output);
      source.start();
      await ctx.resume();
      return output.stream;
    };
  });
  const sockets = [];
  await page.routeWebSocket("**/*", socket => {
    sockets.push(new URL(socket.url()));
    socket.onMessage(() => socket.send(JSON.stringify({ text: "Sample transcript" })));
  });
  const targets = {};
  const failed = [];
  for (const [mode, base] of [["shared", origin], ["split", api]]) {
    await page.context().addCookies([{ name: "host", value: mode, url: origin }]);
    trace.stage = mode + ".profile";
    assert.equal((await openProfile(page, origin, base)).language, "ru");
    const count = sockets.length;
    trace.stage = mode + ".socket";
    await page.getByRole("button", { name: "Записать голосом", exact: true }).click();
    await expect.poll(() => sockets.length).toBe(count + 1);
    const socket = sockets[count];
    if (socket.protocol !== "ws:") failed.push(mode + ".scheme");
    if (socket.pathname !== voicePath) failed.push(mode + ".path");
    if (socket.searchParams.get("language") !== "ru") failed.push(mode + ".language");
    targets[mode] = socket.host === new URL(origin).host ? "site" :
      socket.host === new URL(api).host ? "api" : "unknown";
    if (socket.host !== new URL(base).host) failed.push(mode);
    trace.stage = mode + ".transcript";
    await expect(page.locator(".dictation")).toContainText("Sample transcript");
  }
  return { targets, failed };
}

const server = createServer(serve);
const backend = createServer(serve);
server.listen(0, "127.0.0.1");
await once(server, "listening");
const origin = "http://127.0.0.1:" + server.address().port;
backend.listen(0, "127.0.0.1");
await once(backend, "listening");
const api = "http://127.0.0.1:" + backend.address().port;
const results = [];
let browser;
try {
  browser = await chromium.launch({ headless: true,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] });
  for (const width of [1280, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 844 }, locale: "ru-RU",
      timezoneId: "UTC", serviceWorkers: "block" });
    const trace = { stage: "load", pageError: false, crashed: false };
    page.setDefaultTimeout(6000);
    page.on("pageerror", () => { trace.pageError = true; });
    page.on("crash", () => { trace.crashed = true; });
    await page.route("**/*", route => [origin, api].includes(new URL(route.request().url()).origin)
      ? route.continue() : route.abort());
    try {
      const row = await ({ audit, queue, dictation })[scenario](page, trace);
      if (trace.pageError) row.failed.push("page-error");
      results.push({ width, ...row });
    } catch (error) {
      // Product assertions are observations. Browser crashes and probe errors
      // leave no usable evidence and must block the run.
      if (trace.crashed || page.isClosed() || !browser.isConnected()) throw error;
      if (!error.matcherResult && error.name !== "TimeoutError" && error.code !== "ERR_ASSERTION") throw error;
      results.push({ width, failed: [trace.pageError ? "page-error" : trace.stage] });
    } finally {
      await page.close();
    }
  }
  console.log(JSON.stringify({ scenario, chromium: browser.version(), coreFrames: !!wire, results }));
  if (results.some(r => r.failed.length)) process.exitCode = 1;
} finally {
  await browser?.close();
  backend.closeAllConnections();
  backend.close();
  server.closeAllConnections();
  server.close();
}
