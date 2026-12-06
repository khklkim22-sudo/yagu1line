import Link from "next/link";

export default function NotFound() {
  return (
    <div className="empty">
      <p>찾는 페이지가 없습니다.</p>
      <p>
        <Link href="/">홈으로</Link>
      </p>
    </div>
  );
}
