"""장애 알림 인터페이스.

지금 구현(ConsoleNotifier)은 로그에 경고를 출력하기만 한다. 실제 알림은
배치가 종료 코드 1로 끝나면 GitHub Actions가 실패 메일을 보내는 방식이다.
텔레그램·이메일 알림(TECH_SPEC 3-1 notify.py)은 같은 인터페이스로 나중에 추가한다.
"""

from __future__ import annotations

from typing import Protocol


class Notifier(Protocol):
    def alert(self, title: str, lines: list[str]) -> None:
        """장애 내용을 알린다. title은 한 줄 요약, lines는 상세 항목."""
        ...


class ConsoleNotifier:
    """로그 출력 (기존 동작: '⚠ 연속 실패 피드: a, b')."""

    def alert(self, title: str, lines: list[str]) -> None:
        print(f"⚠ {title}: " + ", ".join(lines))
