-- =====================================================================
-- 코리안리거 브리핑 초기 데이터 (docs/schema.sql 적용 후 실행)
-- 작성: 2026-12-04 / tools/gen_seed.py 로 생성
--
-- 주의
--  - 소속팀은 2026-12-04 기준으로 확인된 것만 넣었다. note에 '확인 필요'가
--    있는 행은 운영 전에 관리자 화면이나 SQL로 바로잡는다.
--  - 피드는 모두 is_active = false, verify_status = 'unverified'로 넣는다.
--    브라우저로 확인한 뒤 맨 아래 UPDATE 예시로 활성화한다.
--  - 운영 DB 적용은 db/klb/migrations/002_seed.sql (이 파일 본문의 복사본).
-- =====================================================================

SET search_path = klb, public;
BEGIN;

-- 1. 종목
INSERT INTO sport (sport_code, name_ko, menu_order) VALUES
  ('SOCCER',   '축구', 1),
  ('BASEBALL', '야구', 2),
  ('GOLF',     '골프', 3),
  ('ETC',      '기타 종목', NULL);

-- 2. 리그·투어
INSERT INTO league (code, sport_code, name_ko, country, tz) VALUES
  ('LALIGA', 'SOCCER', '라리가', 'ES', 'Europe/Madrid'),
  ('BUNDESLIGA', 'SOCCER', '분데스리가', 'DE', 'Europe/Berlin'),
  ('BUNDESLIGA2', 'SOCCER', '분데스리가2', 'DE', 'Europe/Berlin'),
  ('JUPILER', 'SOCCER', '벨기에 주필러리그', 'BE', 'Europe/Brussels'),
  ('SCOT_PREM', 'SOCCER', '스코틀랜드 프리미어십', 'GB', 'Europe/London'),
  ('EFL_CHAMP', 'SOCCER', '잉글랜드 챔피언십', 'GB', 'Europe/London'),
  ('EPL', 'SOCCER', '프리미어리그', 'GB', 'Europe/London'),
  ('LIGUE1', 'SOCCER', '리그1', 'FR', 'Europe/Paris'),
  ('EREDIVISIE', 'SOCCER', '에레디비시', 'NL', 'Europe/Amsterdam'),
  ('MLS', 'SOCCER', 'MLS', 'US', 'America/New_York'),
  ('J1', 'SOCCER', 'J1리그', 'JP', 'Asia/Tokyo'),
  ('UCL', 'SOCCER', 'UEFA 챔피언스리그', 'XX', 'Europe/Paris'),
  ('MLB', 'BASEBALL', 'MLB', 'US', 'America/New_York'),
  ('MILB', 'BASEBALL', '마이너리그', 'US', 'America/New_York'),
  ('NPB', 'BASEBALL', '일본프로야구', 'JP', 'Asia/Tokyo'),
  ('PGA', 'GOLF', 'PGA 투어', 'US', 'America/New_York'),
  ('LPGA', 'GOLF', 'LPGA 투어', 'US', 'America/New_York');

-- 3. 클럽 (해외파 소속팀만. 새 선수 승인 시 함께 추가)
INSERT INTO club (league_id, name_en, name_ko, aliases)
SELECT l.league_id, v.name_en, v.name_ko, v.aliases
  FROM (VALUES
    ('LALIGA', 'Atletico Madrid', '아틀레티코 마드리드', ARRAY['Atlético de Madrid', 'Atlético Madrid', 'Atleti']::text[]),
    ('BUNDESLIGA', 'Bayern Munich', '바이에른 뮌헨', ARRAY['FC Bayern', 'Bayern München', 'Bayern']::text[]),
    ('BUNDESLIGA', 'Mainz 05', '마인츠', ARRAY['1. FSV Mainz 05', 'Mainz']::text[]),
    ('BUNDESLIGA', 'Augsburg', '아우크스부르크', ARRAY['FC Augsburg', 'FCA']::text[]),
    ('BUNDESLIGA', 'Schalke 04', '샬케', ARRAY['FC Schalke 04', 'Schalke', 'S04']::text[]),
    ('BUNDESLIGA2', 'Darmstadt 98', '다름슈타트', ARRAY['SV Darmstadt 98', 'Darmstadt', 'Lilien']::text[]),
    ('JUPILER', 'Club Brugge', '클럽 브뤼헤', ARRAY['Club Brugge KV', 'Club Bruges', 'Brugge']::text[]),
    ('SCOT_PREM', 'Rangers', '레인저스', ARRAY['Rangers FC', 'Glasgow Rangers']::text[]),
    ('EFL_CHAMP', 'Stoke City', '스토크 시티', ARRAY['Stoke', 'The Potters']::text[]),
    ('MLS', 'Los Angeles FC', 'LAFC', ARRAY['LAFC', 'Los Angeles Football Club']::text[]),
    ('MLB', 'San Francisco Giants', '샌프란시스코 자이언츠', ARRAY['Giants', 'SF Giants']::text[]),
    ('MLB', 'Atlanta Braves', '애틀랜타 브레이브스', ARRAY['Braves']::text[]),
    ('MLB', 'Los Angeles Dodgers', 'LA 다저스', ARRAY['Dodgers', 'LA Dodgers']::text[]),
    ('MLB', 'San Diego Padres', '샌디에이고 파드리스', ARRAY['Padres']::text[]),
    ('MLB', 'New York Mets', '뉴욕 메츠', ARRAY['Mets']::text[]),
    ('MLB', 'Detroit Tigers', '디트로이트 타이거스', ARRAY['Tigers']::text[]),
    ('MLB', 'St. Louis Cardinals', '세인트루이스 카디널스', ARRAY['Cardinals']::text[]),
    ('MLB', 'Houston Astros', '휴스턴 애스트로스', ARRAY['Astros']::text[]),
    ('PGA', 'PGA Tour', 'PGA 투어', ARRAY['PGA TOUR']::text[]),
    ('LPGA', 'LPGA Tour', 'LPGA 투어', ARRAY['LPGA']::text[])
  ) AS v(league_code, name_en, name_ko, aliases)
  JOIN league l ON l.code = v.league_code;

