// 사건 카드 조회 (서버 전용, 읽기만). 화면 규칙은 여기 SQL에서 지킨다.
//
// 화면 규칙 (apps/yagu/CLAUDE.md, PRD 9장)
//   - 합쳐진 사건(status 'merged')과 숨긴 사건(hidden)은 보이지 않는다. 지금은 draft도 보인다 (로컬 개발 단계, 게시 흐름 없음)
//   - 해외야구: 해외야구 태그(team 99)'만' 붙은 사건은 보이지 않는다. KBO 구단 태그도 있으면 보인다 (3단계 1회차 결정 B)
//   - 구단 목록·구단 칩에서 team 99는 뺀다
//   - rss_desc는 읽지 않는다 (yagu_web 계정은 권한도 없다)
//   - 홈에서는 사진 사건(모든 기사 제목이 [포토]·[사진]·[화보]로 시작)을 각 구역 맨 아래로 내린다 (12/6 결정 (가)).
//     팀 피드·상세는 그대로. 머리말 목록은 배치의 apps/yagu/batch/config/summary_rules.yaml photo_prefixes와 같게 유지한다
import "server-only";
import { cache } from "react";
import type postgres from "postgres";
import { getSql } from "./db";

type Fragment = postgres.Fragment; // SQL 조각 (값은 자동으로 안전하게 바인딩된다)

export const OVERSEAS_TEAM_ID = 99;

// summary_rules.yaml photo_prefixes와 같게 (LIKE 패턴, '[' ']'는 LIKE에서 특수 문자가 아니다)
const PHOTO_PREFIXES = ["[포토]", "[사진]", "[화보]"];
export const PHOTO_PATTERNS = PHOTO_PREFIXES.map((p) => `${p}%`);

export type TeamChip = { code: string; name: string };

export type StoryCard = {
  storyId: number;
  summary: string | null; // 한 줄 요약. 없으면(사진 사건·검사 실패) 화면은 대표 제목을 쓴다
  headline: string;
  articleCount: number;
  lastAt: Date;
  teams: TeamChip[];
};

export type StoryArticle = {
  articleId: number;
  title: string;
  url: string;
  source: string;
  publishedAt: Date;
};

export type StoryDetail = StoryCard & { firstAt: Date; articles: StoryArticle[] };

export type Team = { teamId: number; code: string; nameKo: string; shortName: string };

/** 쪽 나누기 결과: 이번 쪽 카드 + 다음 쪽이 있는지 (웹 3회차 결정 A) */
export type StoryPage = { stories: StoryCard[]; hasMore: boolean };

export const EARLIER_PAGE_SIZE = 30; // 홈 '지난 소식' 한 쪽
export const TEAM_PAGE_SIZE = 50; // 팀 피드 한 쪽
const MAX_PAGE = 1000; // 터무니없는 쪽 번호로 큰 offset 조회를 막는다

/** 주소의 ?page= 값 → 1 이상 정수. 잘못된 값(abc, 0, -1, 너무 큼)은 1 */
export function parsePage(raw: string | string[] | undefined): number {
  const v = Array.isArray(raw) ? raw[0] : raw;
  if (!v || !/^\d{1,4}$/.test(v)) return 1;
  const n = Number(v);
  return n >= 1 && n <= MAX_PAGE ? n : 1;
}

// 한 개 더 읽어서 다음 쪽이 있는지 안다
function toPage(rows: CardRow[], size: number): StoryPage {
  return { stories: rows.slice(0, size).map(toCard), hasMore: rows.length > size };
}

type CardRow = {
  story_id: string; // bigint는 문자열로 온다
  summary_line: string | null;
  headline: string;
  article_count: number;
  last_at: Date;
  teams: TeamChip[] | null;
  photo_only: boolean;
};

function toCard(r: CardRow): StoryCard {
  return {
    storyId: Number(r.story_id),
    summary: r.summary_line,
    headline: r.headline,
    articleCount: r.article_count,
    lastAt: r.last_at,
    teams: r.teams ?? [],
  };
}

