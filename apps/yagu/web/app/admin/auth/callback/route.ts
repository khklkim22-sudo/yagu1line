// 매직 링크 도착 `/admin/auth/callback?code=…` → 로그인 세션(쿠키)을 만들고 관리자 첫 화면으로.
// 링크를 받은 브라우저와 같은 브라우저에서 열어야 한다 (PKCE: 로그인 요청 때 쿠키에 둔 값으로 확인).
import { NextResponse, type NextRequest } from "next/server";
import { createSupabaseServer, supabaseEnv } from "@/lib/admin/supabase";

export async function GET(request: NextRequest) {
  const code = request.nextUrl.searchParams.get("code");
  if (code && supabaseEnv()) {
    const supabase = await createSupabaseServer();
    const { error } = await supabase.auth.exchangeCodeForSession(code);
    if (!error) return NextResponse.redirect(new URL("/admin", request.url));
    console.error("[admin] 로그인 링크 확인 실패:", error.message);
  }
  return NextResponse.redirect(new URL("/admin/login?error=link", request.url));
}
