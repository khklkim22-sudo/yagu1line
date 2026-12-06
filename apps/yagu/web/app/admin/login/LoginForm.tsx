"use client";
// 관리자 로그인 폼: 이메일 → 매직 링크 발송
import { useActionState } from "react";
import { sendMagicLink, type LoginState } from "../actions";

export function LoginForm({ linkError }: { linkError: boolean }) {
  const [state, action, pending] = useActionState<LoginState, FormData>(sendMagicLink, null);
  return (
    <form action={action} className="admin-form">
      {linkError && !state && (
        <p className="admin-notice">로그인 링크가 만료됐거나 다른 브라우저에서 열렸습니다. 다시 받아 주세요.</p>
      )}
      <label htmlFor="email">관리자 이메일</label>
      <input id="email" name="email" type="email" autoComplete="email" required maxLength={254} />
      <button type="submit" className="admin-btn" disabled={pending}>
        {pending ? "보내는 중…" : "로그인 링크 받기"}
      </button>
      {state && <p className="admin-notice">{state.message}</p>}
    </form>
  );
}