-- 4. 선수 (시드 명단)
INSERT INTO player (sport_code, slug, name_ko, name_en, position, origin_tag, source_kind) VALUES
  ('BASEBALL', 'lee-jung-hoo', '이정후', 'Jung Hoo Lee', 'OF', 'korean', 'seed'),
  ('BASEBALL', 'kim-ha-seong', '김하성', 'Ha-Seong Kim', 'IF', 'korean', 'seed'),
  ('BASEBALL', 'kim-hye-seong', '김혜성', 'Hyeseong Kim', 'IF', 'korean', 'seed'),
  ('BASEBALL', 'song-sung-mun', '송성문', 'Sung-Mun Song', 'IF', 'korean', 'seed'),
  ('BASEBALL', 'bae-ji-hwan', '배지환', 'Ji Hwan Bae', 'OF', 'korean', 'seed'),
  ('BASEBALL', 'ko-woo-suk', '고우석', 'Woo-Suk Go', 'P', 'korean', 'seed'),
  ('BASEBALL', 'jahmai-jones', '저마이 존스', 'Jahmai Jones', 'OF', 'heritage', 'seed'),
  ('BASEBALL', 'riley-obrien', '라일리 오브라이언', 'Riley O''Brien', 'P', 'heritage', 'seed'),
  ('BASEBALL', 'shay-whitcomb', '셰이 위트컴', 'Shay Whitcomb', 'IF', 'heritage', 'seed'),
  ('BASEBALL', 'dane-dunning', '데인 더닝', 'Dane Dunning', 'P', 'heritage', 'seed'),
  ('SOCCER', 'son-heung-min', '손흥민', 'Son Heung-min', 'FW', 'korean', 'seed'),
  ('SOCCER', 'lee-kang-in', '이강인', 'Lee Kang-in', 'MF', 'korean', 'seed'),
  ('SOCCER', 'kim-min-jae', '김민재', 'Kim Min-jae', 'DF', 'korean', 'seed'),
  ('SOCCER', 'lee-jae-sung', '이재성', 'Lee Jae-sung', 'MF', 'korean', 'seed'),
  ('SOCCER', 'hwang-hee-chan', '황희찬', 'Hwang Hee-chan', 'FW', 'korean', 'seed'),
  ('SOCCER', 'seol-young-woo', '설영우', 'Seol Young-woo', 'DF', 'korean', 'seed'),
  ('SOCCER', 'lee-han-beom', '이한범', 'Lee Han-beom', 'DF', 'korean', 'seed'),
  ('SOCCER', 'bae-jun-ho', '배준호', 'Bae Jun-ho', 'MF', 'korean', 'seed'),
  ('SOCCER', 'kim-min-su', '김민수', 'Kim Min-su', 'FW', 'korean', 'seed'),
  ('SOCCER', 'lee-ho-jae', '이호재', 'Lee Ho-jae', 'FW', 'korean', 'seed'),
  ('SOCCER', 'hwang-in-beom', '황인범', 'Hwang In-beom', 'MF', 'korean', 'seed'),
  ('SOCCER', 'oh-hyeon-gyu', '오현규', 'Oh Hyeon-gyu', 'FW', 'korean', 'seed'),
  ('SOCCER', 'yang-hyun-jun', '양현준', 'Yang Hyun-jun', 'FW', 'korean', 'seed'),
  ('SOCCER', 'jeon-jin-woo', '전진우', 'Jeon Jin-woo', 'FW', 'korean', 'seed'),
  ('GOLF', 'im-sung-jae', '임성재', 'Sungjae Im', NULL, 'korean', 'seed'),
  ('GOLF', 'kim-si-woo', '김시우', 'Si Woo Kim', NULL, 'korean', 'seed'),
  ('GOLF', 'kim-joo-hyung', '김주형', 'Tom Kim', NULL, 'korean', 'seed'),
  ('GOLF', 'an-byeong-hun', '안병훈', 'Byeong Hun An', NULL, 'korean', 'seed'),
  ('GOLF', 'ko-jin-young', '고진영', 'Jin Young Ko', NULL, 'korean', 'seed'),
  ('GOLF', 'kim-hyo-joo', '김효주', 'Hyo Joo Kim', NULL, 'korean', 'seed'),
  ('GOLF', 'ryu-hae-ran', '유해란', 'Haeran Ryu', NULL, 'korean', 'seed'),
  ('GOLF', 'yang-hee-young', '양희영', 'Amy Yang', NULL, 'korean', 'seed'),
  ('GOLF', 'kim-sei-young', '김세영', 'Sei Young Kim', NULL, 'korean', 'seed'),
  ('GOLF', 'lim-jin-hee', '임진희', 'Jin Hee Im', NULL, 'korean', 'seed'),
  ('GOLF', 'yoon-ina', '윤이나', 'Ina Yoon', NULL, 'korean', 'seed');

