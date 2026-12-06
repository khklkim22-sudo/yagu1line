// 사건 카드 하나: 한 줄 요약(없으면 대표 제목), 기사 수, 마지막 기사 시각(KST), 구단
import Link from "next/link";
import { formatKst } from "@/lib/format";
import type { StoryCard as Story } from "@/lib/stories";

export function StoryCard({ story }: { story: Story }) {
  return (
    <article className="card">
      <Link href={`/story/${story.storyId}`} className="card-link">
        <p className="card-title">{story.summary ?? story.headline}</p>
        {story.summary && <p className="card-headline">{story.headline}</p>}
      </Link>
      <div className="card-meta">
        <span>기사 {story.articleCount}건</span>
        <span>{formatKst(story.lastAt)}</span>
        {story.teams.map((t) => (
          <Link key={t.code} href={`/team/${t.code}`} className="chip">
            {t.name}
          </Link>
        ))}
      </div>
    </article>
  );
}

export function StoryList({ stories, empty }: { stories: Story[]; empty: string }) {
  if (stories.length === 0) return <p className="empty">{empty}</p>;
  return (
    <div className="card-list">
      {stories.map((s) => (
        <StoryCard key={s.storyId} story={s} />
      ))}
    </div>
  );
}
