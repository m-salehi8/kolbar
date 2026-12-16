const base = "/api/v1/";
let csrf = "";
export type Data = Record<string, any>;
const errors: Record<string, string> = {
  SESSION:
    "کد ورود معتبر نیست یا نشست به پایان رسیده است. راه‌انداز را دوباره اجرا کنید.",
  BAD_DIGEST: "اثر انگشت فایل مطابقت ندارد. هش را از فرستنده بگیرید.",
  WRONG_BRANCH: "به شاخهٔ ثبت‌شده برگردید.",
  BASE_MISSING: "کامیت مبنا در این مخزن وجود ندارد.",
  DIRTY: "پوشهٔ کاری تمیز نیست. ابتدا تغییرات محلی و فایل‌های ثبت‌نشده را بررسی کنید.",
  EMPTY_TASK: "تسک با مبنا تفاوتی ندارد.",
  WRONG_CHANNEL: "پروژه، کانال یا شاخهٔ مقصد اشتباه است.",
  OUT_OF_ORDER: "ابتدا بستهٔ مربوط به مبنای قبلی را وارد کنید.",
  TARGET_MOVED: "شاخهٔ مقصد تغییر کرده است. بازبینی را تازه کنید.",
  OFFLINE: "مخزن داخلی در دسترس نیست. اتصال را بررسی کنید.",
  PROFILE_MISSING:
    "پروفایل checks.json تنظیم نشده است. انتشار تا اجرای بررسی‌ها بسته می‌ماند.",
  ISOLATION_UNAVAILABLE: "محیط آزمایش جداگانه در دسترس نیست.",
  UP_TO_DATE: "شاخهٔ داخلی با مبنای تأییدشده یکسان است.",
  SECRET_HISTORY:
    "در تاریخچه اطلاعات حساس پیدا شد. حذف در آخرین کامیت کافی نیست.",
  POLICY_BLOCKED: "مسیر ممنوع است. تاریخچه را بررسی کنید.",
  INVALID_TASK: "شناسه یا مبنای تسک معتبر نیست.",
  BUSY: "عملیات دیگری در حال اجراست. دوباره تلاش کنید.",
  GIT_FAILED: "عملیات Git انجام نشد. مسیر، شاخه و دسترسی را بررسی کنید.",
  CHECKS_FAILED: "بررسی پروژه ناموفق بود. تغییرات را اصلاح کنید.",
  REVIEW_EXISTS: "شاخهٔ بازبینی با نسخه‌ای دیگر وجود دارد.",
  HISTORY_REWRITE: "تاریخچه تغییر کرده است. مبنا را در مسیری تازه بسازید.",
  AWAITING_RECEIPT: "ابتدا رسید قبلی را وارد کنید.",
  ARCHIVE: "ساختار فایل معتبر نیست.",
  TOO_LARGE: "حجم فایل از حد مجاز بیشتر است.",
  RECEIPT_MISMATCH: "رسید مربوط به انتقال باز نیست.",
};
export async function api(
  route: string,
  params?: Data,
  file?: File,
): Promise<Data> {
  let init: RequestInit = {};
  if (params) {
    const body = new FormData();
    if (route === "login") body.set("token", params.token);
    else body.set("params", JSON.stringify(params));
    if (file) body.set("file", file);
    init = {
      method: "POST",
      body,
      headers: {
        "X-CSRFToken": csrf,
        "Idempotency-Key": crypto.randomUUID().replaceAll("-", ""),
      },
    };
  }
  const resp = await fetch(base + route, init);
  const value = await resp.json();
  if (!resp.ok)
    throw Error(
      [
        errors[value.code] ||
          "عملیات متوقف شد. ورودی و وضعیت پروژه را بررسی کنید.",
        value.code,
        value.message,
        value.correlation_id,
      ].join(" · "),
    );
  if (value.csrf) csrf = value.csrf;
  if (resp.status === 202) {
    await new Promise((resolve) => setTimeout(resolve, 350));
    return api("jobs/" + value.job_id);
  }
  return value.data ?? value;
}
