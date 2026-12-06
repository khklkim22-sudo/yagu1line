-- 마이그레이션 yagu 014: 공개 화면(yagu_web)은 게시된 사건만 읽는다 (2026-12-06, 관리자 2회차)
--
-- 설계: docs/yagu/ADMIN_DESIGN.md D3 (처음에는 전건 검수 후 게시, 공개 화면은 published만)
-- 012의 예고("공개 배포 전에 story 정책을 published만으로 바꾼다")를 이행한다.
--
-- 변경 내용
--   yagu_web의 story 읽기 정책 yagu_web_read: using (true) → using (status in ('published', 'merged'))
--   - merged도 허용하는 이유: 합쳐진 사건 주소(/story/509 등)로 들어오면 남은 사건으로 이동시키는 기능이
--     merged 행의 merged_into를 읽어야 한다. merged 행은 기사가 0건이라 목록에는 나오지 않는다.
--     남은 사건이 게시 전이면 이동한 곳에서 '없는 사건'이 된다.
--   - draft·hidden 사건은 yagu_web으로 읽을 수 없게 된다. 웹 코드(lib/stories.ts)도 status = 'published' 조건을 따로 건다 (이중 보호).
--   - article·story_team 정책은 그대로 (사건을 통해서만 화면에 나온다).
--   - 배치(postgres)·yagu_admin에는 영향 없음 (정책은 yagu_web에만 적용).
--
-- 적용 순서 (관리자 화면에서 사건 몇 개를 게시해 본 뒤에 적용한다. 게시된 사건이 없으면 공개 홈이 빈다)
--   1. 이 파일 본문(begin ~ commit)만 선택해 SQL Editor에서 실행 (확인 창이 뜨면 Run this query)
--   2. 아래 '적용 후 확인'
--
-- 적용 후 확인 (조회만)
--   select policyname, qual from pg_policies
--    where schemaname = 'public' and tablename = 'story' and policyname = 'yagu_web_read';
--   -- qual에 published·merged가 보이면 적용된 것
--
-- 되돌리기 (사용자가 직접 판단)
--   alter policy yagu_web_read on story using (true);

begin;

alter policy yagu_web_read on story using (status in ('published', 'merged'));

commit;
