# 야구한줄 웹 (apps/yagu/web)

KBO 사건 카드를 보여 주는 Next.js 16 앱. **지금은 로컬 전용**이다 (배포·공개는 저작권 정리 뒤, 5단계).
규칙은 `apps/yagu/CLAUDE.md`의 '3단계 웹' 항목을 따른다.

## 처음 한 번
1. `db/yagu/migrations/012_yagu_web_role.sql` 적용 + `yagu_web` 비밀번호 설정 (파일 주석 순서대로)
2. 저장소 최상위 `.env`에 `YAGU_WEB_DATABASE_URL` 추가 (`.env.example` 참고)
3. `npm install`

## 명령 (이 폴더에서)
```powershell
npm run dev     # http://localhost:3000 (모바일 확인: 브라우저 개발자 도구 F12 → 기기 툴바)
npm run build   # 타입 검사 + 빌드
npm run lint
```

## 구조
- `lib/db.ts` DB 연결 (읽기 전용, 최상위 .env를 읽음), `lib/stories.ts` 조회 SQL (화면 규칙), `lib/format.ts` KST 시각·링크 검사
- `app/page.tsx` 홈, `app/team/[code]/page.tsx` 팀 피드, `app/story/[id]/page.tsx` 사건 상세
- `app/error.tsx` 오류 화면, `components/MoreLink.tsx` 더 보기(`?page=N`)
- `lib/myTeam.ts` 응원팀(브라우저 localStorage `yagu.myTeam`)
- `components/` 카드·구단 바로가기·응원팀 버튼·링크, `app/globals.css` 스타일 (모바일 우선, 폭 640px)
