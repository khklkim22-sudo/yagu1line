// 팀 피드 `/team/lg`: 그 구단 태그가 붙은 사건, 최근 순 50개
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { MyTeamButton } from "@/components/MyTeamButton";
import { StoryList } from "@/components/StoryCard";
import { TeamNav } from "@/components/TeamNav";
import { getTeams, getTeamStories } from "@/lib/stories";

export default function TeamPage(props: PageProps<"/team/[code]">) {
  return (
    <Suspense fallback={<p className="loading">불러오는 중…</p>}>
      <TeamContent params={props.params} />
    </Suspense>
  );
}

async function TeamContent({ params }: { params: PageProps<"/team/[code]">["params"] }) {
  await connection();
  const { code } = await params;
  const teams = await getTeams();
  const team = teams.find((t) => t.code === code.toLowerCase());
  if (!team) notFound();
  const stories = await getTeamStories(team.teamId);
  return (
    <>
      <TeamNav teams={teams} current={team.code} />
      <div className="page-head">
        <h1 className="page-title">{team.nameKo}</h1>
        <MyTeamButton code={team.code} />
      </div>
      <StoryList stories={stories} empty="이 구단의 사건이 아직 없습니다." />
    </>
  );
}
