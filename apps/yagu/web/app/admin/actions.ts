"use server";
// 관리자 로그인·로그아웃 (서버 액션). 설계 docs/yagu/ADMIN_DESIGN.md D1
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { isAdminEmail } from "@/lib/admin/auth";
import { createSupabaseServer, supabaseEnv } from "@/lib/admin/supabase";

export type LoginState = { message: string } | null;

// 허용 목록에 있든 없든 같은 안내를 보여 준다 → 화면으로는 누가 관리자인지 알 수 없다
const SENT_MESSAGE = "관리자 이메일이면 로그인 링크를 보냈습니다. 메일함을 확인해 주세요 (몇 분 걸릴 수 있습니다).";

export async function sendMagicLink(_prev: LoginState, formData: FormData): Promise<LoginState> {
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) || email.length > 254) {
    return { message: "이메일 형식을 확인해 주세요." };
  }
  if (!supabaseEnv()) {
    return { message: "로그인 설정이 아직 없습니다 (NEXT_PUBLIC_SUPABASE_URL·ANON_KEY)." };
  }
  if (isAdminEmail(email)) {
    const supabase = await createSupabaseServer();
    const origin = (await headers()).get("origin") ?? "http://localhost:3000";
    const { error } = await supabase.auth.signInWithOtp({
      email,
      options: {
        shouldCreateUser: false, // 새 가입 금지 (대시보드 설정과 이중 보호)
        emailRedirectTo: `${origin}/admin/auth/callback`, // Supabase 대시보드 Redirect URLs에 등록된 주소만 허용된다
      },
    });
    // 발송 실패(메일 발송 한도 등)는 서버 터미널에만 남긴다 (화면 안내는 같게)
    if (error) console.error("[admin] 로그인 링크 발송 실패:", error.message);
  }
  return { message: SENT_MESSAGE };
}

export async function signOut() {
  if (supabaseEnv()) {
    const supabase = await createSupabaseServer();
    await supabase.auth.signOut();
  }
  redirect("/admin/login");
}
