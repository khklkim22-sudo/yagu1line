// 관리자 로그인용 Supabase 연결 (서버 전용). 설계 docs/yagu/ADMIN_DESIGN.md D1: 이메일 매직 링크.
// 세션은 쿠키에 저장되고(@supabase/ssr), 요청마다 새 연결을 만든다 (요청끼리 공유하면 안 된다 — 라이브러리 안내).
import "server-only";
import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";

export function supabaseEnv(): { url: string; key: string } | null {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY; // 공개 키 (RLS로 막혀 데이터는 못 읽는다). 서비스 키는 쓰지 않는다
  return url && key ? { url, key } : null;
}

export async function createSupabaseServer() {
  const env = supabaseEnv();
  if (!env) {
    throw new Error("NEXT_PUBLIC_SUPABASE_URL·NEXT_PUBLIC_SUPABASE_ANON_KEY가 없습니다. 최상위 .env를 확인하세요.");
  }
  const cookieStore = await cookies();
  return createServerClient(env.url, env.key, {
    cookies: {
      getAll: () => cookieStore.getAll(),
      setAll(cookiesToSet) {
        try {
          cookiesToSet.forEach(({ name, value, options }) => cookieStore.set(name, value, options));
        } catch {
          // 화면(서버 컴포넌트)에서는 쿠키를 쓸 수 없다 → 세션 갱신은 proxy.ts가 한다 (라이브러리 안내대로)
        }
      },
    },
  });
}
