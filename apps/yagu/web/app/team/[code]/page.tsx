// 팀 피드 `/team/lg`: 그 구단 태그가 붙은 사건, 최근 순 50개씩 (?page=N)
import type { Metadata } from "next";
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { MoreLink } from "@/components/MoreLink";
import { MyTeamButton } from "@/components/MyTeamButton";
import { StoryList } from "@/components/StoryCard";
import { TeamNav } from "@/components/TeamNav";
import { getTeams, getTeamStories, parsePage } from "@/lib/stories";

// 브라우저 탭·공유 미리보기 제목: "삼성 라이온즈 소식 – 야구한줄" (웹 3회차)
export async function generateMetadata(props: PageProps<"/team/[code]">): Promise<Metadata> {
  const { code } = await props.params;
  const team = (await getTeams()).find((t) => t.code === code.toLowerCase());
  if (!team) return { title: "야구한줄" };
  return {
    title: `${team.nameKo} 소식 – 야구한줄`,
    description: `${team.nameKo} 관련 KBO 뉴스를 사건별로 묶어 한 줄로 정리합니다.`,
  };
}

export default function TeamPage(props: PageProps<"/team/[code]">) {
  return (
    <Suspense fallback={<p className="loading">불러오는 중…</p>}>
      <TeamContent params={props.params} searchParams={props.searchParams} />
    </Suspense>
  );
}

async function TeamContent({
  params,
  searchParams,
}: {
  params: PageProps<"/team/[code]">["params"];
  searchParams: PageProps<"/team/[code]">["searchParams"];
}) {
  await connection();
  const { code } = await params;
  const page = parsePage((await searchParams).page);
  const teams = await getTeams();
  const team = teams.find((t) => t.code === code.toLowerCase());
  if (!team) notFound();
  const { stories, hasMore } = await getTeamStories(team.teamId, page);
  return (
    <>
      <TeamNav teams={teams} current={team.code} />
      <div className="page-head">
        <h1 className="page-title">
          {team.nameKo}
          {page > 1 && <span className="page-no"> · {page}쪽</span>}
        </h1>
        <MyTeamButton code={team.code} />
      </div>
      <StoryList stories={stories} empty={page === 1 ? "이 구단의 사건이 아직 없습니다." : "더 이상 사건이 없습니다."} />
      <MoreLink basePath={`/team/${team.code}`} nextPage={page + 1} show={hasMore} />
    </>
  );
}
