// 화면 표시용 형식 (DB는 UTC, 화면은 KST — 최상위 CLAUDE.md 원칙 6)

const kstFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

/** 12. 06. 14:30 → "12-06 14:30" (KST) */
export function formatKst(d: Date): string {
  const parts = Object.fromEntries(kstFormat.formatToParts(d).map((p) => [p.type, p.value]));
  return `${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
}

/** 원문 링크는 http·https만 연결한다 (RSS에서 온 값이라 javascript: 같은 주소를 막는다) */
export function safeHttpUrl(url: string): string | null {
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.toString() : null;
  } catch {
    return null;
  }
}
