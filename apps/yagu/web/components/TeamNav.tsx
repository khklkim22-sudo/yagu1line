// 구단 바로가기 (10개 구단, 가로 스크롤)
import Link from "next/link";
import type { Team } from "@/lib/stories";

export function TeamNav({ teams, current }: { teams: Team[]; current?: string }) {
  return (
    <nav className="team-nav" aria-label="구단">
      {teams.map((t) => (
        <Link
          key={t.code}
          href={`/team/${t.code}`}
          className={t.code === current ? "chip chip-on" : "chip"}
          aria-current={t.code === current ? "page" : undefined}
        >
          {t.shortName}
        </Link>
      ))}
    </nav>
  );
}
