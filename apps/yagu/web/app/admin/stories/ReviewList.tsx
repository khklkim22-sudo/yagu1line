"use client";
// 검수 목록 본문: 체크박스로 고르고 [게시] [숨김] (관리자 2회차)
import { useActionState, useState } from "react";
import { bulkStatusAction, type BulkState } from "./actions";

export type ReviewItem = {
  storyId: number;
  headline: string;
  summary: string | null;
  summaryBy: string;
  articleCount: number;
  lastAt: string; // KST 문자열 (서버에서 만든다)
  publishedAt: string | null;
  teams: string[];
  photoOnly: boolean;
  articles: { title: string; source: string; publishedAt: string; url: string | null }[];
};

export function ReviewList({ items, status }: { items: ReviewItem[]; status: string }) {
  const [state, action, pending] = useActionState<BulkState, FormData>(bulkStatusAction, null);
  const [checked, setChecked] = useState<Set<number>>(new Set());
  // 조작 뒤 목록이 바뀌면 화면에 없는 번호는 선택에서 뺀다
  const visible = new Set(items.map((i) => i.storyId));
  const selected = [...checked].filter((id) => visible.has(id));
  const allOn = items.length > 0 && selected.length === items.length;

  const toggle = (id: number) =>
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <form action={action}>
      <div className="review-bar">
        <label className="review-all">
          <input
            type="checkbox"
            checked={allOn}
            onChange={() => setChecked(allOn ? new Set() : new Set(items.map((i) => i.storyId)))}
          />
          전체 선택 ({selected.length}/{items.length})
        </label>
        {status !== "published" && (
          <button type="submit" name="action" value="publish" className="admin-btn" disabled={pending || !selected.length}>
            게시
          </button>
        )}
        {status !== "hidden" && (
          <button type="submit" name="action" value="hide" className="admin-btn admin-btn-sub" disabled={pending || !selected.length}>
            숨김
          </button>
        )}
        {pending && <span className="review-msg">저장 중…</span>}
        {!pending && state && <span className={state.ok ? "review-msg" : "review-msg review-err"}>{state.message}</span>}
      </div>

      {items.length === 0 ? (
        <p className="empty">조건에 맞는 사건이 없습니다.</p>
      ) : (
        <div className="card-list">
          {items.map((s) => (
            <article key={s.storyId} className={checked.has(s.storyId) ? "card review-card review-on" : "card review-card"}>
              <label className="review-check">
                <input
                  type="checkbox"
                  name="id"
                  value={s.storyId}
                  checked={checked.has(s.storyId)}
                  onChange={() => toggle(s.storyId)}
                />
                <span className="card-title">{s.summary ?? s.headline}</span>
              </label>
              {s.summary && <p className="card-headline">{s.headline}</p>}
              <div className="card-meta">
                <span>#{s.storyId}</span>
                <span>기사 {s.articleCount}건</span>
                <span>{s.lastAt}</span>
                {s.publishedAt && <span>게시 {s.publishedAt}</span>}
                {s.teams.map((t) => (
                  <span key={t} className="chip">
                    {t}
                  </span>
                ))}
                {s.photoOnly && <span className="badge">사진</span>}
                {!s.summary && <span className="badge badge-warn">요약 없음</span>}
                {s.summaryBy === "admin" && <span className="badge">관리자 요약</span>}
              </div>
              <details className="review-articles">
                <summary>기사 제목 {s.articles.length}개</summary>
                <ul className="article-list">
                  {s.articles.map((a, i) => (
                    <li key={i}>
                      {a.url ? (
                        <a href={a.url} target="_blank" rel="noopener noreferrer">
                          {a.title}
                        </a>
                      ) : (
                        <span>{a.title}</span>
                      )}
                      <span className="article-meta">
                        {a.source} · {a.publishedAt}
                      </span>
                    </li>
                  ))}
                </ul>
              </details>
            </article>
          ))}
        </div>
      )}
    </form>
  );
}
