// DB 연결 (서버 전용). 야구한줄 웹은 읽기만 한다.
//
// - 접속 계정: yagu_web (db/yagu/migrations/012) — SELECT만, article.rss_desc는 컬럼 권한이 없어 읽을 수 없다.
// - 접속 문자열: 환경 변수 YAGU_WEB_DATABASE_URL. 로컬은 저장소 최상위 .env에서 읽는다 (비밀값은 코드·Git에 넣지 않는다).
// - 연결마다 default_transaction_read_only = on 으로 한 번 더 읽기 전용을 건다 (계정 권한 + 세션 설정 이중 보호).
import "server-only";
import path from "node:path";
import postgres from "postgres";

/** 최상위 .env를 읽는다 (next.config.ts에서도 읽지만, 혹시 빠졌을 때를 위한 대비). 이미 있는 값은 덮어쓰지 않는다 */
export function loadRootEnv(requiredKey = "YAGU_WEB_DATABASE_URL") {
  if (process.env[requiredKey]) return;
  // npm run dev/build는 apps/yagu/web에서 실행된다 → 최상위 .env는 세 단계 위
  const envPath = path.resolve(process.cwd(), "../../../.env");
  try {
    process.loadEnvFile(envPath); // Node 내장 기능 (추가 라이브러리 없음). 이미 있는 값은 덮어쓰지 않는다
  } catch {
    // .env가 없으면 아래에서 안내 메시지와 함께 멈춘다
  }
}

function createSql() {
  loadRootEnv();
  const url = process.env.YAGU_WEB_DATABASE_URL;
  if (!url) {
    throw new Error(
      "YAGU_WEB_DATABASE_URL이 없습니다. 저장소 최상위 .env에 추가하세요 (db/yagu/migrations/012 주석 참고).",
    );
  }
  return postgres(url, {
    prepare: false, // Supabase 풀러는 서버 측 prepared statement를 지원하지 않을 수 있다 (배치와 같은 이유)
    max: 3, // 로컬 개발용 작은 연결 수
    idle_timeout: 20,
    connect_timeout: 15,
    connection: {
      application_name: "yagu-web",
      default_transaction_read_only: true,
    },
  });
}

// 개발 서버는 파일을 고칠 때마다 모듈을 다시 읽는다 → 연결 풀을 전역에 하나만 둔다
const globalForSql = globalThis as unknown as { yaguSql?: ReturnType<typeof postgres> };

export function getSql() {
  globalForSql.yaguSql ??= createSql();
  return globalForSql.yaguSql;
}
