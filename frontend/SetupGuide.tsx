import { BookOpen } from "lucide-react";

const steps = {
  login: [
    [
      "پنجرهٔ راه‌انداز را باز نگه دارید",
      "کنار آدرس همین صفحه، کد ورود با عنوان One-time code چاپ شده است.",
    ],
    [
      "کد همین پورت را کپی کنید",
      "در دمو دو آدرس دارید. شمارهٔ پورت را با عدد انتهای آدرس مرورگر تطبیق دهید.",
    ],
    [
      "وارد شوید",
      "فقط کد را در کادر بچسبانید. در دمو هر دو پروژه از قبل آماده‌اند.",
    ],
  ],
  internal: [
    [
      "شاخه را مشخص کنید",
      <>
        نام شاخهٔ موجود در مخزن را بنویسید. از مسیر پوشه یا پیشوند{" "}
        <bdi dir="ltr">refs/heads/</bdi> استفاده نکنید.
      </>,
    ],
    [
      "کد اتصال را بردارید",
      "بعد از ثبت، در نمای کلی به «مشخصات اتصال» بروید و کد اتصال لپ‌تاپ را کپی کنید.",
    ],
    [
      "مبنای اولیه را بسازید",
      "با «پیش‌نمایش مبنا» تاریخچه را بررسی کنید. اگر مجوز خروج دارید، بسته را بسازید.",
    ],
  ],
  laptop: [
    [
      "از نصب داخلی شروع کنید",
      "در نمای کلی نصب داخلی، از بخش «مشخصات اتصال» کد اتصال لپ‌تاپ را کپی کنید.",
    ],
    [
      "کد را بچسبانید",
      <>
        کد با <bdi dir="ltr">kolbar1:</bdi> شروع می‌شود. آن را در کادر شناسهٔ پروژه
        بچسبانید تا هر سه مقدار پر شوند.
      </>,
    ],
    [
      "اطلاعات را بررسی کنید",
      "شاخه و هر دو شناسه را با نصب داخلی تطبیق دهید. بعد از ثبت، بستهٔ مبنا را وارد کنید.",
    ],
  ],
} as const;

export function GuideLink({ mode }: { mode: keyof typeof steps }) {
  return (
    <a
      className="manual-link"
      href={mode === "login" ? "/assets/setup.html" : `/assets/setup.html#${mode}`}
      target="_blank"
      rel="noopener"
      title="باز کردن راهنمای آفلاین در زبانهٔ جدید"
    >
      <BookOpen /> راهنمای نصب و تنظیمات
    </a>
  );
}

export function SetupGuide({ mode }: { mode: keyof typeof steps }) {
  return (
    <div className="guide">
      <h2>
        <BookOpen />
        {mode === "login"
          ? "راهنمای ورود"
          : mode === "internal"
            ? "راه‌اندازی نصب داخلی"
            : "اتصال لپ‌تاپ"}
      </h2>
      <ol>
        {steps[mode].map(([title, text]) => (
          <li key={title}>
            <strong>{title}</strong>
            <small>{text}</small>
          </li>
        ))}
      </ol>
      {mode === "login" ? (
        <details>
          <summary>کد منقضی شده؟</summary>
          <small>
            برای نصب ثبت‌شده، راه‌انداز را با <kbd>Ctrl+C</kbd> ببندید و با همان
            مسیر داده دوباره اجرا کنید. اجرای مجدد دمو یک آزمایشگاه تازه
            می‌سازد.
          </small>
        </details>
      ) : mode === "laptop" ? (
        <details>
          <summary>چطور دستی وارد کنم؟</summary>
          <small>
            دو شناسهٔ متفاوت ۳۲ کاراکتری را جداگانه کپی کنید. برای شاخه‌ای مثل{" "}
            <code>refs/heads/main</code> فقط <code>main</code> را بنویسید.
          </small>
        </details>
      ) : (
        <details>
          <summary>فقط می‌خواهید امتحان کنید؟</summary>
          <small>
            در پوشهٔ برنامه، روی لینوکس <code>sh start.sh --demo</code> یا در
            ویندوز <code>start.cmd --demo</code> را اجرا کنید. دمو با شاخهٔ{" "}
            <code>trunk</code> آماده است.
          </small>
        </details>
      )}
      <GuideLink mode={mode} />
    </div>
  );
}
