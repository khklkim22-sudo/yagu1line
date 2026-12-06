// 관리자 검수 목록 조회·일괄 게시/숨김 (서버 전용, yagu_admin). 관리자 2회차, 설계 docs/yagu/ADMIN_DESIGN.md 5장.
// 반드시 requireAdmin()으로 관리자를 확인한 코드에서만 부른다.
import "server-only";
import { PHOTO_PATTERNS } from "../stories";
import { getAdminSql } from "./db";

export const REVIEW_STATUSES = ["draft", "published", "hidden"] as const;
export type ReviewStatus = (typeof REVIEW_STATUSES)[number];
export const ADMIN_PAGE_SIZE = 50;
export const BULK_MAX = 100; // 한 번에 조작할 수 있는 사건 수 (한 쪽 50개 + 여유)

export type AdminFilter = { status: ReviewStatus; team: string | null; noSummary: boolean; page: number };

export type AdminArticle = { title: string; source: string; publishedAt: Date; url: string };
export type AdminStory = {
  storyId: number;
  status: string;
  headline: string;
  summary: string | null;
  summaryBy: string;
  articleCount: number;
  firstAt: Date;
  lastAt: Date;
  publishedAt: Date | null;
  reviewedAt: Date | null;
  teams: string[];
  photoOnly: boolean;
  articles: AdminArticle[];
};

type Row = {
  story_id: string;
  status: string;
  headline: string;
  summary_line: string | null;
  summary_by: string;
  article_count: number;
  first_at: Date;
  last_at: Date;
  published_at: Date | null;
  reviewed_at: Date | null;
  teams: string[] | null;
  photo_only: boolean;
  articles: { title: string; source: string; published_at: string; url: string }[] | null;
};

/** 주소의 검색 값 → 필터. 잘못된 값은 기본값(draft, 전체 구단, 1쪽) */
export function parseAdminFilter(sp: Record<string, string | string[] | undefined>): AdminFilter {
  const one = (k: string) => (Array.isArray(sp[k]) ? sp[k]?.[0] : sp[k]) as string | undefined;
  const status = REVIEW_STATUSES.find((s) => s === one("status")) ?? "draft";
  const teamRaw = one("team");
  const team = teamRaw && /^[a-z]{2,10}$/.test(teamRaw) ? teamRaw : null;
  const pageRaw = one("page");
  const page = pageRaw && /^\d{1,4}$/.test(pageRaw) && Number(pageRaw) >= 1 ? Number(pageRaw) : 1;
  return { status, team, noSummary: one("nosum") === "1", page };
}

/** 필터 선택용 구단 목록 (해외야구 포함 — 관리자는 해외야구 사건도 본다) */
export async function getAdminTeams(): Promise<{ code: string; name: string }[]> {
  const sql = getAdminSql();
  return sql<{ code: string; name: string }[]>`
    select lower(code) as code, short_name as name from team order by team_id
  `;
}

/** 검수 목록: 최근 사건 순, 한 쪽 50개 (+1개 더 읽어 다음 쪽 여부) */
export async function listAdminStories(f: AdminFilter): Promise<{ stories: AdminStory[]; hasMore: boolean }> {
  const sql = getAdminSql();
  const rows = await sql<Row[]>`
    select s.story_id, s.status, s.headline, s.summary_line, s.summary_by, s.article_count,
           s.first_at, s.last_at, s.published_at, s.reviewed_at,
           (select array_agg(t.short_name order by t.team_id)
              from story_team st join team t using (team_id) where st.story_id = s.story_id) as teams,
           not exists (select 1 from article a
                        where a.story_id = s.story_id
                          and not (ltrim(a.title) like any (${sql.array(PHOTO_PATTERNS)}))) as photo_only,
           (select json_agg(json_build_object('title', a.title, 'source', so.name,
                                              'published_at', a.published_at, 'url', a.url)
                            order by a.published_at, a.article_id)
              from article a join source so using (source_id) where a.story_id = s.story_id) as articles
      from story s
     where s.status = ${f.status}
       and s.article_count > 0
       ${f.noSummary ? sql`and s.summary_line is null` : sql``}
       ${
         f.team
           ? sql`and exists (select 1 from story_team st join team t using (team_id)
                              where st.story_id = s.story_id and lower(t.code) = ${f.team})`
           : sql``
       }
     order by s.last_at desc, s.story_id desc
     limit ${ADMIN_PAGE_SIZE + 1} offset ${(f.page - 1) * ADMIN_PAGE_SIZE}
  `;
  return {
    hasMore: rows.length > ADMIN_PAGE_SIZE,
    stories: rows.slice(0, ADMIN_PAGE_SIZE).map((r) => ({
      storyId: Number(r.story_id),
      status: r.status,
      headline: r.headline,
      summary: r.summary_line,
      summaryBy: r.summary_by,
      articleCount: r.article_count,
      firstAt: r.first_at,
      lastAt: r.last_at,
      publishedAt: r.published_at,
      reviewedAt: r.reviewed_at,
      teams: r.teams ?? [],
      photoOnly: r.photo_only,
      articles: (r.articles ?? []).map((a) => ({
        title: a.title,
        source: a.source,
        publishedAt: new Date(a.published_at),
        url: a.url,
      })),
    })),
  };
}

// 일괄 조작: 바꿀 수 있는 이전 상태 → 이후 상태 (관리자 2회차 계획, 12/6 승인)
export const BULK_ACTIONS = {
  publish: { from: ["draft", "hidden"], to: "published" },
  hide: { from: ["draft", "published"], to: "hidden" },
} as const;
export type BulkAction = keyof typeof BULK_ACTIONS;

export type BulkResult = { changed: number; skipped: number };

/**
 * 사건 여러 개를 게시·숨김한다. 트랜잭션 하나, 대상 행은 for update로 잠근다 (배치 save_merge와 같은 방식).
 * 바꿀 수 없는 상태(merged 등, 그 사이 배치가 합친 사건)는 건너뛰고 개수만 돌려준다.
 * 사건마다 audit_log 한 행 (누가, 무엇을, 이전 → 이후 상태). 게시는 처음 게시할 때만 published_at을 기록한다.
 */
export async function bulkSetStatus(ids: number[], action: BulkAction, actor: string): Promise<BulkResult> {
  const { from, to } = BULK_ACTIONS[action];
  const sql = getAdminSql();
  return sql.begin(async (tx) => {
    const locked = await tx<{ story_id: string; status: string }[]>`
      select story_id, status from story where story_id = any(${tx.array(ids)}::bigint[]) for update
    `;
    const targets = locked.filter((r) => (from as readonly string[]).includes(r.status));
    for (const r of targets) {
      await tx`
        update story
           set status = ${to},
               published_at = case when ${to} = 'published' then coalesce(published_at, now()) else published_at end,
               reviewed_at = now()
         where story_id = ${r.story_id}
      `;
      await tx`
        insert into audit_log (actor, action, story_id, detail)
        values (${actor}, ${action}, ${r.story_id}, ${tx.json({ from: r.status, to })})
      `;
    }
    return { changed: targets.length, skipped: ids.length - targets.length };
  });
}
