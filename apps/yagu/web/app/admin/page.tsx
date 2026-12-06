// 관리자 첫 화면 `/admin` (관리자 1회차): 로그인한 이메일, 사건 상태별 개수(yagu_admin 연결 확인), 로그아웃.
// 검수 목록은 /admin/stories (2회차), 사건 편집은 관리자 3회차 (docs/yagu/ADMIN_DESIGN.md 6장)
import { Suspense } from "react";
import Link from "next/link";
import { requireAdmin } from "@/lib/admin/auth";
import { getStoryStatusCounts } from "@/lib/admin/db";
import { signOut } from "./actions";

const STATUS_KO: Record<string, string> = {
  draft: "검수 전 (draft)",
  published: "게시 (published)",
  hidden: "숨김 (hidden)",
  merged: "합쳐짐 (merged)",
};

export default function AdminHomePage() {
  return (
    <section className="admin">
      <Suspense fallback={<p className="loading">확인 중…</p>}>
        <AdminHome />
      </Suspense>
    </section>
  );
}

async function AdminHome() {
  const admin = await requireAdmin(); // 관리자가 아니면 여기서 로그인 화면으로
  const counts = await getStoryStatusCounts();
  return (
    <>
      <div className="page-head">
        <h1 className="page-title">관리자</h1>
        <form action={signOut}>
          <button type="submit" className="my-team-btn">
            로그아웃
          </button>
        </form>
      </div>
      <p className="detail-sub">{admin.email} 로 로그인했습니다.</p>

      <h2 className="section-title">사건 상태</h2>
      <ul className="article-list">
        {counts.map((c) => (
          <li key={c.status}>
            <span>
              {STATUS_KO[c.status] ?? c.status} · <strong>{c.count}</strong>개
            </span>
          </li>
        ))}
      </ul>

      <p>
        <Link href="/admin/stories" className="my-team-link">
          검수 목록 열기 →
        </Link>
      </p>

      <h2 className="section-title">다음 회차</h2>
      <p className="detail-sub">사건 편집: 요약 수정·대표 기사·분리·합치기 (3회차)</p>
    </>
  );
}
