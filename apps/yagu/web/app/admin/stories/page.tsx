// 관리자 검수 목록 `/admin/stories` (관리자 2회차): 상태·구단·요약 없음 필터, 50개씩, 일괄 게시·숨김
import { Suspense } from "react";
import Link from "next/link";
import { requireAdmin } from "@/lib/admin/auth";
import {
  getAdminTeams,
  listAdminStories,
  parseAdminFilter,
  type AdminFilter,
} from "@/lib/admin/stories";
import { formatKst, safeHttpUrl } from "@/lib/format";
import { ReviewList, type ReviewItem } from "./ReviewList";

const STATUS_TABS = [
  { value: "draft", label: "검수 전" },
  { value: "published", label: "게시" },
  { value: "hidden", label: "숨김" },
] as const;

export default function AdminStoriesPage(props: PageProps<"/admin/stories">) {
  return (
    <section className="admin">
      <div className="page-head">
        <h1 className="page-title">검수 목록</h1>
        <Link href="/admin" className="my-team-btn">
          관리자 홈
        </Link>
      </div>
      <Suspense fallback={<p className="loading">불러오는 중…</p>}>
        <StoriesContent searchParams={props.searchParams} />
      </Suspense>
    </section>
  );
}

/** 현재 필터에서 일부만 바꾼 주소 (쪽 번호는 기본으로 1쪽) */
function hrefFor(f: AdminFilter, change: Partial<AdminFilter>): string {
  const n = { ...f, page: 1, ...change };
  const q = new URLSearchParams();
  if (n.status !== "draft") q.set("status", n.status);
  if (n.team) q.set("team", n.team);
  if (n.noSummary) q.set("nosum", "1");
  if (n.page > 1) q.set("page", String(n.page));
  const s = q.toString();
  return s ? `/admin/stories?${s}` : "/admin/stories";
}

async function StoriesContent({ searchParams }: { searchParams: PageProps<"/admin/stories">["searchParams"] }) {
  await requireAdmin();
  const f = parseAdminFilter(await searchParams);
  const [teams, { stories, hasMore }] = await Promise.all([getAdminTeams(), listAdminStories(f)]);

  const items: ReviewItem[] = stories.map((s) => ({
    storyId: s.storyId,
    headline: s.headline,
    summary: s.summary,
    summaryBy: s.summaryBy,
    articleCount: s.articleCount,
    lastAt: formatKst(s.lastAt),
    publishedAt: s.publishedAt ? formatKst(s.publishedAt) : null,
    teams: s.teams,
    photoOnly: s.photoOnly,
    articles: s.articles.map((a) => ({
      title: a.title,
      source: a.source,
      publishedAt: formatKst(a.publishedAt),
      url: safeHttpUrl(a.url),
    })),
  }));

  return (
    <>
      <nav className="team-nav" aria-label="상태">
        {STATUS_TABS.map((t) => (
          <Link key={t.value} href={hrefFor(f, { status: t.value })} className={f.status === t.value ? "chip chip-on" : "chip"}>
            {t.label}
          </Link>
        ))}
        <Link href={hrefFor(f, { noSummary: !f.noSummary })} className={f.noSummary ? "chip chip-on" : "chip"}>
          요약 없음만
        </Link>
      </nav>
      <nav className="team-nav" aria-label="구단">
        <Link href={hrefFor(f, { team: null })} className={f.team ? "chip" : "chip chip-on"}>
          전체
        </Link>
        {teams.map((t) => (
          <Link key={t.code} href={hrefFor(f, { team: t.code })} className={f.team === t.code ? "chip chip-on" : "chip"}>
            {t.name}
          </Link>
        ))}
      </nav>

      {/* 필터가 바뀌면 선택 상태를 새로 시작한다 */}
      <ReviewList key={hrefFor(f, { page: f.page })} items={items} status={f.status} />

      <div className="admin-pager">
        {f.page > 1 && <Link href={hrefFor(f, { page: f.page - 1 })}>← 이전 쪽</Link>}
        <span className="page-no">{f.page}쪽</span>
        {hasMore && <Link href={hrefFor(f, { page: f.page + 1 })}>다음 쪽 →</Link>}
      </div>
    </>
  );
}
