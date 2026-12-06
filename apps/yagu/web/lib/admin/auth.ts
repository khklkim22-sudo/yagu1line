// 관리자 확인 (서버 전용). 로그인한 Supabase 사용자의 이메일이 ADMIN_EMAILS에 있어야 관리자다 (설계 D1).
// 대시보드에서 새 가입을 꺼 두고(관리자 계정 1개만), 여기서 허용 목록을 한 번 더 본다 (이중 보호).
import "server-only";
import { redirect } from "next/navigation";
import { connection } from "next/server";
import { createSupabaseServer, supabaseEnv } from "./supabase";

/** ADMIN_EMAILS (쉼표 구분) → 소문자 목록. 비어 있으면 아무도 관리자가 아니다 */
export function adminEmails(): string[] {
  return (process.env.ADMIN_EMAILS ?? "")
    .split(",")
    .map((e) => e.trim().toLowerCase())
    .filter(Boolean);
}

export function isAdminEmail(email: string | null | undefined): boolean {
  return !!email && adminEmails().includes(email.trim().toLowerCase());
}

export type Admin = { email: string };

/** 지금 요청의 관리자. 로그인 안 했거나 허용 목록에 없으면 null */
export async function getAdmin(): Promise<Admin | null> {
  // 항상 요청 시점에 확인한다. 이게 없으면 설정이 없을 때 빌드가 '관리자 아님 → 로그인 화면'을 미리 굳혀 버린다 (12/6 빌드에서 발견)
  await connection();
  if (!supabaseEnv()) return null;
  const supabase = await createSupabaseServer();
  // getUser()는 Supabase 서버에 토큰을 확인한다 (쿠키 값만 믿지 않는다)
  const { data, error } = await supabase.auth.getUser();
  if (error || !data.user?.email) return null;
  return isAdminEmail(data.user.email) ? { email: data.user.email.toLowerCase() } : null;
}

/** 관리자 화면 맨 앞에서 부른다. 관리자가 아니면 로그인 화면으로 */
export async function requireAdmin(): Promise<Admin> {
  const admin = await getAdmin();
  if (!admin) redirect("/admin/login");
  return admin;
}
