import { chromium } from "playwright";
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { once } from "node:events";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";

const root = mkdtempSync(join(tmpdir(), "kolbar-"));
const py =
  process.platform === "win32"
    ? ".venv/Scripts/python.exe"
    : ".venv/bin/python";
const children = [];
const fixture = (...args) =>
  execFileSync(py, ["-m", "tests.browser_fixture", root, ...args]);
const hash = (path) =>
  createHash("sha256").update(readFileSync(path)).digest("hex");
const browser = await chromium.launch({
  executablePath: process.env.CHROME_BIN,
});
const errors = [];
async function checkGuide(page, section = "") {
  const opened = page.waitForEvent("popup");
  await page.getByRole("link", { name: "راهنمای نصب و تنظیمات" }).click();
  const guide = await opened;
  await guide.waitForLoadState();
  assert.equal(new URL(guide.url()).hash, section);
  await guide.locator(section || "#start").waitFor();
  assert(await guide.evaluate(() =>
    [...document.links].every(link => document.getElementById(link.hash.slice(1))) &&
    document.styleSheets.length > 0
  ));
  await guide.setViewportSize({ width: 360, height: 760 });
  assert(await guide.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await guide.close();
}

async function start(role, port, withRemote = role === "internal") {
  const proc = spawn(
    py,
    [
      "-m",
      "backend.server",
      "--home",
      join(root, role),
      "--port",
      String(port),
      ...(withRemote ? ["--remote", join(root, "remote.git")] : []),
    ],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
  children.push(proc);
  const token = String((await once(proc.stdout, "data"))[0])
    .trim()
    .split(" ")
    .at(-1);
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  page.setDefaultTimeout(8000);
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (!r.url().startsWith("http://127.0.0.1:")) errors.push(r.url());
  });
  page.on("response", (r) => {
    if (r.status() >= 400) console.error(r.status(), r.url());
  });
  await page.goto("http://127.0.0.1:" + port);
  await page.getByRole("heading", { name: "راهنمای ورود" }).waitFor();
  await page.getByText(`کد ورود پورت ${port}`).waitFor();
  assert.equal(
    await page.evaluate(
      () => getComputedStyle(document.documentElement).colorScheme,
    ),
    "dark",
  );
  assert.match(await page.title(), /^کولبر/);
  await checkGuide(page);
  await page.fill("[name=token]", token);
  await page.click("form button");
  await page.locator("select").waitFor();
  assert.equal(
    await page.locator("select").inputValue(),
    withRemote ? "internal" : "laptop",
  );
  await page.locator("select").selectOption(role);
  await page.setViewportSize({ width: 360, height: 760 });
  await page.evaluate(() => document.fonts.ready);
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.setViewportSize({ width: 1440, height: 900 });
  await checkGuide(page, "#" + role);
  await page.fill("[name=target]", "trunk");
  return page;
}
const click = (p, name) =>
  p.getByRole("button", { name, exact: true }).first().click();
async function download(p, name) {
  await p.getByText("مشخصات انتقال").waitFor();
  const event = p.waitForEvent("download");
  await p.locator("a[download]").first().click();
  const f = await event;
  const path = join(root, name);
  await f.saveAs(path);
  return path;
}
async function send(p, path) {
  await click(p, "ورود فایل");
  await p.locator("select").selectOption("receive");
  await p.setInputFiles("input[type=file]", path);
  await p.fill("[name=expected]", hash(path));
  await p.click("form button");
}
try {
  fixture();
  const unconfigured = await start("internal", 19770, false);
  assert(
    await unconfigured.getByRole("button", { name: "ثبت پروژه" }).isDisabled(),
  );
  await unconfigured
    .getByText("ثبت پروژه غیرفعال است", { exact: false })
    .waitFor();
  await unconfigured.getByText(/در منوی شروع گزینهٔ ۲/).waitFor();
  await unconfigured.locator("summary").click();
  await unconfigured.getByText("sh start.sh --demo", { exact: true }).waitFor();
  const w = await start("internal", 19771);
  await w.click("form button");
  await w.getByRole("heading", { name: "مشخصات اتصال", exact: true }).waitFor();
  const ids = (await w.locator("code").allTextContents()).filter(
    (s) => s.length === 32,
  );
  const l = await start("laptop", 19772);
  await l.screenshot({ path: "docs/setup.png" });
  const connection = await w
    .locator("code")
    .filter({ hasText: /^kolbar1:/ })
    .innerText();
  await l.fill("[name=target]", "");
  await l.locator("[name=project_id]").evaluate((input, value) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text/plain", value);
    input.dispatchEvent(
      new ClipboardEvent("paste", {
        clipboardData,
        bubbles: true,
        cancelable: true,
      }),
    );
  }, connection);
  await l.getByText("هر سه مقدار از کد اتصال خوانده شد.").waitFor();
  assert.equal(await l.inputValue("[name=project_id]"), ids[0]);
  assert.equal(await l.inputValue("[name=channel_id]"), ids[1]);
  assert.equal(await l.inputValue("[name=target]"), "trunk");
  await l.click("form button");
  await checkGuide(w, "#internal");
  await checkGuide(l, "#laptop");
  await click(w, "پیش‌نمایش مبنا");
  await w.getByText("خروج تاریخچه").click();
  await send(l, await download(w, "base.devpack"));
  const receipt = await download(l, "receipt.json");
  await click(w, "ورود رسید");
  await w.setInputFiles("input[type=file]", receipt);
  await w.fill("[name=expected]", hash(receipt));
  await w.click("form button");
  await w.getByText("تأیید شد").waitFor();
  await click(l, "تسک جدید");
  await l.fill("[name=task_id]", "T42");
  await l.click("form button");
  await l.getByText("پیش‌نمایش بسته").waitFor();
  fixture("edit");
  await click(l, "پیش‌نمایش بسته");
  await l.getByText("خروج تاریخچه").click();
  const pack = await download(l, "task.devpack");
  await click(l, "نمای کلی");
  await l.screenshot({ path: "docs/dashboard.png" });
  await l.setViewportSize({ width: 390, height: 844 });
  assert(
    await l.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await send(w, pack);
  await w.getByText("بازبینی تغییرات").waitFor();
  await w.getByText("<strong>literal markup</strong>").waitFor();
  assert.equal(await w.locator("pre strong").count(), 0);
  fixture("advance");
  await click(w, "نمای کلی");
  await click(w, "پیش‌نمایش به‌روزرسانی");
  await w.getByText("خروج تاریخچه").click();
  await l.setViewportSize({ width: 1440, height: 900 });
  await send(l, await download(w, "update.devpack"));
  const second = await download(l, "again.receipt.json");
  await click(w, "ورود رسید");
  await w.setInputFiles("input[type=file]", second);
  await w.fill("[name=expected]", hash(second));
  await w.click("form button");
  await w.getByText("تأیید شد").nth(1).waitFor();
  await click(l, "نمای کلی");
  await l.screenshot({ path: "docs/dashboard.png" });
  console.log("PASS independent colleague sync, second receipt");
  assert.deepEqual(errors, []);
  console.log(
    "PASS login, registration, bootstrap, receipt, task, download, review, literal HTML, mobile width, loopback only",
  );
} catch (e) {
  for (const c of browser.contexts())
    console.error(
      (await c.pages()[0].locator("body").innerText()).slice(0, 450),
    );
  throw e;
} finally {
  await browser.close();
  for (const c of children) {
    c.kill();
    if (c.exitCode === null && !c.signalCode) await once(c, "exit");
  }
  rmSync(root, { recursive: true, force: true });
}
