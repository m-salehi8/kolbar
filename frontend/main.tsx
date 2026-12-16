import { Code, Diff, Brand, date, BaleNotice } from "./shared";
import { Direct } from "./Direct";
import { useState, useEffect, FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  GitBranch,
  House,
  SquareCheckBig,
  Upload,
  Download,
  History,
  Laptop,
  Check,
  Plus,
  FileBox,
  GitPullRequest,
  ArrowLeft,
  LockKeyhole,
  RefreshCw,
} from "lucide-react";
import "@fontsource-variable/vazirmatn";
import "./style.css";
import { GuideLink, SetupGuide } from "./SetupGuide";
import { api, Data } from "./api";

const labels: Record<string, string> = {
  bootstrap: "مبنای اولیه",
  task: "تسک",
  sync: "به‌روزرسانی",
  AwaitingReceipt: "منتظر رسید",
  Confirmed: "تأیید شد",
  ReceiptReady: "رسید آماده",
  Verified: "اعتبارسنجی شد",
  Exported: "صادر شد",
  Previewed: "آمادهٔ بازبینی",
  Conflict: "تعارض",
  Failed: "بررسی ناموفق",
  ChecksPassed: "بررسی موفق",
  Approved: "تأیید شد",
  Publishing: "در حال ارسال",
  Published: "شاخه ارسال شد",
  AlreadyIncluded: "در مقصد موجود است",
  Stale: "نیازمند بازبینی",
};
function Graph() {
  return (
    <svg
      className="graph"
      viewBox="0 0 500 160"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
    >
      <path d="M16 80H470M90 80C155 80 125 30 185 30H340M90 80C155 80 125 130 185 130H360" />
      {[
        [16, 80],
        [90, 80],
        [196, 80],
        [280, 80],
        [380, 80],
        [470, 80],
        [340, 30],
        [240, 130],
        [360, 130],
      ].map(([x, y]) => (
        <circle
          key={x}
          cx={x}
          cy={y}
          r="7"
          fill={x === 16 ? "#6affac" : "#075551"}
        />
      ))}
      <circle cx="280" cy="80" r="12" />
    </svg>
  );
}
type Run = (action: string, params?: Data, file?: File) => void;
function Review({ r, run }: { r: Data; run: Run }) {
  const [tab, set] = useState("task");
  const pid = r.id;
  return (
    <section>
      <header>
        <h2>بازبینی تغییرات</h2>
        <button className="light" onClick={() => run("review", { pid })}>
          <RefreshCw />
          تازه‌سازی
        </button>
      </header>
      <p>
        {labels[r.state]} ·{" "}
        <bdi>
          PR {r.pr} {r.number}
        </bdi>{" "}
        {r.stale && " · نیازمند بررسی مجدد"}
      </p>
      {["B", "S", "T", "R", "M"].map((k) => (
        <div key={k}>
          {k} <Code value={r[k]} />
        </div>
      ))}
      <div className="row">
        {Object.entries({
          task: "تغییر تسک",
          internal: "تغییر داخلی",
          effect: "نتیجهٔ ادغام",
        }).map(([k, title]) => (
          <button
            key={k}
            disabled={!r[k]}
            className={tab === k ? "" : "light"}
            onClick={() => set(k)}
          >
            {title}
          </button>
        ))}
      </div>
      {r[tab] && <Diff data={r[tab]} />}
      {r.state === "Conflict" && (
        <>
          <p className="warn">تعارض را در مسیر جداگانه رفع و کامیت کنید.</p>
          {Object.entries(r.conflicts || {}).map(
            ([path, stages]: [string, any]) => (
              <details key={path}>
                <summary>{path}</summary>
                {["پایه", "داخلی", "ورودی"].map((name, i) => (
                  <div key={name}>
                    {name}
                    <pre>{stages[i + 1] ?? "حذف شده"}</pre>
                  </div>
                ))}
              </details>
            ),
          )}
          <button onClick={() => run("resolve", { pid })}>
            ساخت مسیر رفع تعارض
          </button>
          {r.work && (
            <>
              <Code value={r.work} />
              <button onClick={() => run("resolve", { pid, finish: true })}>
                بررسی کامیت جدید
              </button>
            </>
          )}
        </>
      )}
      {r.checks?.map((c: Data) => (
        <div key={c.step}>
          <code>
            {c.step} · {c.code} · {c.seconds}s
          </code>
          {c.plan && <pre>{c.plan}</pre>}
        </div>
      ))}
      {r.reason && <p className="warn">{r.reason}</p>}
      <p>
        شاخهٔ پیشنهادی <Code value={r.branch?.slice(11) ?? "review/kolbar-" + pid} />
      </p>
      {["Previewed", "Failed"].includes(r.state) && (
        <button onClick={() => run("check", { pid, tree: r.M, trusted: true })}>
          کد را بررسی کردم و برای اجرای آزمایش اعتماد دارم
        </button>
      )}
      {r.state === "ChecksPassed" && (
        <button
          onClick={() =>
            run("approve", { pid, token: r.binding, approved: true })
          }
        >
          تأیید این نسخه برای ارسال
        </button>
      )}
      {["Approved", "Publishing"].includes(r.state) && (
        <button onClick={() => run("publish", { pid, token: r.approval })}>
          ارسال شاخهٔ بازبینی
        </button>
      )}
      {r.published && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            run("pr", {
              pid,
              number: Number(f.get("number")),
              status: f.get("status"),
            });
          }}
        >
          <label>
            شمارهٔ درخواست ادغام پس از تطبیق مخزن و شاخه‌ها
            <input
              name="number"
              type="number"
              min="1"
              defaultValue={r.number}
              required
            />
          </label>
          <select name="status" defaultValue={r.pr}>
            <option value="Open">باز</option>
            <option value="Merged">ادغام شده</option>
            <option value="Closed">بسته</option>
          </select>
          <button>ثبت نتیجهٔ دستی</button>
        </form>
      )}
    </section>
  );
}
function App() {
  const [session, auth] = useState<Data>({}),
    [s, state] = useState<Data>({}),
    [page, go] = useState(0),
    [error, alert] = useState(""),
    [busy, wait] = useState(false),
    [v, show] = useState<Data>({}),
    [file, upload] = useState<File>(),
    [role, choose] = useState("laptop"),
    [pasted, setPasted] = useState(false),
    [mode, select] = useState("receive");
  const refresh = async () => state(await api("status"));
  useEffect(() => {
    api("session")
      .then(async (a) => {
        if (a.ready) await refresh();
        choose(a.remote ? "internal" : "laptop");
        auth(a);
      })
      .catch((e) => alert(e.message));
  }, []);
  const nav = (p: number) => {
    go(p);
    select("receive");
    show({});
    alert("");
    upload(undefined);
  };
  const laptop = s.role === "laptop",
    base = s.L || s.A;
  const pages = [
    "نمای کلی",
    laptop ? "تسک‌ها" : "بازبینی",
    "ورود فایل",
    "خروجی‌ها",
    "تاریخچه",
  ];
  const icons = [
    House,
    laptop ? SquareCheckBig : GitPullRequest,
    Upload,
    Download,
    History,
  ];
  const packages: Data[] = Object.values<Data>(s.packages || {}).reverse();
  const run: Run = async (action, params = {}, attachment) => {
    wait(true);
    alert("");
    try {
      const data = await api(action, params, attachment);
      await refresh();
      if (action === "login") auth({ ...session, ready: true });
      if (
        ["login", "setup", "receive", "confirm", "export", "stage"].includes(
          action,
        )
      )
        nav(data.id ? 1 : 0);
      if (action === "receive" && data.id)
        show(await api("review", { pid: data.id }));
      if (action === "preview") show(data);
      if (action === "patch_preview")
        show({ ...data, task_id: params.task_id });
      if (
        action === "recover_export" ||
        action === "export" ||
        action === "confirm" ||
        (action === "receive" && !data.id)
      )
        show({ record: data });
      if (action === "task") show({ path: data.path });
      if (params.pid && action !== "recover_export")
        show(
          action === "review"
            ? data
            : {
                ...v,
                ...data,
                ...(action === "resolve" && !params.finish
                  ? { work: data.path }
                  : {}),
              },
        );
    } catch (e: any) {
      alert(e.message);
      await refresh().catch(() => {});
    } finally {
      wait(false);
    }
  };
  const submit = (action: string) => (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget));
    run(
      action,
      action === "setup" ? { ...f, role, target: "refs/heads/" + f.target } : f,
    );
  };
  const notice = (
    <>
      {error && (
        <div role="alert" className="warn">
          {error}
        </div>
      )}
      {busy && <div role="status">در حال بررسی…</div>}
    </>
  );
  if (s.source) return <Direct initial={s} />;
  if (!s.role)
    return (
      <main className="entry">
        <section className="welcome">
          <div>
            <Brand role={session.ready ? role : session.role} />
            {notice}
            {session.ready === false && (
              <form onSubmit={submit("login")}>
                <h1>ورود به فضای محلی</h1>
                <p>کد یک‌بارمصرف راه‌انداز تا ۳ دقیقه اعتبار دارد.</p>
                <label>
                  کد ورود پورت <bdi>{window.location.port}</bdi>
                  <input
                    name="token"
                    placeholder="One-time code"
                    required
                    autoFocus
                    autoComplete="off"
                    type="password"
                  />
                </label>
                <button disabled={busy}>
                  <LockKeyhole />
                  ورود
                </button>
              </form>
            )}
            {session.ready && (
              <form onSubmit={submit("setup")} onInput={() => setPasted(false)}>
                <h1>راه‌اندازی پروژه</h1>
                <label>
                  نقش این نصب
                  <select
                    value={role}
                    onChange={(e) => {
                      choose(e.target.value);
                      alert("");
                      setPasted(false);
                    }}
                  >
                    <option value="laptop">توسعه روی لپ‌تاپ · Publisher</option>
                    <option value="internal">بازبینی داخلی · Receiver</option>
                  </select>
                </label>
                {role === "laptop" ? (
                  <>
                    <p className="hint">
                      کد اتصال را در کادر اول بچسبانید یا مقادیر را دستی وارد
                      کنید.
                    </p>
                    <label>
                      شناسهٔ پروژه
                      <input
                        required
                        pattern="[a-f0-9]{32}"
                        name="project_id"
                        placeholder="kolbar1:…"
                        onPaste={(event) => {
                          const text = event.clipboardData
                            .getData("text")
                            .trim();
                          if (!/^(?:kolbar1|DB1):/.test(text)) return;
                          event.preventDefault();
                          const match =
                            /^(?:kolbar1|DB1):([a-f0-9]{32}):([a-f0-9]{32}):([^:\s]+)$/.exec(
                              text,
                            );
                          if (!match || match[1] === match[2]) {
                            alert(
                              "کد اتصال معتبر نیست. آن را دوباره کپی کنید.",
                            );
                            return;
                          }
                          const fields = event.currentTarget.form!.elements;
                          for (const [i, key] of [
                            "project_id",
                            "channel_id",
                            "target",
                          ].entries()) {
                            (fields.namedItem(key) as HTMLInputElement).value =
                              match[i + 1];
                          }
                          setPasted(true);
                          alert("");
                        }}
                      />
                    </label>
                    <label>
                      شناسهٔ کانال
                      <input
                        required
                        pattern="[a-f0-9]{32}"
                        name="channel_id"
                      />
                    </label>
                  </>
                ) : (
                  <p className="hint">
                    فقط نام شاخه را وارد کنید، مثلاً <code>main</code>
                  </p>
                )}
                <label>
                  نام شاخهٔ مقصد
                  <input required name="target" placeholder="main" />
                </label>
                {pasted && role === "laptop" && (
                  <div role="status" className="hint">
                    <Check /> هر سه مقدار از کد اتصال خوانده شد.
                  </div>
                )}
                {role === "internal" && !session.remote && (
                  <div className="warn">
                    <p>ثبت پروژه غیرفعال است چون مخزنی انتخاب نشده است.</p>
                    <p>
                      راه‌انداز را با <kbd>Ctrl+C</kbd> ببندید و دوباره اجرا
                      کنید. در منوی شروع گزینهٔ ۲ را بزنید و مسیر کامل مخزن{" "}
                      <bdi>bare</bdi> یا نشانی مجاز <bdi>HTTPS</bdi> را وارد
                      کنید.
                    </p>
                  </div>
                )}
                <button
                  disabled={busy || (role === "internal" && !session.remote)}
                >
                  ثبت پروژه <ArrowLeft />
                </button>
              </form>
            )}
          </div>
          <SetupGuide
            mode={
              !session.ready
                ? "login"
                : role === "internal"
                  ? "internal"
                  : "laptop"
            }
          />
        </section>
      </main>
    );
  const table = (rows: Data[]) => (
    <section>
      <h2>{page === 0 ? "آخرین انتقال‌ها" : "فایل‌های قابل دریافت"}</h2>
      {!rows.length ? (
        <p>هنوز فایلی ثبت نشده است.</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "فایل",
                  "نوع",
                  "شناسهٔ بسته",
                  "زمان ساخت",
                  "وضعیت",
                  "دریافت",
                ].map((t) => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.m.package_id}>
                  <td>
                    <button
                      className="ghost"
                      onClick={() => show({ record: p })}
                    >
                      <FileBox />
                      {p.file?.endsWith("json")
                        ? "رسید"
                        : p.m.task_id || "devpack"}
                    </button>
                  </td>
                  <td>{labels[p.m.kind]}</td>
                  <td>
                    <Code short value={p.m.package_id} />
                  </td>
                  <td>{date(p.m.created_utc)}</td>
                  <td>
                    <span className="pill">{labels[p.state] || p.state}</span>
                  </td>
                  <td>
                    {p.file && p.state !== "Prepared" && (
                      <a
                        aria-label="دریافت فایل"
                        download
                        href={"/api/v1/download/" + p.m.package_id}
                      >
                        <Download />
                      </a>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
  return (
    <div className="shell">
      <aside>
        <Brand role={s.role} />
        <nav>
          {pages.map((p, i) => {
            const Icon = icons[i];
            return (
              <button
                key={i}
                className={page === i ? "selected" : ""}
                onClick={() => nav(i)}
                disabled={busy}
              >
                <Icon />
                {p}
              </button>
            );
          })}
          <GuideLink mode={laptop ? "laptop" : "internal"} />
        </nav>
        <footer>
          <Laptop />
          {laptop ? "لپ‌تاپ" : "نصب داخلی"} · محلی
        </footer>
      </aside>
      <main>
        <header>
          <div>
            <h1>
              {pages[page]}
              {page === 0 ? " پروژه" : ""}
            </h1>
            <span className="branch" dir="ltr">
              <GitBranch />
              {s.target.slice(11)}
            </span>
          </div>
          <button disabled={busy} onClick={() => nav(2)}>
            ورود فایل <Upload />
          </button>
        </header>
        {notice}
        <fieldset disabled={busy}>
          {s.intent && (
            <p className="warn">
              برای تکمیل انتقال نیمه‌تمام، همان فایل را دوباره وارد کنید.{" "}
              <Code value={s.intent} />
            </p>
          )}
          {page === 0 && (
            <div className="hero">
              <div>
                <h2>مبنای پذیرفته‌شده</h2>
                {base ? (
                  <Code value={base} short />
                ) : (
                  <p>
                    {s.pending
                      ? "منتظر رسید مبنای اولیه"
                      : laptop
                        ? "بستهٔ مبنای اولیه را وارد کنید."
                        : "مبنای اولیه را آماده کنید."}
                  </p>
                )}
                <div>
                  {laptop ? (
                    <button onClick={() => nav(base ? 1 : 2)}>
                      {base ? (
                        <>
                          <Plus />
                          تسک جدید
                        </>
                      ) : (
                        "ورود مبنا"
                      )}
                    </button>
                  ) : s.pending ? (
                    <button
                      onClick={() => {
                        nav(2);
                        select("confirm");
                      }}
                    >
                      ورود رسید
                    </button>
                  ) : (
                    <button onClick={() => run("preview")}>
                      پیش‌نمایش {base ? "به‌روزرسانی" : "مبنا"}
                    </button>
                  )}
                </div>
              </div>
              <Graph />
            </div>
          )}
          {page === 0 && !base && (
            <p className="first-transfer">
              {laptop
                ? "در «ورود مبنا» فایل devpack نصب داخلی را انتخاب کنید. اثر انگشت را از مسیری مستقل بگیرید و وارد کنید. سپس رسید را به نصب داخلی برگردانید."
                : s.pending
                  ? "بسته را به لپ‌تاپ منتقل کنید و اثر انگشت را جداگانه بفرستید. بعد از ورود بسته در لپ‌تاپ، رسید و اثر انگشت مستقل آن را در «ورود رسید» وارد کنید."
                  : "برای اتصال لپ‌تاپ، کد اتصال را از بخش «مشخصات اتصال» پایین صفحه کپی کنید. سپس پیش‌نمایش مبنا را باز کنید و پیش از ساخت بسته، تاریخچه و مجوز خروج را بررسی کنید."}
            </p>
          )}
          {packages
            .filter((p) => p.state === "Prepared")
            .map((p) => (
              <button
                key={p.m.package_id}
                onClick={() => run("recover_export", { pid: p.m.package_id })}
              >
                تکمیل ساخت بستهٔ نیمه‌تمام
              </button>
            ))}
          {v.record && (
            <section>
              <h2>مشخصات انتقال</h2>
              <BaleNotice result={v.record.bale_result} />
              <Code value={v.record.file || v.record.m.package_id} />
              <p>اثر انگشت فایل برای تطبیق مستقل</p>
              <Code
                value={
                  v.record.file?.endsWith("json")
                    ? v.record.receipt_sha256
                    : v.record.sha256
                }
              />
              <p>
                حجم بسته به بایت · {v.record.size || v.record.m.payload_bytes}
              </p>
            </section>
          )}
          {v.commits && (
            <section>
              <h2>پیش‌نمایش خروجی</h2>
              <Code value={v.base} /> ← <Code value={v.tip} />
              <pre>{v.commits}</pre>
              <Diff data={v.diff} />
              <p>
                بسته شامل تاریخچهٔ بازه و فایل‌های حذف‌شده است. مجوز خروج همهٔ
                محتوا را بررسی کنید.
              </p>
              <BaleNotice chat={v.bale_chat} />
              <button
                onClick={() =>
                  run("export", {
                    bale_chat: v.bale_chat,
                    token: v.token,
                    task_id: v.task_id,
                    approved: true,
                  })
                }
              >
                خروج تاریخچه را تأیید می‌کنم و بسته را می‌سازم
              </button>
            </section>
          )}
          {page === 0 && (
            <>
              {table(packages.slice(0, 8))}
              <section>
                <h2>مشخصات اتصال</h2>
                {!laptop && (
                  <div>
                    کد اتصال لپ‌تاپ{" "}
                    <Code
                      value={`kolbar1:${s.project_id}:${s.channel_id}:${s.target.slice(11)}`}
                    />
                  </div>
                )}
                {[
                  ["شناسهٔ پروژه", s.project_id],
                  ["شناسهٔ کانال", s.channel_id],
                  ["شاخهٔ مقصد", s.target],
                  ["نسخهٔ Git", s.git],
                  ["مبنا", base],
                  ...(!laptop
                    ? [
                        ["مخزن", s.remote],
                        ["آخرین مشاهده در " + date(s.observed), s.T],
                      ]
                    : []),
                ].map(([k, value]) => (
                  <div key={k}>
                    {k} <Code value={value} />
                  </div>
                ))}
              </section>
            </>
          )}
          {page === 1 && !laptop && v.id && (
            <section>
              <h2>مقصد درخواست ادغام</h2>
              <Code value={s.remote} /> · <Code value={s.target} />
            </section>
          )}
          {page === 1 &&
            (laptop ? (
              <section>
                <h2>تسک جدید</h2>
                {!base ? (
                  <p>ابتدا مبنا را وارد کنید.</p>
                ) : (
                  <form onSubmit={submit("task")}>
                    <label>
                      شناسهٔ انگلیسی تسک
                      <input
                        name="task_id"
                        pattern="[a-zA-Z0-9][a-zA-Z0-9_\-]{0,63}"
                        required
                      />
                    </label>
                    <button>ایجاد شاخه و مسیر مستقل</button>
                  </form>
                )}
                <p>تغییرات را در مسیر تسک با ویرایشگر خود کامیت کنید.</p>
                {Object.entries(s.tasks).map(([id, t]: [string, any]) => (
                  <article key={id}>
                    <b>{id}</b> · مبنا <Code value={t.B} short />
                    <p>
                      <Code value={t.path} />
                    </p>
                    <button onClick={() => run("preview", { task_id: id })}>
                      پیش‌نمایش بسته
                    </button>
                  </article>
                ))}
              </section>
            ) : (
              <>
                {v.id && <Review key={v.id} r={v} run={run} />}
                <section>
                  <h2>درخواست‌های بازبینی</h2>
                  {!Object.keys(s.reviews).length && (
                    <p>ابتدا بستهٔ تسک را وارد کنید.</p>
                  )}
                  {Object.values<Data>(s.reviews).map((r) => (
                    <article key={r.id}>
                      <button
                        className="light"
                        onClick={() => run("review", { pid: r.id })}
                      >
                        {s.packages[r.id].m.task_id} · {labels[r.state]} ·{" "}
                        {r.pr}
                      </button>
                      <Code value={r.id} />
                    </article>
                  ))}
                </section>
              </>
            ))}
          {page === 2 && (
            <section>
              <h2>انتخاب فایل انتقال</h2>
              <form
                key={mode}
                onSubmit={(e) => {
                  e.preventDefault();
                  run(
                    mode,
                    {
                      ...Object.fromEntries(new FormData(e.currentTarget)),
                      approved: true,
                    },
                    file,
                  );
                }}
              >
                <select
                  value={mode}
                  onChange={(e) => {
                    select(e.target.value);
                    show({});
                    upload(undefined);
                  }}
                >
                  <option value="receive">
                    بستهٔ {laptop ? "مبنا یا به‌روزرسانی" : "تسک"}
                  </option>
                  {laptop ? (
                    <option value="patch_preview">بازیابی Patch</option>
                  ) : (
                    <option value="confirm">رسید لپ‌تاپ</option>
                  )}
                </select>
                <input
                  aria-label="فایل"
                  onChange={(e) => {
                    upload(e.target.files?.[0]);
                    show({});
                  }}
                  type="file"
                  required
                />
                {mode === "patch_preview" ? (
                  <label>
                    تسک تازه برای بازیابی
                    <input required name="task_id" />
                  </label>
                ) : (
                  <label>
                    هش SHA-256 از مسیر مستقل
                    <input required name="expected" pattern="[a-f0-9]{64}" />
                  </label>
                )}
                <button disabled={!file}>
                  {mode === "patch_preview"
                    ? "مشاهدهٔ تغییرات"
                    : "تطبیق و پذیرش فایل"}
                </button>
              </form>
              {v.raw && (
                <>
                  <pre>{v.raw}</pre>
                  <Diff data={v.diff} />
                  <button
                    onClick={() =>
                      run("stage", {
                        token: v.token,
                        task_id: v.task_id,
                        approved: true,
                      })
                    }
                  >
                    اعمال در تسک برای کامیت دستی
                  </button>
                </>
              )}
            </section>
          )}
          {page === 3 && table(packages.filter((p) => p.file))}
          {page === 4 && (
            <section>
              <h2>رویدادهای محلی</h2>
              {s.events.map(([at, action, result]: string[], i: number) => (
                <article key={i}>
                  {date(at)} ·{" "}
                  <code>
                    {action} / {result}
                  </code>
                </article>
              ))}
            </section>
          )}
        </fieldset>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
