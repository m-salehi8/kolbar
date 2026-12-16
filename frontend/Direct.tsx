import { useEffect, useState, useRef } from "react";
import {
  Download,
  RefreshCw,
  GitBranch,
  Undo2,
  Upload,
  Check,
  History,
} from "lucide-react";
import { api, Data } from "./api";
import { Code, Diff, Brand, date, BaleNotice } from "./shared";

export function Direct({ initial }: { initial: Data }) {
  const [s, set] = useState(initial),
    [h, list] = useState<Data>({ rows: [], offset: 0 }),
    [v, show] = useState<Data>({}),
    [busy, wait] = useState(false),
    [error, alert] = useState("");
  const top = useRef<HTMLDivElement>(null);
  const laptop = s.role === "laptop";
  const packages = Object.values<Data>(s.packages).reverse();
  async function load(offset = 0) {
    set(await api("status"));
    list(await api("history", { offset }));
  }
  async function run(action: string, params: Data = {}, file?: File) {
    wait(true);
    alert("");
    show({});
    if (action === "history") window.scrollTo(0, 0);
    try {
      if (action === "history") await load(params.offset);
      else {
        const result = await api(action, params, file);
        if (!["preview", "inspect_commit"].includes(action)) await load();
        show(result);
      }
    } catch (e: any) {
      alert(e.message);
      set(await api("status").catch(() => s));
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    run("history");
  }, []);
  useEffect(() => {
    if (error || Object.keys(v).length)
      top.current?.scrollIntoView({ block: "start" });
  }, [v, error]);
  const download = (p: Data) => (
    <a href={"/api/v1/download/" + p.m.package_id} download>
      <Download />
      دریافت فایل
    </a>
  );
  return (
    <main className="direct">
      <header>
        <Brand role={s.role} />
        <span className="branch" dir="ltr">
          <GitBranch />
          {s.target.slice(11)}
        </span>
        <a href="/assets/setup.html#direct" target="_blank" rel="noopener">
          راهنما
        </a>
      </header>
      <div className="intro">
        <div>
          <small>انتقال مستقیم Git · {laptop ? "لپ‌تاپ" : "شرکت"}</small>
          <h1>{laptop ? "خروجی کامیت‌ها" : "دریافت تغییرات در شرکت"}</h1>
          <code>{s.source}</code>
        </div>
        <div>
          <small>
            {laptop
              ? s.initial === s.cursor
                ? "مبنای شرکت"
                : "آخرین خروجی"
              : "آخرین مبنای ثبت‌شده"}
          </small>
          <Code value={s.cursor} short />
        </div>
        {laptop && (
          <div>
            <small>در انتظار خروجی</small>
            <strong>{h.count?.toLocaleString("fa-IR") ?? "…"}</strong>
          </div>
        )}
        {laptop && h.count > 0 && (
          <button
            disabled={busy}
            onClick={() => run("preview", { oid: h.head })}
          >
            <Download />
            پیش‌نمایش {h.count.toLocaleString("fa-IR")} کامیت جدید
          </button>
        )}
        <button
          disabled={busy}
          className="light"
          onClick={() => run("history")}
        >
          <RefreshCw />
          به‌روزرسانی
        </button>
      </div>
      <fieldset disabled={busy}>
        {!laptop && (
          <section>
            <details>
              <summary>کد اتصال لپ‌تاپ</summary>
              <Code value={s.pairing} />
            </details>
            <h2>ورود بسته</h2>
            <p>
              فایل devpack را از لپ‌تاپ بگیرید و هش آن را جداگانه تطبیق دهید.
              پیش از اعمال، تغییرات را می‌بینید.
            </p>
            <form
              className="transfer"
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                run(
                  "receive",
                  {
                    expected: String(f.get("hash")).trim().toLowerCase(),
                    approved: true,
                  },
                  f.get("file") as File,
                );
              }}
            >
              <label>
                فایل خروجی
                <input type="file" accept=".devpack" required name="file" />
              </label>
              <label>
                اثر انگشت از مسیر مستقل
                <input
                  name="hash"
                  placeholder="SHA-256"
                  required
                  pattern="[0-9a-fA-F]{64}"
                />
              </label>
              <button>
                <Upload />
                اعتبارسنجی و پیش‌نمایش
              </button>
            </form>
          </section>
        )}
        <div ref={top} className="result" aria-live="polite">
          {error && (
            <p className="warn" role="alert">
              {error}
            </p>
          )}
          {busy && <p role="status">در حال بررسی…</p>}
          {v.file && (
            <section>
              <h2>بسته آماده است</h2>
              <BaleNotice result={v.bale_result} />
              {download(v)} <Code value={v.file} />
              <p>اثر انگشت را از مسیر مستقل به شرکت ببرید.</p>
              <Code value={v.sha256} />
            </section>
          )}
          {v.restored && (
            <section>
              نسخهٔ انتخابی در کامیت جدید بازیابی شد.{" "}
              <Code value={v.restored} />
            </section>
          )}
          {v.diff && (
            <section>
              <header>
                <h2>
                  {v.restore
                    ? "بازگشت به نسخهٔ انتخابی"
                    : v.oid
                      ? "جزئیات کامیت"
                      : laptop
                        ? "پیش‌نمایش خروجی"
                        : "نتیجهٔ اعتبارسنجی"}
                </h2>
                <button className="ghost" onClick={() => show({})}>
                  بستن
                </button>
              </header>
              {v.commits && (
                <>
                  <div className="row">
                    <Check />{" "}
                    {v.commits.split("\n").length.toLocaleString("fa-IR")} کامیت
                    · از <Code value={v.base || v.B} short /> تا{" "}
                    <Code value={v.tip || v.S} short />
                  </div>
                  <pre>{v.commits}</pre>
                </>
              )}
              {v.description && <pre>{v.description}</pre>}
              <Diff data={v.diff} />
              {v.restore && (
                <>
                  <p className="warn">
                    تمام فایل‌های تحت کنترل Git به وضعیت این کامیت برمی‌گردند.
                    یک کامیت جدید ایجاد می‌شود و تاریخچه باقی می‌ماند.
                  </p>
                  <button
                    onClick={() =>
                      run("rollback", {
                        oid: v.oid,
                        expected: v.head,
                        approved: true,
                      })
                    }
                  >
                    تأیید بازگشت و ساخت کامیت
                  </button>
                </>
              )}
              {v.token && (
                <>
                  <p>
                    فقط کامیت‌های ثبت‌شده به همراه تاریخچه و فایل‌های حذف‌شدهٔ
                    این بازه داخل بسته قرار می‌گیرند. مجوز خروج محتوا را بررسی
                    کنید.
                  </p>
                  <BaleNotice chat={v.bale_chat} />
                  <button
                    onClick={() =>
                      run("export", {
                        bale_chat: v.bale_chat,
                        token: v.token,
                        oid: v.tip,
                        approved: true,
                      })
                    }
                  >
                    تأیید و ساخت بسته
                  </button>
                </>
              )}
              {v.state === "Previewed" && (
                <>
                  <p>
                    ساختار بسته، هش‌ها و تاریخچهٔ Git بررسی شد. تست‌های پروژه
                    اجرا نشده‌اند. پس از تأیید، فایل‌های شاخهٔ جاری با
                    Fast-forward به‌روزرسانی می‌شوند.
                  </p>
                  <button
                    onClick={() =>
                      run("apply_package", {
                        pid: v.id,
                        expected: v.T,
                        approved: true,
                      })
                    }
                  >
                    تأیید و اعمال روی شاخه
                  </button>
                </>
              )}
              {v.state === "AlreadyIncluded" && (
                <p className="hint">این کامیت‌ها در شاخهٔ شرکت موجودند.</p>
              )}
              {v.state === "Diverged" && (
                <p className="warn">
                  شاخهٔ شرکت با مبنای بسته یکسان نیست. پیش از ادامه، اختلاف
                  تاریخچه را بررسی کنید. کامیت فعلی <Code value={v.T} />
                </p>
              )}
            </section>
          )}
        </div>
        {packages.length > 0 && (
          <section>
            <details
              open={!laptop || packages.some((p) => p.state === "Prepared")}
            >
              <summary>
                {laptop
                  ? "دانلود مجدد و اثر انگشت بسته‌ها"
                  : "بسته‌های دریافتی"}{" "}
                · {packages.length.toLocaleString("fa-IR")}
              </summary>
              {packages.map((p) => (
                <article key={p.m.package_id}>
                  <div className="row">
                    <Code value={p.m.base} short /> تا{" "}
                    <Code value={p.m.tip} short /> · {date(p.m.created_utc)}
                    {laptop ? (
                      p.state === "Prepared" ? (
                        <button
                          onClick={() =>
                            run("recover_export", { pid: p.m.package_id })
                          }
                        >
                          تکمیل بسته
                        </button>
                      ) : (
                        download(p)
                      )
                    ) : (
                      <button
                        className="light"
                        onClick={() => run("review", { pid: p.m.package_id })}
                      >
                        {p.state === "AlreadyIncluded"
                          ? "موجود در شاخه"
                          : "بازبینی بسته"}
                      </button>
                    )}
                  </div>
                  <Code value={p.sha256} />
                </article>
              ))}
            </details>
          </section>
        )}
        <section>
          <h2 className="row">
            <History />
            تاریخچهٔ کامیت‌ها
          </h2>
          {laptop && (
            <p>
              {h.count === 0
                ? "کامیت جدیدی برای خروجی نیست. پس از کامیت در پروژه، «به‌روزرسانی» را بزنید."
                : "برای خروجی تا یک نسخهٔ مشخص، کنار همان کامیت «دریافت خروجی» را بزنید."}{" "}
              وضعیت خروجی مربوط به ساخت فایل در لپ‌تاپ است.
            </p>
          )}
          {h.rows.map((r: Data) => (
            <div className="commit" key={r.oid}>
              <div>
                <b dir="auto">{r.title}</b>
                <small>
                  <bdi>{r.author}</bdi> · {date(r.date)}
                </small>
              </div>
              <Code value={r.oid} short />
              {laptop && (
                <span>
                  {r.selectable ? (
                    <button onClick={() => run("preview", { oid: r.oid })}>
                      دریافت خروجی
                    </button>
                  ) : r.pending ? (
                    "همراه ادغام"
                  ) : r.oid === s.initial ? (
                    "مبنای اولیه"
                  ) : r.oid === s.cursor ? (
                    "آخرین خروجی"
                  ) : r.exported ? (
                    "خروجی گرفته شد"
                  ) : (
                    "در تاریخچهٔ مبنا"
                  )}
                </span>
              )}
              <button
                className="light"
                onClick={() => run("inspect_commit", { oid: r.oid })}
              >
                مشاهده
              </button>
              {laptop && (
                <button
                  className="ghost"
                  disabled={r.oid === h.head}
                  onClick={() =>
                    run("inspect_commit", { oid: r.oid, restore: true })
                  }
                >
                  <Undo2 />
                  بازگشت
                </button>
              )}
            </div>
          ))}
          <div className="row">
            {h.offset > 0 && (
              <button
                className="light"
                onClick={() => run("history", { offset: h.offset - 50 })}
              >
                جدیدتر
              </button>
            )}
            {h.more && (
              <button
                className="light"
                onClick={() => run("history", { offset: h.offset + 50 })}
              >
                قدیمی‌تر
              </button>
            )}
          </div>
        </section>
      </fieldset>
    </main>
  );
}
