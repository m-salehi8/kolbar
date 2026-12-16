import { useLayoutEffect, useState } from "react";
import { GitBranch, Check, Copy } from "lucide-react";
import type { Data } from "./api";

export const date = (at: string) =>
  new Date(at).toLocaleString("fa-IR", {
    dateStyle: "short",
    timeStyle: "short",
  });
export function Brand({ role }: { role?: string }) {
  const edition =
    role === "internal" ? "Receiver" : role === "laptop" ? "Publisher" : "";
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.edition = edition;
    document.title = edition
      ? edition + " | کولبر"
      : "کولبر | انتقال آفلاین Git";
    document.querySelector<HTMLLinkElement>('link[rel="icon"]')!.href =
      edition === "Receiver" ? "/assets/receiver.svg" : "/assets/mark.svg";
    document
      .querySelector('meta[name="theme-color"]')!
      .setAttribute("content", getComputedStyle(root).backgroundColor);
  }, [edition]);
  return (
    <div className="brand" dir="ltr">
      <GitBranch size={42} />
      <div>
        کولبر
        {edition ? (
          <span className="edition">{edition}</span>
        ) : (
          <small dir="rtl">انتقال آفلاین Git</small>
        )}
      </div>
    </div>
  );
}
export function Code({
  value,
  short = false,
}: {
  value: string;
  short?: boolean;
}) {
  const [done, set] = useState(false);
  return value ? (
    <span className="code" dir="ltr">
      <code title={value}>{short ? value.slice(0, 10) : value}</code>
      <button
        aria-label="کپی"
        className="ghost"
        onClick={async () => {
          await navigator.clipboard.writeText(value);
          set(true);
          setTimeout(() => set(false), 1500);
        }}
      >
        {done ? <Check /> : <Copy />}
      </button>
    </span>
  ) : (
    <span>ثبت نشده</span>
  );
}
export function Diff({ data }: { data: Data }) {
  return (
    <>
      {data.risks.length > 0 && (
        <div className="warn">
          نیازمند توجه <bdi>{data.risks.join(" · ")}</bdi>
        </div>
      )}
      <pre>{data.files.join("  ") || "بدون تغییر"}</pre>
      <pre className="patch">
        {data.patch.split("\n").map((line: string, i: number) => (
          <div
            key={i}
            className={
              line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : ""
            }
          >
            {line || " "}
          </div>
        ))}
      </pre>
      {data.truncated && (
        <p className="warn">
          فقط قسمت اول اختلاف نمایش داده شده است. پیش از تأیید کل تغییرات را در
          Git بررسی کنید.
        </p>
      )}
    </>
  );
}

export function BaleNotice({ chat, result }: { chat?: string; result?: string }) {
  if (chat === "invalid" || result === "invalid")
    return <p className="warn">تنظیمات بله نامعتبر است. خروجی فقط محلی است.</p>;
  if (chat)
    return <p className="warn">با تأیید، فایل و هش آن به گفت‌وگوی خصوصی بله با شناسهٔ <bdi>{chat}</bdi> هم ارسال می‌شوند.</p>;
  if (result === "sent")
    return <p role="status">فایل و هش به بله ارسال شدند.</p>;
  if (result === "large")
    return <p className="warn">فایل بیش از ۵۰ مگابایت است و به بله ارسال نشد.</p>;
  if (result)
    return <p className="warn">ارسال به بله تأیید نشد. فایل محلی آماده است.</p>;
  return null;
}
