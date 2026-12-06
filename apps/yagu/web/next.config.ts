import path from "node:path";
import type { NextConfig } from "next";

// 저장소 최상위 .env를 읽는다 (비밀값은 .env에만, 코드·Git에 넣지 않는다).
// npm run dev/build/start는 apps/yagu/web에서 실행된다 → 최상위는 세 단계 위.
// 빌드 때 읽어야 NEXT_PUBLIC_SUPABASE_URL 등 NEXT_PUBLIC_ 값이 화면 코드에 들어간다 (관리자 로그인, 관리자 1회차).
// 이미 있는 환경 변수는 덮어쓰지 않는다 (시험할 때 명령줄에서 준 값이 우선).
try {
  process.loadEnvFile(path.resolve(process.cwd(), "../../../.env"));
} catch {
  // .env가 없으면 넘어간다. DB 연결·로그인 코드가 필요한 값이 없을 때 안내 메시지를 낸다
}

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
};

export default nextConfig;
