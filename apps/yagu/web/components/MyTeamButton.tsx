"use client";
// 팀 피드의 "내 팀으로 저장" 버튼. 저장된 팀이면 "★ 내 팀", 다시 누르면 해제
import { setMyTeam, useMyTeam } from "@/lib/myTeam";

export function MyTeamButton({ code }: { code: string }) {
  const myTeam = useMyTeam();
  const isMine = myTeam === code;
  return (
    <button
      type="button"
      className={isMine ? "my-team-btn my-team-btn-on" : "my-team-btn"}
      aria-pressed={isMine}
      onClick={() => setMyTeam(isMine ? null : code)}
    >
      {isMine ? "★ 내 팀" : "☆ 내 팀으로 저장"}
    </button>
  );
}
