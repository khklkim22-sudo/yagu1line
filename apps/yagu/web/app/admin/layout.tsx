// /admin 아래 공통: 검색 엔진에 노출하지 않는다. 관리자 확인은 각 화면의 requireAdmin()이 한다
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "관리자 – 야구한줄",
  robots: { index: false, follow: false },
};

export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  return <>{children}</>;
}
