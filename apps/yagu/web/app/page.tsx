// 홈 `/`: 최근 24시간 사건(기사 많은 순) + 지난 소식(최근 순 30개)
import { Suspense } from "react";
import { connection } from "next/server";
import { MyTeamLink } from "@/components/MyTeamLink";
import { StoryList } from "@/components/StoryCard";
import { TeamNav } from "@/components/TeamNav";
import { getEarlierStories, getTeams, getTopStories } from "@/lib/stories";

export default function HomePage() {
  return (
    <Suspense fallback={<p className="loading">불러오는 중…</p>}>
      <HomeContent />
    </Suspense>
  );
}

async function HomeContent() {
  await connection(); // 요청마다 DB에서 새로 읽는다 (빌드 때 미리 만들지 않음)
  const [teams, top, earlier] = await Promise.all([getTeams(), getTopStories(), getEarlierStories()]);
  return (
    <>
      <TeamNav teams={teams} />
      <MyTeamLink teams={teams} />
      <section>
        <h2 className="section-title">최근 24시간 주요 사건</h2>
        <StoryList stories={top} empty="최근 24시간에 들어온 사건이 없습니다." />
      </section>
      <section>
        <h2 className="section-title">지난 소식</h2>
        <StoryList stories={earlier} empty="지난 소식이 없습니다." />
      </section>
    </>
  );
}
