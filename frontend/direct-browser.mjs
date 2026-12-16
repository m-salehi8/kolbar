import { chromium } from "playwright";
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, rmSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { once } from "node:events";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
const root = mkdtempSync(join(tmpdir(), "kolbar-direct-"));
const py =
  process.platform === "win32"
    ? ".venv/Scripts/python.exe"
    : ".venv/bin/python";
const procs = [],
  errors = [];
const browser = await chromium.launch({
  executablePath: process.env.CHROME_BIN,
});
const git = (path, ...args) =>
  execFileSync("git", [
    "-C",
    path,
    "-c",
    "user.name=Test",
    "-c",
    "user.email=local@example.invalid",
    ...args,
  ])
    .toString()
    .trim();
const a = join(root, "source"),
  b = join(root, "company");
async function start(role, port, path, code) {
  const proc = spawn(
    py,
    [
      "-m",
      "backend.server",
      "--port",
      String(port),
      "--home",
      join(root, role + "-db"),
      "--" + role,
      path,
      ...(code ? ["--pairing", code] : []),
    ],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
  procs.push(proc);
  let text = "";
  while (!text.includes("One-time code"))
    text += String((await once(proc.stdout, "data"))[0]);
  const page = await browser.newPage({
    viewport: { width: 1280, height: 820 },
  });
  page.setDefaultTimeout(15000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("http://127.0.0.1:" + port);
  await page.fill("[name=token]", text.trim().split(" ").at(-1));
  const edition = role === "company" ? "Receiver" : "Publisher";
  assert.equal(await page.locator(".edition").innerText(), edition);
  assert((await page.title()).startsWith(edition));
  await page.click("form button");
  await page.locator(".commit").first().waitFor();
  assert.equal(await page.locator(".direct .edition").innerText(), edition);
  assert.equal(await page.locator(".edition").evaluate(el => getComputedStyle(el).color),
    role === "company" ? "rgb(198, 166, 255)" : "rgb(84, 226, 196)");
  return page;
}
try {
  git(root, "init", "-b", "main", a);
  const commit = (i) => {
    writeFileSync(join(a, "file"), String(i));
    git(a, "add", "file");
    git(a, "commit", "-m", "change " + i);
  };
  commit(0);
  git(root, "clone", a, b);
  const company = await start("company", 18971, b);
  await company.locator("summary").first().click();
  const code = await company.locator("details code").first().innerText();
  for (let i = 1; i <= 9; i++) commit(i);
  const laptop = await start("laptop", 18972, a, code);
  for (const [n, count] of [
    [4, 4],
    [9, 5],
  ]) {
    await laptop
      .locator(".commit")
      .filter({ hasText: "change " + n })
      .getByText("دریافت خروجی")
      .click();
    await laptop.getByText("تأیید و ساخت بسته").click();
    const pending = laptop.waitForEvent("download");
    await laptop.locator(".result a").click();
    const download = await pending;
    const file = join(root, download.suggestedFilename());
    await download.saveAs(file);
    const hash = createHash("sha256").update(readFileSync(file)).digest("hex");
    assert(await laptop.locator(".result").getByText(hash).isVisible());
    await company.setInputFiles("[name=file]", file);
    await company.fill("[name=hash]", hash);
    await company.getByText("اعتبارسنجی و پیش‌نمایش").click();
    await company.getByText("تأیید و اعمال روی شاخه").waitFor();
    assert.equal(
      (await company.locator(".result pre").first().innerText())
        .trim()
        .split("\n").length,
      count,
    );
    await company.getByText("تأیید و اعمال روی شاخه").click();
    await company.getByText("این کامیت‌ها در شاخهٔ شرکت موجودند.").waitFor();
    assert.equal(
      git(b, "rev-parse", "HEAD"),
      git(a, "rev-parse", "HEAD~" + (9 - n)),
    );
  }
  for (const p of [company, laptop]) {
    await p.setViewportSize({ width: 360, height: 800 });
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  assert.deepEqual(errors, []);
  console.log("Direct browser roundtrip OK");
} finally {
  await browser.close();
  for (const p of procs) p.kill();
  rmSync(root, { recursive: true, force: true });
}
