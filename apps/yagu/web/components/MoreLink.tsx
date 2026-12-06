// 목록 아래 "더 보기" 링크 (웹 3회차 결정 A: 주소에 ?page=N). 다음 쪽이 없으면 그리지 않는다
import Link from "next/link";

export function MoreLink({ basePath, nextPage, show }: { basePath: string; nextPage: number; show: boolean }) {
  if (!show) return null;
  return (
    <Link href={`${basePath}?page=${nextPage}`} className="more-link">
      더 보기 →
    </Link>
  );
}