-- 5. 별칭 사전 (대표 표기 + 한글 + 표기 변형)
INSERT INTO player_alias (player_id, alias, lang, is_ambiguous)
SELECT p.player_id, v.alias, v.lang, v.is_ambiguous
  FROM (VALUES
    ('lee-jung-hoo', 'Jung Hoo Lee', NULL, false),
    ('lee-jung-hoo', '이정후', 'ko', false),
    ('lee-jung-hoo', 'Jung-hoo Lee', NULL, false),
    ('lee-jung-hoo', 'Lee Jung-hoo', NULL, false),
    ('lee-jung-hoo', 'Lee Jung Hoo', NULL, false),
    ('lee-jung-hoo', 'イ・ジョンフ', 'ja', false),
    ('kim-ha-seong', 'Ha-Seong Kim', NULL, false),
    ('kim-ha-seong', '김하성', 'ko', false),
    ('kim-ha-seong', 'Kim Ha-seong', NULL, false),
    ('kim-ha-seong', 'Hasung Kim', NULL, false),
    ('kim-ha-seong', 'キム・ハソン', 'ja', false),
    ('kim-hye-seong', 'Hyeseong Kim', NULL, false),
    ('kim-hye-seong', '김혜성', 'ko', false),
    ('kim-hye-seong', 'Hye-seong Kim', NULL, false),
    ('kim-hye-seong', 'Kim Hye-seong', NULL, false),
    ('song-sung-mun', 'Sung-Mun Song', NULL, false),
    ('song-sung-mun', '송성문', 'ko', false),
    ('song-sung-mun', 'Song Sung-mun', NULL, false),
    ('song-sung-mun', 'Seong-mun Song', NULL, false),
    ('song-sung-mun', 'Song Seong-mun', NULL, false),
    ('bae-ji-hwan', 'Ji Hwan Bae', NULL, false),
    ('bae-ji-hwan', '배지환', 'ko', false),
    ('bae-ji-hwan', 'Ji-hwan Bae', NULL, false),
    ('bae-ji-hwan', 'Bae Ji-hwan', NULL, false),
    ('ko-woo-suk', 'Woo-Suk Go', NULL, false),
    ('ko-woo-suk', '고우석', 'ko', false),
    ('ko-woo-suk', 'Go Woo-suk', NULL, false),
    ('ko-woo-suk', 'Woosuk Go', NULL, false),
    ('ko-woo-suk', 'Ko Woo-suk', NULL, false),
    ('jahmai-jones', 'Jahmai Jones', NULL, false),
    ('jahmai-jones', '저마이 존스', 'ko', false),
    ('riley-obrien', 'Riley O''Brien', NULL, false),
    ('riley-obrien', '라일리 오브라이언', 'ko', false),
    ('shay-whitcomb', 'Shay Whitcomb', NULL, false),
    ('shay-whitcomb', '셰이 위트컴', 'ko', false),
    ('dane-dunning', 'Dane Dunning', NULL, false),
    ('dane-dunning', '데인 더닝', 'ko', false),
    ('son-heung-min', 'Son Heung-min', NULL, false),
    ('son-heung-min', '손흥민', 'ko', false),
    ('son-heung-min', 'Heung-min Son', NULL, false),
    ('son-heung-min', 'Son Heungmin', NULL, false),
    ('son-heung-min', 'Sonny', NULL, true),     -- 2026-12-05: Sonny Gray 등과 구분 (007)
    ('son-heung-min', 'ソン・フンミン', 'ja', false),
    ('son-heung-min', 'Heungmin Son', NULL, false),
    ('lee-kang-in', 'Lee Kang-in', NULL, false),
    ('lee-kang-in', '이강인', 'ko', false),
    ('lee-kang-in', 'Kang-in Lee', NULL, false),
    ('lee-kang-in', 'Kangin Lee', NULL, false),
    ('lee-kang-in', 'Lee Kangin', NULL, false),
    ('lee-kang-in', 'Kang-in', NULL, false),     -- 2026-12-05: 스페인 매체는 이름만 씀 ("Kang in"), 008
    ('lee-kang-in', 'Kangin', NULL, false),      -- 2026-12-05: 008
    ('lee-kang-in', 'イ・ガンイン', 'ja', false),
    ('kim-min-jae', 'Kim Min-jae', NULL, false),
    ('kim-min-jae', '김민재', 'ko', false),
    ('kim-min-jae', 'Min-jae Kim', NULL, false),
    ('kim-min-jae', 'Minjae Kim', NULL, false),
    ('kim-min-jae', 'Kim Minjae', NULL, false),
    ('kim-min-jae', 'キム・ミンジェ', 'ja', false),
    ('lee-jae-sung', 'Lee Jae-sung', NULL, false),
    ('lee-jae-sung', '이재성', 'ko', false),
    ('lee-jae-sung', 'Jae-sung Lee', NULL, false),
    ('lee-jae-sung', 'Jaesung Lee', NULL, false),
    ('lee-jae-sung', 'Lee Jaesung', NULL, false),
    ('hwang-hee-chan', 'Hwang Hee-chan', NULL, false),
    ('hwang-hee-chan', '황희찬', 'ko', false),
    ('hwang-hee-chan', 'Hee-chan Hwang', NULL, false),
    ('hwang-hee-chan', 'Heechan Hwang', NULL, false),
    ('hwang-hee-chan', 'Hwang Heechan', NULL, false),
    ('seol-young-woo', 'Seol Young-woo', NULL, false),
    ('seol-young-woo', '설영우', 'ko', false),
    ('seol-young-woo', 'Young-woo Seol', NULL, false),
    ('seol-young-woo', 'Youngwoo Seol', NULL, false),
    ('seol-young-woo', 'Seol Youngwoo', NULL, false),
    ('lee-han-beom', 'Lee Han-beom', NULL, false),
    ('lee-han-beom', '이한범', 'ko', false),
    ('lee-han-beom', 'Han-beom Lee', NULL, false),
    ('lee-han-beom', 'Hanbeom Lee', NULL, false),
    ('lee-han-beom', 'Lee Hanbeom', NULL, false),
    ('bae-jun-ho', 'Bae Jun-ho', NULL, false),
    ('bae-jun-ho', '배준호', 'ko', false),
    ('bae-jun-ho', 'Jun-ho Bae', NULL, false),
    ('bae-jun-ho', 'Junho Bae', NULL, false),
    ('bae-jun-ho', 'Bae Junho', NULL, false),
    ('kim-min-su', 'Kim Min-su', NULL, true),
    ('kim-min-su', '김민수', 'ko', false),
    ('kim-min-su', 'Min-su Kim', NULL, true),
    ('kim-min-su', 'Minsu Kim', NULL, true),
    ('kim-min-su', 'Kim Minsu', NULL, true),
    ('lee-ho-jae', 'Lee Ho-jae', NULL, false),
    ('lee-ho-jae', '이호재', 'ko', false),
    ('lee-ho-jae', 'Ho-jae Lee', NULL, false),
    ('lee-ho-jae', 'Hojae Lee', NULL, false),
    ('lee-ho-jae', 'Lee Hojae', NULL, false),
    ('hwang-in-beom', 'Hwang In-beom', NULL, false),
    ('hwang-in-beom', '황인범', 'ko', false),
    ('hwang-in-beom', 'In-beom Hwang', NULL, false),
    ('hwang-in-beom', 'Inbeom Hwang', NULL, false),
    ('hwang-in-beom', 'Hwang Inbeom', NULL, false),
    ('oh-hyeon-gyu', 'Oh Hyeon-gyu', NULL, false),
    ('oh-hyeon-gyu', '오현규', 'ko', false),
    ('oh-hyeon-gyu', 'Hyeon-gyu Oh', NULL, false),
    ('oh-hyeon-gyu', 'Hyeongyu Oh', NULL, false),
    ('oh-hyeon-gyu', 'Oh Hyun-gyu', NULL, false),
    ('oh-hyeon-gyu', 'Oh Hyeongyu', NULL, false),
    ('yang-hyun-jun', 'Yang Hyun-jun', NULL, false),
    ('yang-hyun-jun', '양현준', 'ko', false),
    ('yang-hyun-jun', 'Hyun-jun Yang', NULL, false),
    ('yang-hyun-jun', 'Hyunjun Yang', NULL, false),
    ('yang-hyun-jun', 'Yang Hyunjun', NULL, false),
    ('jeon-jin-woo', 'Jeon Jin-woo', NULL, false),
    ('jeon-jin-woo', '전진우', 'ko', false),
    ('jeon-jin-woo', 'Jin-woo Jeon', NULL, false),
    ('jeon-jin-woo', 'Jinwoo Jeon', NULL, false),
    ('jeon-jin-woo', 'Jeon Jinwoo', NULL, false),
    ('im-sung-jae', 'Sungjae Im', NULL, false),
    ('im-sung-jae', '임성재', 'ko', false),
    ('im-sung-jae', 'Im Sung-jae', NULL, false),
    ('im-sung-jae', 'Sung-jae Im', NULL, false),
    ('kim-si-woo', 'Si Woo Kim', NULL, false),
    ('kim-si-woo', '김시우', 'ko', false),
    ('kim-si-woo', 'Kim Si-woo', NULL, false),
    ('kim-si-woo', 'Si-woo Kim', NULL, false),
    ('kim-joo-hyung', 'Tom Kim', NULL, false),
    ('kim-joo-hyung', '김주형', 'ko', false),
    ('kim-joo-hyung', 'Joohyung Kim', NULL, false),
    ('kim-joo-hyung', 'Kim Joo-hyung', NULL, false),
    ('kim-joo-hyung', 'Joo-hyung Kim', NULL, false),
    ('an-byeong-hun', 'Byeong Hun An', NULL, false),
    ('an-byeong-hun', '안병훈', 'ko', false),
    ('an-byeong-hun', 'Ben An', NULL, false),
    ('an-byeong-hun', 'An Byeong-hun', NULL, false),
    ('an-byeong-hun', 'Byeong-hun An', NULL, false),
    ('ko-jin-young', 'Jin Young Ko', NULL, false),
    ('ko-jin-young', '고진영', 'ko', false),
    ('ko-jin-young', 'Ko Jin-young', NULL, false),
    ('ko-jin-young', 'Jin-young Ko', NULL, false),
    ('kim-hyo-joo', 'Hyo Joo Kim', NULL, false),
    ('kim-hyo-joo', '김효주', 'ko', false),
    ('kim-hyo-joo', 'Kim Hyo-joo', NULL, false),
    ('kim-hyo-joo', 'Hyo-joo Kim', NULL, false),
    ('ryu-hae-ran', 'Haeran Ryu', NULL, false),
    ('ryu-hae-ran', '유해란', 'ko', false),
    ('ryu-hae-ran', 'Ryu Hae-ran', NULL, false),
    ('ryu-hae-ran', 'Hae-ran Ryu', NULL, false),
    ('ryu-hae-ran', 'Yu Hae-ran', NULL, false),
    ('yang-hee-young', 'Amy Yang', NULL, false),
    ('yang-hee-young', '양희영', 'ko', false),
    ('yang-hee-young', 'Yang Hee-young', NULL, false),
    ('yang-hee-young', 'Hee-young Yang', NULL, false),
    ('kim-sei-young', 'Sei Young Kim', NULL, false),
    ('kim-sei-young', '김세영', 'ko', false),
    ('kim-sei-young', 'Kim Sei-young', NULL, false),
    ('kim-sei-young', 'Sei-young Kim', NULL, false),
    ('lim-jin-hee', 'Jin Hee Im', NULL, false),
    ('lim-jin-hee', '임진희', 'ko', false),
    ('lim-jin-hee', 'Im Jin-hee', NULL, false),
    ('lim-jin-hee', 'Jin-hee Im', NULL, false),
    ('lim-jin-hee', 'Lim Jin-hee', NULL, false),
    ('yoon-ina', 'Ina Yoon', NULL, false),
    ('yoon-ina', '윤이나', 'ko', false),
    ('yoon-ina', 'Yoon I-na', NULL, false),
    ('yoon-ina', 'Yoon Ina', NULL, false),
    ('yoon-ina', 'I-na Yoon', NULL, false)
  ) AS v(slug, alias, lang, is_ambiguous)
  JOIN player p ON p.slug = v.slug;

