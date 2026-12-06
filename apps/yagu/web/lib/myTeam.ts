// 응원팀 (내 팀) — 브라우저 localStorage에 구단 코드 하나만 저장한다 (웹 2회차 결정 A, PRD 기능 2: 회원가입 없이)
// 서버·DB에는 저장하지 않는다. 브라우저 컴포넌트("use client")에서만 쓴다.
import { useSyncExternalStore } from "react";

const KEY = "yagu.myTeam";
const EVENT = "yagu:myteam"; // 같은 탭 안의 다른 컴포넌트에 알리기 (다른 탭은 storage 이벤트로 알 수 있다)

function read(): string | null {
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null; // 사생활 보호 모드 등으로 저장소를 못 쓰면 '내 팀 없음'
  }
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(EVENT, onChange);
  };
}

/** 저장된 내 팀 구단 코드 (예: "samsung"). 없으면 null. 서버에서 그릴 때는 항상 null */
export function useMyTeam(): string | null {
  return useSyncExternalStore(subscribe, read, () => null);
}

/** 내 팀 저장 (null이면 해제) */
export function setMyTeam(code: string | null) {
  try {
    if (code) window.localStorage.setItem(KEY, code);
    else window.localStorage.removeItem(KEY);
  } catch {
    return;
  }
  window.dispatchEvent(new Event(EVENT));
}
