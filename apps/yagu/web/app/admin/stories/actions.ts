"use server";
// 검수 목록 일괄 게시·숨김 (서버 액션, 관리자 2회차)
import { revalidatePath } from "next/cache";
import { requireAdmin } from "@/lib/admin/auth";
import { BULK_ACTIONS, BULK_MAX, bulkSetStatus, type BulkAction } from "@/lib/admin/stories";

export type BulkState = { ok: boolean; message: string } | null;

const ACTION_KO: Record<BulkAction, string> = { publish: "게시", hide: "숨김" };

export async function bulkStatusAction(_prev: BulkState, formData: FormData): Promise<BulkState> {
  const admin = await requireAdmin(); // 서버 액션도 따로 확인한다 (화면을 거치지 않고 호출될 수 있다)
  const action = String(formData.get("action") ?? "");
  if (!(action in BULK_ACTIONS)) return { ok: false, message: "알 수 없는 조작입니다." };
  const ids = [
    ...new Set(
      formData
        .getAll("id")
        .map((v) => String(v))
        .filter((v) => /^\d{1,12}$/.test(v))
        .map(Number),
    ),
  ];
  if (ids.length === 0) return { ok: false, message: "사건을 하나 이상 골라 주세요." };
  if (ids.length > BULK_MAX) return { ok: false, message: `한 번에 ${BULK_MAX}개까지만 바꿀 수 있습니다.` };

  try {
    const r = await bulkSetStatus(ids, action as BulkAction, admin.email);
    revalidatePath("/", "layout"); // 공개 화면·관리자 목록 모두 새로 그린다
    const skip = r.skipped ? `, 건너뜀 ${r.skipped}개 (그 사이 상태가 바뀐 사건)` : "";
    return { ok: true, message: `${ACTION_KO[action as BulkAction]} ${r.changed}개${skip}` };
  } catch (e) {
    console.error("[admin] 일괄 조작 실패:", e instanceof Error ? e.message : e);
    return { ok: false, message: "저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요 (아무것도 바뀌지 않았습니다)." };
  }
}
