// 관리자 DB 연결 (서버 전용). 접속 계정 yagu_admin (db/yagu/migrations/013, 설계 D2):
// DELETE 권한 없음, article.rss_desc 읽기 없음, 쓰기는 story·article.story_id·story_team·audit_log만.
// 반드시 requireAdmin()으로 관리자를 확인한 코드에서만 쓴다. 공개 화면은 lib/db.ts(yagu_web, 읽기 전용)를 쓴다.
import "server-only";
import postgres from "postgres";
import { loadRootEnv } from "../db";

function createAdminSql() {
  loadRootEnv("YAGU_ADMIN_DATABASE_URL");
  const url = process.env.YAGU_ADMIN_DATABASE_URL;
  if (!url) {
    throw new Error(
      "YAGU_ADMIN_DATABASE_URL이 없습니다. 저장소 최상위 .env에 추가하세요 (db/yagu/migrations/013 주석 참고).",
    );
  }
  return postgres(url, {
    prepare: false, // Supabase 풀러 (lib/db.ts와 같은 이유)
    max: 2,
    idle_timeout: 20,
    connect_timeout: 15,
    connection: { application_name: "yagu-admin" },
  });
}

const globalForAdminSql = globalThis as unknown as { yaguAdminSql?: ReturnType<typeof postgres> };

export function getAdminSql() {
  globalForAdminSql.yaguAdminSql ??= createAdminSql();
  return globalForAdminSql.yaguAdminSql;
}

/** 관리자 첫 화면: 사건 상태별 개수 (yagu_admin 연결 확인 겸) */
export async function getStoryStatusCounts(): Promise<{ status: string; count: number }[]> {
  const sql = getAdminSql();
  const rows = await sql<{ status: string; count: string }[]>`
    select status, count(*) as count from story group by status order by status
  `;
  return rows.map((r) => ({ status: r.status, count: Number(r.count) }));
}
