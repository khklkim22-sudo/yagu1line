import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "야구한줄",
  description: "흩어진 KBO 뉴스를 사건별로 묶어 한 줄로 정리합니다.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko">
      <body>
        <header className="site-header">
          <Link href="/" className="logo">
            야구한줄
          </Link>
          <span className="dev-badge">개발용 · 검수 전 사건 포함</span>
        </header>
        <main className="container">{children}</main>
      </body>
    </html>
  );
}