// 카드 공통: 보이는 사건 조건 + 구단 칩(team 99 제외). s는 story 별칭
function cardQuery(where: Fragment, orderLimit: Fragment) {
  const sql = getSql();
  return sql<CardRow[]>`
    select s.story_id, s.summary_line, s.headline, s.article_count, s.last_at,
           (select json_agg(json_build_object('code', lower(t.code), 'name', t.short_name) order by t.team_id)
              from story_team st join team t using (team_id)
             where st.story_id = s.story_id and t.team_id <> ${OVERSEAS_TEAM_ID}) as teams,
           not exists (select 1 from article a
                        where a.story_id = s.story_id
                          and not (ltrim(a.title) like any (${sql.array(PHOTO_PATTERNS)}))) as photo_only
      from story s
     where s.status in ('draft', 'published')
       and s.article_count > 0
       and (not exists (select 1 from story_team o where o.story_id = s.story_id and o.team_id = ${OVERSEAS_TEAM_ID})
            or exists (select 1 from story_team k where k.story_id = s.story_id and k.team_id <> ${OVERSEAS_TEAM_ID}))
       ${where}
     ${orderLimit}
  `;
}

/** 홈 위쪽: 최근 24시간에 기사가 들어온 사건, 기사 많은 순 (결정 C). 사진 사건은 맨 아래 */
export async function getTopStories(limit = 20): Promise<StoryCard[]> {
  const sql = getSql();
  const rows = await cardQuery(
    sql`and s.last_at >= now() - interval '24 hours'`,
    sql`order by photo_only, s.article_count desc, s.last_at desc limit ${limit}`,
  );
  return rows.map(toCard);
}

/** 홈 아래쪽: 그 이전 소식, 최근 순 (결정 C). 사진 사건은 맨 아래. page는 1부터 */
export async function getEarlierStories(page = 1): Promise<StoryPage> {
  const sql = getSql();
  const rows = await cardQuery(
    sql`and s.last_at < now() - interval '24 hours'`,
    sql`order by photo_only, s.last_at desc, s.story_id desc
        limit ${EARLIER_PAGE_SIZE + 1} offset ${(page - 1) * EARLIER_PAGE_SIZE}`,
  );
  return toPage(rows, EARLIER_PAGE_SIZE);
}

/** KBO 10개 구단 (team 99 제외) */
export const getTeams = cache(async function getTeams(): Promise<Team[]> {
  const sql = getSql();
  const rows = await sql<{ team_id: number; code: string; name_ko: string; short_name: string }[]>`
    select team_id, code, name_ko, short_name from team where team_id <> ${OVERSEAS_TEAM_ID} order by team_id
  `;
  return rows.map((r) => ({ teamId: r.team_id, code: r.code.toLowerCase(), nameKo: r.name_ko, shortName: r.short_name }));
});

/** 팀 피드: 그 구단 태그가 붙은 사건, 최근 순. page는 1부터 */
export async function getTeamStories(teamId: number, page = 1): Promise<StoryPage> {
  const sql = getSql();
  const rows = await cardQuery(
    sql`and exists (select 1 from story_team m where m.story_id = s.story_id and m.team_id = ${teamId})`,
    sql`order by s.last_at desc, s.story_id desc
        limit ${TEAM_PAGE_SIZE + 1} offset ${(page - 1) * TEAM_PAGE_SIZE}`,
  );
  return toPage(rows, TEAM_PAGE_SIZE);
}

export type StoryLookup =
  | { kind: "found"; story: StoryDetail }
  | { kind: "merged"; mergedInto: number } // 합쳐진 사건 → 남은 사건으로 보낸다
  | { kind: "missing" };

/** 사건 상세: 요약 + 소속 기사(발행 순). 보이지 않는 사건은 missing */
export const getStory = cache(async function getStory(storyId: number): Promise<StoryLookup> {
  const sql = getSql();
  const [merged] = await sql<{ merged_into: string | null }[]>`
    select merged_into from story where story_id = ${storyId} and status = 'merged'
  `;
  if (merged?.merged_into) return { kind: "merged", mergedInto: Number(merged.merged_into) };

  const [row] = await cardQuery(sql`and s.story_id = ${storyId}`, sql``);
  if (!row) return { kind: "missing" };
  const [{ first_at }] = await sql<{ first_at: Date }[]>`select first_at from story where story_id = ${storyId}`;
  const articles = await sql<{ article_id: string; title: string; url: string; name: string; published_at: Date }[]>`
    select a.article_id, a.title, a.url, src.name, a.published_at
      from article a join source src on src.source_id = a.source_id
     where a.story_id = ${storyId}
     order by a.published_at, a.article_id
  `;
  return {
    kind: "found",
    story: {
      ...toCard(row),
      firstAt: first_at,
      articles: articles.map((a) => ({
        articleId: Number(a.article_id),
        title: a.title,
        url: a.url,
        source: a.name,
        publishedAt: a.published_at,
      })),
    },
  };
});
