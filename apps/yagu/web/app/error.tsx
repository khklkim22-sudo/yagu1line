"use client"; // 오류 화면은 브라우저 컴포넌트여야 한다 (Next.js 규칙)
// DB 접속 실패 등 예상하지 못한 오류가 나면 보여 주는 화면 (웹 3회차).
// 오류 내용(접속 정보가 섞일 수 있음)은 화면에 내보내지 않고, 개발 중에는 브라우저 콘솔에만 남긴다.
import { useEffect } from "react";
import Link from "next/link";

export default function ErrorPage({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <div className="empty">
      <p>소식을 불러오지 못했습니다.</p>
      <p>잠시 후 다시 시도해 주세요.</p>
      <div className="error-actions">
        <button type="button" className="my-team-btn" onClick={() => retry()}>
          다시 시도
        </button>
        <Link href="/" className="my-team-btn">
          홈으로
        </Link>
      </div>
    </div>
  );
}
