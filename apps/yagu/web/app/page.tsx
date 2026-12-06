// 홈 `/`: 최근 24시간 사건(기사 많은 순) + 지난 소식(최근 순 30개씩, ?page=2부터는 지난 소식만)
import { Suspense } from "react";
import { connection } from "next/server";
import { MoreLink } from "@/components/MoreLink";
import { MyTeamLink } from "@/components/MyTeamLink";
import { StoryList } from "@/components/StoryCard";
import { TeamNav } from "@/components/TeamNav";
import { getEarlierStories, getTeams, getTopStories, parsePage } from "@/lib/stories";

export default function HomePage(props: PageProps<"/">) {
  return (
    <Suspense fallback={<p className="loading">불러오는 중…</p>}>
      <HomeContent searchParams={props.searchParams} />
    </Suspense>
  );
}

async function HomeContent({ searchParams }: { searchParams: PageProps<"/">["searchParams"] }) {
  await connection(); // 요청마다 DB에서 새로 읽는다 (빌드 때 미리 만들지 않음)
  const page = parsePage((await searchParams).page);
  const [teams, top, earlier] = await Promise.all([
    getTeams(),
    page === 1 ? getTopStories() : Promise.resolve([]),
    getEarlierStories(page),
  ]);
  return (
    <>
      <TeamNav teams={teams} />
      <MyTeamLink teams={teams} />
      {page === 1 && (
        <section>
          <h2 className="section-title">최근 24시간 주요 사건</h2>
          <StoryList stories={top} empty="최근 24시간에 들어온 사건이 없습니다." />
        </section>
      )}
      <section>
        <h2 className="section-title">{page === 1 ? "지난 소식" : `지난 소식 · ${page}쪽`}</h2>
        <StoryList stories={earlier.stories} empty="지난 소식이 없습니다." />
        <MoreLink basePath="/" nextPage={page + 1} show={earlier.hasMore} />
      </section>
    </>
  );
}
