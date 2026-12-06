"use client";
// 구단 바로가기 (10개 구단, 가로 스크롤). 내 팀이 있으면 맨 앞에 ★로 표시 (웹 2회차 결정 B)
import Link from "next/link";
import { useMyTeam } from "@/lib/myTeam";
import type { Team } from "@/lib/stories";

export function TeamNav({ teams, current }: { teams: Team[]; current?: string }) {
  const myTeam = useMyTeam();
  const ordered = myTeam
    ? [...teams.filter((t) => t.code === myTeam), ...teams.filter((t) => t.code !== myTeam)]
    : teams;
  return (
    <nav className="team-nav" aria-label="구단">
      {ordered.map((t) => (
        <Link
          key={t.code}
          href={`/team/${t.code}`}
          className={t.code === current ? "chip chip-on" : "chip"}
          aria-current={t.code === current ? "page" : undefined}
        >
          {t.code === myTeam ? `★ ${t.shortName}` : t.shortName}
        </Link>
      ))}
    </nav>
  );
}
