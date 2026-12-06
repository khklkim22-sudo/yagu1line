"""사건 묶기 판정 (2단계 4회차). DB 없이 동작하는 부분만 둔다 — DB 읽기·쓰기는 processor/store.py.

흐름 (config/cluster_rules.yaml, 12/3 계획):
  기사를 발행 순서로 하나씩 본다. 후보 사건 = 마지막 기사와의 시간 차이가 window_hours 안이고
  첫 기사에서 max_story_hours가 지나지 않은 사건 (6회차: 사건 수명 상한).
  사건 점수 = 그 사건의 처음 anchor_titles개 기사 제목과의 TF-IDF 코사인 중 최고값
  (6회차: 나중에 붙은 기사가 다음 기사를 끌어들이는 사슬을 막는다).
  Claude 판정에는 후보마다 대표 제목·첫 기사 시각·최근 제목을 넘긴다 (6회차: 사건의 원래 주제를 알게).
  묶기가 끝나면 사건끼리 한 번 더 비교해 같은 소식이면 합친다 (7회차, 아래 Merger — 지금은 dry-run에서만).
    점수 >= assign_threshold                → 그 사건에 바로 붙인다 (assign)
    ai_threshold <= 점수 < assign_threshold → 상위 max_candidates개 사건을 판정기(Claude)에 묻는다 (ai_assign / ai_new)
    점수 < ai_threshold                     → 새 사건 (new)
  판정기가 실패하면(LlmError 등) 그 기사는 묶지 않고 남겨 둔다 (pending → 다음 실행에서 다시).
  단, 답 번호가 후보 범위 밖이면(OutOfRangeAnswer) 새 사건으로 둔다 (ai_bad). 다시 물어도 같은 답이 나와
  같은 기사가 15분마다 실패로 반복됐다 (12/6 article 51328, 13:07~ — 사용자 결정 (가)). 잘못 나뉜 것은 관리자 합치기로 고친다.
  판정기가 없으면(dry-run에서 --ai 없음) AI 구간 기사는 임시로 새 사건으로 두고 ai_needed로 표시한다.

한 소식 = 한 카드 (12/3). [포토] 기사도 다른 기사처럼 묶는다 (12/5 사용자 결정).
구단 태그: 기사 제목 태깅(tagging.tag_title)의 구단을 사건에 모은다. 해외야구(scope overseas)는 가짜 구단 행
overseas_team_id(99)로 표시한다 (12/5 사용자 결정, db/yagu/migrations/009).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from processor.similarity import ClusterRules, TfidfModel, Vector, cosine
from processor.tagging import TagRules, tag_title

KST = timezone(timedelta(hours=9))
RECENT_PER_CANDIDATE = 2     # 판정 질문에 대표 제목과 함께 넣는 최근 제목 수 (6회차: 3 → 대표 + 최근 2)


@dataclass(frozen=True)
class JudgeCandidate:
    """판정 질문에 넣는 후보 사건 한 개."""
    headline: str                # 대표 제목 (첫 기사)
    first_at: datetime           # 첫 기사 발행 시각
    recent: tuple[str, ...]      # 대표 제목을 뺀 최근 제목 (최근 것부터)


# 판정기: (새 기사 제목, 새 기사 발행 시각, 후보 사건들) → (고른 후보 번호 0-based 또는 None, tokens_in, tokens_out)
Judge = Callable[[str, datetime, list[JudgeCandidate]], tuple[int | None, int, int]]


@dataclass
class Story:
    key: int                          # DB story_id (기존 사건) 또는 음수 임시 번호 (이번 실행에서 만든 사건)
    headline: str
    rep_article_id: int | None
    first_at: datetime
    last_at: datetime
    titles: list[str] = field(default_factory=list)
    vectors: list[Vector] = field(default_factory=list)
    article_ids: list[int] = field(default_factory=list)   # 이번 실행에서 붙인 기사
    teams: set[str] = field(default_factory=set)            # 구단 코드 (+ OVERSEAS)
    is_new: bool = False
    locked: bool = False   # 관리자가 검수했거나(reviewed_at) draft가 아닌 사건 → 자동 합치기 후보·기준에서 뺀다 (관리자 2회차, 설계 D5)
                           # 새 기사가 붙는 것은 그대로 허용한다

    def add(self, article_id: int, title: str, vector: Vector, published_at: datetime) -> None:
        self.titles.append(title)
        self.vectors.append(vector)
        self.article_ids.append(article_id)
        self.first_at = min(self.first_at, published_at)
        self.last_at = max(self.last_at, published_at)

    def score(self, vector: Vector, anchor: int) -> float:
        """처음 anchor개 기사 제목과의 최고 점수. titles·vectors는 발행 순이다 (store.load_window_stories도 발행 순)."""
        return max((cosine(vector, v) for v in self.vectors[:anchor]), default=0.0)

    def judge_view(self) -> JudgeCandidate:
        recent = tuple(self.titles[1:][-RECENT_PER_CANDIDATE:][::-1])
        return JudgeCandidate(self.headline, self.first_at, recent)


@dataclass(frozen=True)
class Decision:
    article_id: int
    action: str              # assign / ai_assign / ai_new / ai_bad / new / ai_needed / pending
    story_key: int | None    # pending이면 None
    score: float             # 가장 높은 후보 점수 (후보가 없으면 0)
    teams: tuple[str, ...]   # 이 기사의 구단 태그 (OVERSEAS 포함)
    note: str = ""           # 판정 오류 등

    @property
    def clustered(self) -> bool:
        return self.action != "pending"


OVERSEAS = "OVERSEAS"        # 해외야구 태그 코드 (team.code, migrations/009)


class OutOfRangeAnswer(Exception):
    """판정 답 번호가 후보 범위 밖 (예: 후보 1개인데 2). 같은 질문에 같은 답이 반복되므로 보류하지 않고 새 사건으로 둔다.
    토큰은 이미 쓴 것이라 함께 넘긴다."""

    def __init__(self, message: str, tokens_in: int = 0, tokens_out: int = 0):
        super().__init__(message)
        self.tokens_in, self.tokens_out = tokens_in, tokens_out


def article_teams(title: str, tag_rules: TagRules | None = None) -> tuple[str, ...]:
    """기사 제목 → 구단 코드. 구단이 없고 해외야구 용어만 있으면 OVERSEAS."""
    tag = tag_title(title, tag_rules)
    if tag.teams:
        return tag.teams
    if tag.scope == "overseas":
        return (OVERSEAS,)
    return ()


class Clusterer:
    """기사를 하나씩 받아 사건에 붙이거나 새 사건을 만든다 (메모리 안에서만)."""

    def __init__(self, rules: ClusterRules, model: TfidfModel, stories: list[Story] | None = None,
                 judge: Judge | None = None, tag_rules: TagRules | None = None):
        self.rules = rules
        self.model = model
        self.stories: list[Story] = list(stories or [])
        self.judge = judge
        self.tag_rules = tag_rules
        self.tokens_in = 0
        self.tokens_out = 0
        self._next_key = -1

    def candidates(self, vector: Vector, published_at: datetime) -> list[tuple[float, Story]]:
        """시간창·수명 안의 사건을 점수 높은 순으로 (점수 0 제외)."""
        window = timedelta(hours=self.rules.window_hours)
        lifetime = timedelta(hours=self.rules.max_story_hours)
        scored = []
        for s in self.stories:
            if abs(published_at - s.last_at) <= window and published_at - s.first_at <= lifetime:
                sc = s.score(vector, self.rules.anchor_titles)
                if sc > 0:
                    scored.append((sc, s))
        scored.sort(key=lambda x: (-x[0], x[1].key))
        return scored

    def _new_story(self, article_id: int, title: str, vector: Vector, published_at: datetime) -> Story:
        s = Story(key=self._next_key, headline=title, rep_article_id=article_id,
                  first_at=published_at, last_at=published_at, is_new=True)
        self._next_key -= 1
        s.add(article_id, title, vector, published_at)
        self.stories.append(s)
        return s

    def process(self, article_id: int, title: str, published_at: datetime) -> Decision:
        vector = self.model.vector(title)
        teams = article_teams(title, self.tag_rules)
        cands = self.candidates(vector, published_at)
        best = cands[0][0] if cands else 0.0

        def attach(story: Story, action: str, note: str = "") -> Decision:
            if action in ("assign", "ai_assign"):        # 새 사건은 _new_story에서 이미 넣었다
                story.add(article_id, title, vector, published_at)
            story.teams.update(teams)
            return Decision(article_id, action, story.key, best, teams, note)

        if best >= self.rules.assign_threshold:
            return attach(cands[0][1], "assign")

        ai_cands = [s for sc, s in cands if sc >= self.rules.ai_threshold][: self.rules.max_candidates]
        if ai_cands:
            if self.judge is None:
                s = self._new_story(article_id, title, vector, published_at)
                return attach(s, "ai_needed")
            try:
                choice, t_in, t_out = self.judge(title, published_at, [s.judge_view() for s in ai_cands])
            except OutOfRangeAnswer as e:   # 범위 밖 답 → 새 사건 (보류하면 같은 실패가 계속 반복된다)
                self.tokens_in += e.tokens_in
                self.tokens_out += e.tokens_out
                s = self._new_story(article_id, title, vector, published_at)
                return attach(s, "ai_bad", str(e))
            except Exception as e:   # 판정 실패 → 묶지 않고 다음 실행에서 다시
                return Decision(article_id, "pending", None, best, teams, f"{type(e).__name__}: {e}")
            self.tokens_in += t_in
            self.tokens_out += t_out
            if choice is not None:
                return attach(ai_cands[choice], "ai_assign")
            s = self._new_story(article_id, title, vector, published_at)
            return attach(s, "ai_new")

        s = self._new_story(article_id, title, vector, published_at)
        return attach(s, "new")


# --- Claude 판정기 ----------------------------------------------------------------

JUDGE_SYSTEM = (
    "너는 KBO 야구 뉴스 편집자다. 새 기사 제목이 후보 사건 중 어느 것과 같은 소식"
    "(같은 사건·계약·발표·경기·행사)을 다루는지 고른다. 사건의 주제는 대표 제목으로 판단하고, "
    "최근 제목은 참고만 한다. 제목에 있는 사실만 보고 판단한다.\n"
    "다른 소식으로 보는 경우:\n"
    "- 같은 선수나 구단이 나와도 다른 일 (예: 같은 선수의 다른 계약·다른 경기)\n"
    "- 전망·루머·관심 기사와 공식 발표·확정 기사 (예: 'FA 200억설'과 '8년 308억 계약 확정')\n"
    "- 같은 선수라도 다른 날, 다른 행사 (예: 서로 다른 시상식)\n"
    "- 같은 행사라도 다른 선수의 수상·사진·인터뷰\n"
    "같은 소식으로 보는 경우: 그 소식의 반응·뒷이야기·해설·여파 기사 "
    "(예: '노시환 잔류 확정'에 '노시환 잔류로 FA 시장 변화').\n"
    "맞는 사건이 없으면 match를 0으로 한다. 이유는 한국어 한 문장."
)
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "match": {"type": "integer"},     # 0 = 없음, 1~N = 후보 번호
        "reason": {"type": "string"},
    },
    "required": ["match", "reason"],
    "additionalProperties": False,
}


def _kst(at: datetime) -> str:
    return f"{at.astimezone(KST):%m-%d %H:%M}"


def judge_prompt(title: str, published_at: datetime, candidates: list[JudgeCandidate]) -> str:
    lines = [f"새 기사 ({_kst(published_at)} KST): {title}", "", "후보 사건:"]
    for n, c in enumerate(candidates, 1):
        lines.append(f"{n}. 대표 제목 ({_kst(c.first_at)} KST): {c.headline}")
        if c.recent:
            lines.append("   최근 제목: " + " / ".join(c.recent))
    lines += ["", "새 기사와 같은 소식인 후보 번호를 고르고, 없으면 0."]
    return "\n".join(lines)


def make_llm_judge(client, rules: ClusterRules) -> Judge:
    """newscore.llm으로 Claude에 묻는 판정기."""
    from newscore.llm import LlmError, ask_json

    def judge(title: str, published_at: datetime, candidates: list[JudgeCandidate]) -> tuple[int | None, int, int]:
        r = ask_json(client, model=rules.llm_model, system=JUDGE_SYSTEM,
                     user=judge_prompt(title, published_at, candidates),
                     schema=JUDGE_SCHEMA, max_tokens=rules.llm_max_tokens, effort=rules.llm_effort)
        match = r.data.get("match")
        if not isinstance(match, int) or isinstance(match, bool):
            raise LlmError(f"match 값이 정수가 아님: {match!r}")
        if not 0 <= match <= len(candidates):
            raise OutOfRangeAnswer(f"match 값이 범위 밖: {match!r} (후보 {len(candidates)}개)", r.tokens_in, r.tokens_out)
        return (match - 1 if match else None), r.tokens_in, r.tokens_out

    return judge


# --- 사건 합치기 (7회차) -----------------------------------------------------------
# 묶기가 끝난 뒤 같은 소식이 여러 사건으로 쪼개진 것을 합친다 (6회차 replay: 구자욱 SSG 이적 4개, 노시환 잔류 3개).
# 이 파일은 메모리 안에서 "무엇을 합칠지"만 정한다. DB 반영은 8회차 (흡수된 사건은 status 'merged' + merged_into, 010 예정).

# 합치기 판정기: (기준 사건, 후보 사건들) → (같은 소식인 후보 번호 0-based 목록, 이유, tokens_in, tokens_out)
MergeJudge = Callable[[JudgeCandidate, list[JudgeCandidate]], tuple[list[int], str, int, int]]


@dataclass(frozen=True)
class MergeGroup:
    target_key: int                   # 남는 사건 (기사 많은 쪽, 같으면 먼저 생긴 쪽)
    absorbed_keys: tuple[int, ...]    # 합쳐져 비는 사건들


@dataclass(frozen=True)
class MergeJudgment:
    """합치기 판정 한 번의 기록 (검수용 출력)."""
    base_key: int
    candidate_keys: tuple[int, ...]
    picked_keys: tuple[int, ...]
    reason: str


def full_score(a: Story, b: Story) -> float:
    """두 사건의 전체 제목 간 최고 점수 (합치기 후보용 — 묶기의 처음 N개 기준과 달리 표현이 다른 제목도 잡으려고)."""
    return max((cosine(x, y) for x in a.vectors for y in b.vectors), default=0.0)


def merge_target(stories: list[Story]) -> Story:
    return min(stories, key=lambda s: (-len(s.titles), s.first_at, s.key))


class Merger:
    """사건끼리 비교해 합칠 묶음을 정한다 (메모리 안에서만).

    묶음 = 기준 사건 + 그 사건이 직접 고른 후보 (별 모양). 한 사건은 묶음 하나에만 들어간다:
    이미 묶음에 들어간 사건은 다시 기준이 되지 않고 다른 사건의 후보도 되지 않는다.
    12/5 첫 시험에서 A=B·B=C를 한 묶음으로 모았더니(전이) 잘못된 판정 하나가 큰 묶음끼리 이어 146건 사건이 생겨서 바꿨다.
    """

    def __init__(self, rules: ClusterRules, judge: MergeJudge | None = None):
        self.rules = rules
        self.judge = judge
        self.tokens_in = 0
        self.tokens_out = 0
        self.asked = 0             # 후보가 있어 판정한(또는 판정기가 없어 판정이 필요했던) 사건 수
        self.failed: list[str] = []
        self.judgments: list[MergeJudgment] = []

    def candidates(self, story: Story, others: list[Story]) -> list[tuple[float, Story]]:
        """합칠 후보: 첫 기사 시각 차이가 수명 안 + 전체 제목 점수 >= merge_threshold
        (merge_by_team이면 구단 공유도 후보). 점수 높은 순."""
        lifetime = timedelta(hours=self.rules.max_story_hours)
        out = []
        for o in others:
            if o.key == story.key or o.locked or abs(o.first_at - story.first_at) > lifetime:
                continue
            sc = full_score(story, o)
            if sc >= self.rules.merge_threshold or (self.rules.merge_by_team and story.teams & o.teams):
                out.append((sc, o))
        out.sort(key=lambda x: (-x[0], x[1].first_at, x[1].key))
        return out[: self.rules.merge_max_candidates]

    def plan(self, stories: list[Story], touched: set[int], progress: Callable[[int, int], None] | None = None,
             ) -> list[MergeGroup]:
        """touched(이번 실행에서 만들어지거나 기사가 붙은 사건)마다 후보를 판정해 합칠 묶음을 돌려준다."""
        grouped: set[int] = set()          # 이미 묶음에 들어간 사건 (기준·후보 모두 제외)
        groups = []
        todo = sorted((s for s in stories if s.key in touched and not s.locked), key=lambda s: (s.first_at, s.key))
        for n, s in enumerate(todo, 1):
            if s.key not in grouped:
                cands = [o for _, o in self.candidates(s, stories) if o.key not in grouped]
                if cands:
                    self.asked += 1
                    if self.judge is not None:
                        try:
                            picks, reason, t_in, t_out = self.judge(s.judge_view(), [o.judge_view() for o in cands])
                        except Exception as e:   # 판정 실패 → 이 사건은 합치지 않는다 (다음 실행에서 다시)
                            self.failed.append(f"story {s.key}: {type(e).__name__}: {e}")
                            picks, reason, t_in, t_out = [], "", 0, 0
                        self.tokens_in += t_in
                        self.tokens_out += t_out
                        picked = [cands[i] for i in picks]
                        self.judgments.append(MergeJudgment(s.key, tuple(o.key for o in cands),
                                                            tuple(o.key for o in picked), reason))
                        if picked:
                            members = [s, *picked]
                            t = merge_target(members)
                            absorbed = tuple(sorted((m.key for m in members if m.key != t.key),
                                                    key=lambda k: (k < 0, abs(k))))
                            groups.append(MergeGroup(t.key, absorbed))
                            grouped.update(m.key for m in members)
            if progress:
                progress(n, len(todo))
        groups.sort(key=lambda g: g.target_key)
        return groups


def apply_merges(stories: list[Story], groups: list[MergeGroup]) -> list[Story]:
    """메모리 안에서 합친 결과 (dry-run 출력용). 남는 사건의 처음 기사(점수 기준)는 그대로이고 흡수된 제목은 뒤에 붙는다."""
    by_key = {s.key: s for s in stories}
    gone = set()
    for g in groups:
        t = by_key[g.target_key]
        for k in g.absorbed_keys:
            a = by_key[k]
            t.titles += a.titles
            t.vectors += a.vectors
            t.article_ids += a.article_ids
            t.teams |= a.teams
            t.first_at, t.last_at = min(t.first_at, a.first_at), max(t.last_at, a.last_at)
            gone.add(k)
    return [s for s in stories if s.key not in gone]


MERGE_SYSTEM = (
    "너는 KBO 야구 뉴스 편집자다. 기준 사건과 같은 소식(같은 사건·계약·발표·경기·행사)을 다루는 후보 사건을 모두 고른다. "
    "사건의 주제는 대표 제목으로 판단하고, 최근 제목은 참고만 한다. 제목에 있는 사실만 보고 판단한다.\n"
    "다른 소식으로 보는 경우:\n"
    "- 같은 선수나 구단이 나와도 다른 일 (예: 같은 선수의 다른 계약·다른 경기)\n"
    "- 전망·루머·관심 기사와 공식 발표·확정 기사 (예: 'FA 200억설'과 '8년 308억 계약 확정')\n"
    "- 같은 선수라도 다른 날, 다른 행사 (예: 서로 다른 시상식)\n"
    "- 같은 행사라도 다른 선수의 수상·사진·인터뷰\n"
    "- 같은 흐름·맥락·주제(예: FA 시장, 포스팅 도전, 결혼 소식)이거나 같은 선수·구단이라는 것만으로는 같은 소식이 아니다\n"
    "같은 소식으로 보는 경우: 같은 발표·계약·경기·행사 장면을 다른 매체가 다른 표현으로 쓴 기사뿐이다.\n"
    "먼저 reason에 후보마다 같은지 다른지를 짧게 따지고, 그 결론과 똑같이 matches를 채운다. "
    "같은 소식인 후보가 없으면 matches를 빈 배열로 한다. reason은 한국어."
)
# 12/5 7회차: 사건 합치기에서는 '반응·해설·여파' 조항을 뺐다 (사용자 결정 — 기사를 사건에 붙이는 JUDGE_SYSTEM의 결정 ④와 별개).
# 첫 두 시험에서 Claude가 "같은 흐름·맥락"이라며 다른 소식을 합쳤다.
# reason을 matches보다 앞에 둔다: 구조화 출력은 속성 순서대로 쓰므로, 번호를 먼저 정하고 이유가 모순되던 문제(12/5)를 막는다.
MERGE_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "matches": {"type": "array", "items": {"type": "integer"}},   # 1~N = 후보 번호
    },
    "required": ["reason", "matches"],
    "additionalProperties": False,
}


def _candidate_lines(n: int | None, c: JudgeCandidate) -> list[str]:
    head = f"{n}. " if n is not None else ""
    lines = [f"{head}대표 제목 ({_kst(c.first_at)} KST): {c.headline}"]
    if c.recent:
        lines.append("   최근 제목: " + " / ".join(c.recent))
    return lines


def merge_prompt(base: JudgeCandidate, candidates: list[JudgeCandidate]) -> str:
    lines = ["기준 사건:", *_candidate_lines(None, base), "", "후보 사건:"]
    for n, c in enumerate(candidates, 1):
        lines += _candidate_lines(n, c)
    lines += ["", "기준 사건과 같은 소식인 후보 번호를 모두 고르고, 없으면 빈 배열."]
    return "\n".join(lines)


def make_llm_merge_judge(client, rules: ClusterRules) -> MergeJudge:
    """newscore.llm으로 Claude에 묻는 합치기 판정기."""
    from newscore.llm import LlmError, ask_json

    def judge(base: JudgeCandidate, candidates: list[JudgeCandidate]) -> tuple[list[int], str, int, int]:
        r = ask_json(client, model=rules.llm_model, system=MERGE_SYSTEM, user=merge_prompt(base, candidates),
                     schema=MERGE_SCHEMA, max_tokens=rules.llm_max_tokens, effort=rules.llm_effort)
        matches = r.data.get("matches")
        if not isinstance(matches, list) or not all(
                isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= len(candidates) for m in matches):
            raise LlmError(f"matches 값이 범위 밖: {matches!r} (후보 {len(candidates)}개)")
        return sorted({m - 1 for m in matches}), str(r.data.get("reason", "")), r.tokens_in, r.tokens_out

    return judge