-- 6. 현재 소속 (소속이 불확실한 선수는 넣지 않음)
INSERT INTO player_club (player_id, club_id, kind, valid_from, note)
SELECT p.player_id, c.club_id, v.kind, v.valid_from, v.note
  FROM (VALUES
    ('lee-jung-hoo', 'San Francisco Giants', 'permanent', DATE '2023-12-15', NULL),
    ('kim-ha-seong', 'Atlanta Braves', 'permanent', DATE '2025-09-01', '2026 시즌 소속. 오프시즌 FA·계약 여부 확인 필요'),
    ('kim-hye-seong', 'Los Angeles Dodgers', 'permanent', DATE '2025-01-04', '빅리그·트리플A 오르내림은 kind=minor 이력으로 관리'),
    ('song-sung-mun', 'San Diego Padres', 'permanent', DATE '2025-12-20', NULL),
    ('bae-ji-hwan', 'New York Mets', 'minor', DATE '2026-03-01', '2026 시즌 트리플A 시러큐스에서 시작. 현재 소속 확인 필요'),
    ('jahmai-jones', 'Detroit Tigers', 'permanent', DATE '2026-02-01', '2026 WBC 한국 대표. 소속 확인 필요'),
    ('riley-obrien', 'St. Louis Cardinals', 'permanent', DATE '2026-02-01', '2026 WBC 한국 대표. 소속 확인 필요'),
    ('shay-whitcomb', 'Houston Astros', 'permanent', DATE '2026-02-01', '2026 WBC 한국 대표. 소속 확인 필요'),
    ('son-heung-min', 'Los Angeles FC', 'permanent', DATE '2025-08-06', NULL),
    ('lee-kang-in', 'Atletico Madrid', 'permanent', DATE '2026-07-01', NULL),
    ('kim-min-jae', 'Bayern Munich', 'permanent', DATE '2023-07-01', NULL),
    ('lee-jae-sung', 'Mainz 05', 'permanent', DATE '2021-07-01', '2026-27 소속·리그 확인 필요'),
    ('hwang-hee-chan', 'Schalke 04', 'permanent', DATE '2026-09-01', NULL),
    ('seol-young-woo', 'Augsburg', 'permanent', DATE '2026-08-27', NULL),
    ('lee-han-beom', 'Club Brugge', 'permanent', DATE '2026-07-01', NULL),
    ('bae-jun-ho', 'Stoke City', 'permanent', DATE '2023-08-01', '2026-27 소속·리그 확인 필요'),
    ('kim-min-su', 'Rangers', 'permanent', DATE '2026-08-27', '흔한 이름: 소속팀 별칭이 함께 나올 때만 매칭(is_ambiguous)'),
    ('lee-ho-jae', 'Darmstadt 98', 'permanent', DATE '2026-07-01', NULL),
    ('im-sung-jae', 'PGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('kim-si-woo', 'PGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('kim-joo-hyung', 'PGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('an-byeong-hun', 'PGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('ko-jin-young', 'LPGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('kim-hyo-joo', 'LPGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('ryu-hae-ran', 'LPGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('yang-hee-young', 'LPGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('kim-sei-young', 'LPGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('lim-jin-hee', 'LPGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요'),
    ('yoon-ina', 'LPGA Tour', 'tour', DATE '2026-01-01', '2026 시즌 투어 멤버십 확인 필요')
  ) AS v(slug, club_name, kind, valid_from, note)
  JOIN player p ON p.slug = v.slug
  JOIN club c   ON c.name_en = v.club_name;

-- 소속 확인이 필요한 선수 (player_club 미입력)
--   ko-woo-suk: 2026 시즌 빅리그 데뷔. 소속 확인 후 player_club 입력
--   dane-dunning: 2026 WBC 한국 대표. 소속 확인 후 player_club 입력
--   hwang-in-beom: 2026-27 소속 확인 후 입력
--   oh-hyeon-gyu: 2026-27 소속 확인 후 입력
--   yang-hyun-jun: 2026-27 소속 확인 후 입력
--   jeon-jin-woo: 2026-27 소속 확인 후 입력

-- 7. 매체 (tier: 1 공식 2 유력지 3 일반 4 루머성)
INSERT INTO source (name, domain, country, lang, origin, kind, tier, homepage) VALUES
  ('MLB.com', 'mlb.com', 'US', 'en', 'foreign', 'league', 1, 'https://www.mlb.com'),
  ('MLSsoccer.com', 'mlssoccer.com', 'US', 'en', 'foreign', 'league', 1, 'https://www.mlssoccer.com'),
  ('LPGA', 'lpga.com', 'US', 'en', 'foreign', 'league', 1, 'https://www.lpga.com'),
  ('PGA TOUR', 'pgatour.com', 'US', 'en', 'foreign', 'league', 1, 'https://www.pgatour.com'),
  ('Bundesliga.com', 'bundesliga.com', 'DE', 'en', 'foreign', 'league', 1, 'https://www.bundesliga.com'),
  ('ESPN', 'espn.com', 'US', 'en', 'foreign', 'press', 2, 'https://www.espn.com'),
  ('Sport Bild', 'sportbild.bild.de', 'DE', 'de', 'foreign', 'press', 3, 'https://sportbild.bild.de'),
  ('Los Angeles Times', 'latimes.com', 'US', 'en', 'foreign', 'press', 2, 'https://www.latimes.com'),
  ('MLB Trade Rumors', 'mlbtraderumors.com', 'US', 'en', 'foreign', 'press', 3, 'https://www.mlbtraderumors.com'),
  ('Marca', 'marca.com', 'ES', 'es', 'foreign', 'press', 2, 'https://www.marca.com'),
  ('AS', 'as.com', 'ES', 'es', 'foreign', 'press', 2, 'https://as.com'),
  ('Mundo Deportivo', 'mundodeportivo.com', 'ES', 'es', 'foreign', 'press', 2, 'https://www.mundodeportivo.com'),
  ('kicker', 'kicker.de', 'DE', 'de', 'foreign', 'press', 2, 'https://www.kicker.de'),
  ('Bild', 'bild.de', 'DE', 'de', 'foreign', 'press', 3, 'https://www.bild.de'),
  ('Het Nieuwsblad', 'nieuwsblad.be', 'BE', 'nl', 'foreign', 'press', 2, 'https://www.nieuwsblad.be'),
  ('HLN', 'hln.be', 'BE', 'nl', 'foreign', 'press', 2, 'https://www.hln.be'),
  ('Daily Record', 'dailyrecord.co.uk', 'GB', 'en', 'foreign', 'press', 3, 'https://www.dailyrecord.co.uk'),
  ('Stoke Sentinel', 'stokesentinel.co.uk', 'GB', 'en', 'foreign', 'press', 3, 'https://www.stokesentinel.co.uk'),
  ('Yonhap (English)', 'en.yna.co.kr', 'KR', 'en', 'kr', 'press', 2, 'https://en.yna.co.kr'),
  ('The Korea Herald', 'koreaherald.com', 'KR', 'en', 'kr', 'press', 2, 'https://www.koreaherald.com'),
  ('Korea JoongAng Daily', 'koreajoongangdaily.joins.com', 'KR', 'en', 'kr', 'press', 2, 'https://koreajoongangdaily.joins.com'),
  ('The Korea Times', 'koreatimes.co.kr', 'KR', 'en', 'kr', 'press', 2, 'https://www.koreatimes.co.kr'),
  ('수동 등록', NULL, 'KR', 'ko', 'kr', 'manual', 1, NULL);

-- 8. 피드
-- 8-1. 언어별 '한국 선수' 키워드 피드 (주력)
INSERT INTO feed (feed_url, feed_type, lang, memo) VALUES
  ('https://news.google.com/rss/search?q=%22South+Korean%22+%28soccer+OR+football+OR+baseball+OR+golf%29+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'keyword', 'en', '미국 영어권 전 종목'),
  ('https://news.google.com/rss/search?q=%22South+Korean%22+footballer+when%3A1d&hl=en-GB&gl=GB&ceid=GB:en', 'keyword', 'en', '영국 영어권 축구'),
  ('https://news.google.com/rss/search?q=surcoreano+when%3A1d&hl=es&gl=ES&ceid=ES:es', 'keyword', 'es', '스페인어권'),
  ('https://news.google.com/rss/search?q=S%C3%BCdkoreaner+when%3A1d&hl=de&gl=DE&ceid=DE:de', 'keyword', 'de', '독일어권'),
  ('https://news.google.com/rss/search?q=Zuid-Koreaan+when%3A1d&hl=nl&gl=BE&ceid=BE:nl', 'keyword', 'nl', '벨기에·네덜란드'),
  ('https://news.google.com/rss/search?q=sud-cor%C3%A9en+when%3A1d&hl=fr&gl=FR&ceid=FR:fr', 'keyword', 'fr', '프랑스어권'),
  ('https://news.google.com/rss/search?q=%E9%9F%93%E5%9B%BD%E4%BA%BA+%E9%81%B8%E6%89%8B+when%3A1d&hl=ja&gl=JP&ceid=JP:ja', 'keyword', 'ja', '일본어권');

-- 8-2. 시드 선수별 검색 피드 (키워드 피드가 놓치는 '이름만 쓴 기사' 보완)
INSERT INTO feed (player_id, feed_url, feed_type, lang, memo)
SELECT p.player_id, v.feed_url, 'google_news', v.lang, p.name_ko || ' 선수별 피드'
  FROM (VALUES
    ('lee-jung-hoo', 'https://news.google.com/rss/search?q=%22Jung+Hoo+Lee%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('kim-ha-seong', 'https://news.google.com/rss/search?q=%22Ha-Seong+Kim%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('kim-hye-seong', 'https://news.google.com/rss/search?q=%22Hyeseong+Kim%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('song-sung-mun', 'https://news.google.com/rss/search?q=%22Sung-Mun+Song%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('son-heung-min', 'https://news.google.com/rss/search?q=%22Son+Heung-min%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('lee-kang-in', 'https://news.google.com/rss/search?q=%22Lee+Kang-in%22+when%3A1d&hl=es&gl=ES&ceid=ES:es', 'es'),
    ('kim-min-jae', 'https://news.google.com/rss/search?q=%22Kim+Min-jae%22+when%3A1d&hl=de&gl=DE&ceid=DE:de', 'de'),
    ('lee-jae-sung', 'https://news.google.com/rss/search?q=%22Lee+Jae-sung%22+when%3A1d&hl=de&gl=DE&ceid=DE:de', 'de'),
    ('hwang-hee-chan', 'https://news.google.com/rss/search?q=%22Hwang+Hee-chan%22+when%3A1d&hl=de&gl=DE&ceid=DE:de', 'de'),
    ('im-sung-jae', 'https://news.google.com/rss/search?q=%22Sungjae+Im%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('kim-joo-hyung', 'https://news.google.com/rss/search?q=%22Tom+Kim%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('ko-jin-young', 'https://news.google.com/rss/search?q=%22Jin+Young+Ko%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en'),
    ('kim-hyo-joo', 'https://news.google.com/rss/search?q=%22Hyo+Joo+Kim%22+when%3A1d&hl=en-US&gl=US&ceid=US:en', 'en')
  ) AS v(slug, feed_url, lang)
  JOIN player p ON p.slug = v.slug;

-- 8-3. 리그·매체 RSS
--  verified  = 2026-12-04 피드를 직접 열어 확인 (활성화해서 넣음)
--  indirect  = 피드 목록 사이트(Feeder·FeedSpot)에서 작동 중으로 표시. 브라우저 확인 후 활성화
--  unverified = 주소 형식만 추정. 브라우저 확인 후 활성화
--  ※ 운영 중 바뀐 주소·활성 여부는 db/klb/migrations/004(활성화·Bundesliga 주소)·006(ESPN·Marca 비활성)·008(Marca 새 주소·구단별 피드)에 있다.
--    아래 목록은 008까지 반영 (Marca 주소, 구단별 4개). 004·006의 주소·활성 변경은 아직 이 목록에 반영하지 않았다.
INSERT INTO feed (source_id, league_id, feed_url, feed_type, lang, verify_status, verified_at, is_active, memo)
SELECT s.source_id, l.league_id, v.feed_url, 'rss', v.lang,
       CASE WHEN v.status = 'verified' THEN 'verified' ELSE 'unverified' END,
       CASE WHEN v.status = 'verified' THEN timestamptz '2026-12-04 16:40+09' END,
       v.status = 'verified',
       CASE WHEN v.status = 'indirect' THEN '[간접 확인] ' ELSE '' END || v.memo
  FROM (VALUES
    ('ESPN', 'MLB', 'https://www.espn.com/espn/rss/mlb/news', 'en', 'verified', 'ESPN MLB 전체 (선수 매칭 필터). 18건 유지, pubDate가 ''EST'' 약어 형식'),
    ('Bundesliga.com', 'BUNDESLIGA', 'https://www.bundesliga.com/en/news/rss', 'en', 'verified', '분데스리가 공식 영문 뉴스. 18건 유지, 설명 1~2문장'),
    ('MLB.com', 'MLB', 'https://www.mlb.com/feeds/news/rss.xml', 'en', 'indirect', 'MLB.com 전체 뉴스 (하루 약 24건)'),
    ('MLB.com', 'MLB', 'https://www.mlb.com/giants/feeds/news/rss.xml', 'en', 'unverified', '자이언츠 구단 뉴스'),
    ('MLB.com', 'MLB', 'https://www.mlb.com/braves/feeds/news/rss.xml', 'en', 'unverified', '브레이브스 구단 뉴스'),
    ('MLB.com', 'MLB', 'https://www.mlb.com/dodgers/feeds/news/rss.xml', 'en', 'unverified', '다저스 구단 뉴스'),
    ('MLB.com', 'MLB', 'https://www.mlb.com/padres/feeds/news/rss.xml', 'en', 'unverified', '파드리스 구단 뉴스'),
    ('kicker', 'BUNDESLIGA', 'https://newsfeed.kicker.de/news/bundesliga', 'de', 'indirect', 'kicker 분데스리가. 옛 주소 rss.kicker.de는 갱신 중단'),
    ('kicker', 'BUNDESLIGA', 'https://newsfeed.kicker.de/team/fc-bayern-muenchen', 'de', 'indirect', 'kicker 바이에른 뮌헨 구단별. 마인츠·아우크스부르크·샬케 구단별 주소는 kicker 사이트에서 확인 후 추가'),
    ('Sport Bild', 'BUNDESLIGA', 'https://sportbild.bild.de/feed/bundesliga.xml', 'de', 'indirect', 'Sport Bild 분데스리가 (하루 약 8건)'),
    ('Marca', 'LALIGA', 'https://www.marca.com/rss/futbol/primera-division.xml', 'es', 'verified', 'Marca 라리가 (2026-12-05 새 주소, 008)'),
    ('Marca', 'LALIGA', 'https://www.marca.com/rss/futbol/atletico.xml', 'es', 'verified', 'Marca 아틀레티코 구단별 (2026-12-05 추가, 008)'),
    ('kicker', 'BUNDESLIGA', 'https://newsfeed.kicker.de/team/1-fsv-mainz-05', 'de', 'verified', 'kicker 마인츠 구단별 (2026-12-05 추가, 008)'),
    ('kicker', 'BUNDESLIGA', 'https://newsfeed.kicker.de/team/fc-augsburg', 'de', 'verified', 'kicker 아우크스부르크 구단별 (2026-12-05 추가, 008)'),
    ('kicker', 'BUNDESLIGA', 'https://newsfeed.kicker.de/team/fc-schalke-04', 'de', 'verified', 'kicker 샬케 구단별 (2026-12-05 추가, 008)')
  ) AS v(source_name, league_code, feed_url, lang, status, memo)
  JOIN source s ON s.name = v.source_name
  JOIN league l ON l.code = v.league_code;

-- 9. 리그 시간대별 수집 주기 (KST, 초기값. 시즌·서머타임에 맞춰 조정)
INSERT INTO league_window (league_id, dow, start_kst, end_kst, fetch_interval, note)
SELECT l.league_id, v.dow::smallint[], v.start_kst::time, v.end_kst::time, interval '10 minutes', v.note
  FROM (VALUES
    ('LALIGA', '{0,1,2,3,4,5,6}', '22:00', '07:30', '유럽 축구 경기 종료 시간대'),
    ('BUNDESLIGA', '{0,1,2,3,4,5,6}', '22:00', '07:30', '유럽 축구 경기 종료 시간대'),
    ('BUNDESLIGA2', '{0,1,2,3,4,5,6}', '22:00', '07:30', '유럽 축구 경기 종료 시간대'),
    ('JUPILER', '{0,1,2,3,4,5,6}', '22:00', '07:30', '유럽 축구 경기 종료 시간대'),
    ('SCOT_PREM', '{0,1,2,3,4,5,6}', '22:00', '07:30', '유럽 축구 경기 종료 시간대'),
    ('EFL_CHAMP', '{0,1,2,3,4,5,6}', '22:00', '07:30', '유럽 축구 경기 종료 시간대'),
    ('UCL', '{3,4,5}', '03:00', '07:30', 'UCL 화·수·목 경기 (KST 수~금 새벽)'),
    ('MLS', '{0,1,2,3,4,5,6}', '08:00', '14:00', 'MLS 경기 종료 시간대'),
    ('MLB', '{0,1,2,3,4,5,6}', '05:00', '15:00', 'MLB 경기 종료 시간대'),
    ('MILB', '{0,1,2,3,4,5,6}', '08:00', '15:00', '마이너리그 경기 종료 시간대'),
    ('PGA', '{5,6,0,1}', '05:00', '10:00', '대회 라운드 종료 (KST 금~월 아침)'),
    ('LPGA', '{5,6,0,1}', '05:00', '10:00', '대회 라운드 종료 (KST 금~월 아침)')
  ) AS v(league_code, dow, start_kst, end_kst, note)
  JOIN league l ON l.code = v.league_code;

COMMIT;

-- ---------------------------------------------------------------------
-- 피드 확인 후 활성화 예시
-- UPDATE klb.feed
--    SET verify_status = 'verified', verified_at = now(), is_active = true
--  WHERE feed_url = '<확인한 주소>';
--
-- 키워드 피드 일괄 활성화 (1단계 첫날 시험 수집용)
-- UPDATE klb.feed SET is_active = true WHERE feed_type = 'keyword';
-- ---------------------------------------------------------------------
