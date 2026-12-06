"use client";
// 홈의 "★ 삼성 소식 보기 →" 링크 (웹 2회차 결정 B). 내 팀이 없으면 아무것도 그리지 않는다
import Link from "next/link";
import { useMyTeam } from "@/lib/myTeam";
import type { Team } from "@/lib/stories";

export function MyTeamLink({ teams }: { teams: Team[] }) {
  const myTeam = useMyTeam();
  const team = teams.find((t) => t.code === myTeam);
  if (!team) return null;
  return (
    <Link href={`/team/${team.code}`} className="my-team-link">
      ★ {team.shortName} 소식 보기 →
    </Link>
  );
}
