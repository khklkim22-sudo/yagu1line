// 사건 상세 `/story/123`: 한 줄 요약 + 매체별 원문 링크 (기사 본문·설명은 보여 주지 않는다 — 저작권 원칙)
import { Suspense } from "react";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { connection } from "next/server";
import { formatKst, safeHttpUrl } from "@/lib/format";
import { getStory } from "@/lib/stories";

export default function StoryPage(props: PageProps<"/story/[id]">) {
  return (
    <Suspense fallback={<p className="loading">불러오는 중…</p>}>
      <StoryContent params={props.params} />
    </Suspense>
  );
}

async function StoryContent({ params }: { params: PageProps<"/story/[id]">["params"] }) {
  await connection();
  const { id } = await params;
  if (!/^\d{1,18}$/.test(id)) notFound();
  const found = await getStory(Number(id));
  if (found.kind === "merged") redirect(`/story/${found.mergedInto}`); // 합쳐진 사건 → 남은 사건
  if (found.kind === "missing") notFound();
  const s = found.story;
  return (
    <article className="detail">
      <div className="card-meta">
        {s.teams.map((t) => (
          <Link key={t.code} href={`/team/${t.code}`} className="chip">
            {t.name}
          </Link>
        ))}
      </div>
      <h1 className="detail-title">{s.summary ?? s.headline}</h1>
      <p className="detail-sub">
        기사 {s.articleCount}건 · {formatKst(s.firstAt)} ~ {formatKst(s.lastAt)}
      </p>
      <h2 className="section-title">원문 기사</h2>
      <ul className="article-list">
        {s.articles.map((a) => {
          const href = safeHttpUrl(a.url);
          return (
            <li key={a.articleId}>
              <span className="article-meta">
                {a.source} · {formatKst(a.publishedAt)}
              </span>
              {href ? (
                <a href={href} target="_blank" rel="noopener noreferrer">
                  {a.title}
                </a>
              ) : (
                <span>{a.title}</span>
              )}
            </li>
          );
        })}
      </ul>
    </article>
  );
}
