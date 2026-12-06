// /admin 경로의 로그인 세션 갱신 (Next.js 16에서 middleware 이름이 proxy로 바뀜).
// 여기서는 만료된 토큰을 새로 고쳐 쿠키에 다시 쓰기만 한다. **관리자인지 판단은 하지 않는다** —
// 판단은 각 관리자 화면의 서버 코드(requireAdmin)가 매 요청마다 한다 (Next.js 문서: proxy는 가벼운 1차 검사용).
import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

export async function proxy(request: NextRequest) {
  let response = NextResponse.next({ request });
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !key) return response; // 설정 전: 관리자 화면이 로그인 화면으로 보낸다

  const supabase = createServerClient(url, key, {
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll(cookiesToSet, headers) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
        Object.entries(headers).forEach(([k, v]) => response.headers.set(k, v)); // 세션 응답이 캐시되지 않게 (라이브러리 안내)
      },
    },
  });
  await supabase.auth.getUser(); // 필요하면 토큰 갱신 → setAll
  return response;
}

export const config = {
  matcher: ["/admin/:path*"],
};
