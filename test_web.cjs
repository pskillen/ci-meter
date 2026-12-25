// No browser dependencies. Run the actual POST helper against synthetic proxy responses.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(__dirname + "/web/app.js", "utf8");
function request(status, body, type = "application/json") {
  const context = {
    document: { getElementById: () => ({}), addEventListener() {} },
    window: { addEventListener() {} },
    setInterval() {},
    fetch: async (path) =>
      path === "api/status"
        ? new Promise(() => {})
        : new Response(body, { status, headers: { "Content-Type": type } }),
  };
  vm.runInNewContext(source, context);
  return context.post("test", { endpoint: "https://example.org/device" });
}
test("HTML gateway errors show a useful status instead of a JSON syntax error", async () => {
  await assert.rejects(
    request(502, "<html>Bad gateway</html>", "text/html"),
    /502/,
  );
});
test("malformed JSON cannot masquerade as success", async () => {
  await assert.rejects(request(200, "invalid"), /unexpected response/i);
});
test("keep API errors and successful responses", async () => {
  await assert.rejects(
    request(400, '{"error":"Check subscription"}'),
    /Check subscription/,
  );
  await request(200, '{"ok":true}');
});
