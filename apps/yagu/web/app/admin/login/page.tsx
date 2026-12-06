// 관리자 로그인 `/admin/login`. 이미 관리자로 로그인돼 있으면 관리자 첫 화면으로
import { Suspense } from "react";
import { redirect } from "next/navigation";
import { getAdmin } from "@/lib/admin/auth";
import { supabaseEnv } from "@/lib/admin/supabase";
import { LoginForm } from "./LoginForm";

export default function AdminLoginPage(props: PageProps<"/admin/login">) {
  return (
    <section className="admin">
      <h1 className="page-title">관리자 로그인</h1>
      <Suspense fallback={<p className="loading">확인 중…</p>}>
        <LoginContent searchParams={props.searchParams} />
      </Suspense>
    </section>
  );
}

async function LoginContent({ searchParams }: { searchParams: PageProps<"/admin/login">["searchParams"] }) {
  if (await getAdmin()) redirect("/admin");
  if (!supabaseEnv()) {
    // .env를 고친 뒤 dev 서버를 다시 켜지 않으면 여기로 온다 (12/6 실제로 겪음)
    return (
      <p className="admin-notice">
        로그인 설정(NEXT_PUBLIC_SUPABASE_URL·ANON_KEY)을 서버가 읽지 못했습니다. 최상위 .env를 확인하고 개발 서버를 다시 켜 주세요.
      </p>
    );
  }
  const { error } = await searchParams;
  return <LoginForm linkError={error === "link"} />;
}
