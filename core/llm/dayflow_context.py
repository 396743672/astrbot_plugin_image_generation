# Maintained changes (2026-12-07): DayFlow current selfies, identity references and framing.
# This modified version continues under AGPLv3; see LICENSE and MAINTENANCE.md.
"""Consume DayFlow's live current state for an already-scoped own selfie."""
from __future__ import annotations

from typing import Any



def frame_current_selfie_prompt(prompt: str, reference_image_count: int) -> str:
    """State reference roles after successful collection, without dropping templates."""
    reference_roles = (
        "第1张参考图只用于保持俞渝本人的脸型、五官比例、眼角极小泪痣及同一人物身份；"
        "它的房间、背景、站姿、镜头角度、衣服和头发绑法不决定新照片。"
    )
    if reference_image_count > 1:
        reference_roles += (
            "其余实际附带的参考图只提供自然手机自拍的摄影质感；"
            "它们原有的街景、服装、动作和披发不决定新照片。"
        )
    return (
        "[本次拍摄要求，优先于参考图原画面]\n"
        "请为同一位中国女生俞渝重新拍摄一张全新构图的手机前置自拍。"
        "采用伸手持手机、近距离脸部与上半身入镜的自拍视角，让背景清楚表达当前活动场所。"
        "场景、正在进行的活动、服装和明确给出的发型，只按下方 DayFlow-Current-Selfie 中的此刻状态。"
        "模板中的黑色微卷长发只说明发色与长度；当前状态明确束发时，实际按束发造型呈现。\n"
        "[按实际顺序的参考图分工]\n" + reference_roles + "\n\n" + prompt +
        "\n\n[最终拍摄确认]\n"
        "生成当前活动现场的新自拍；保持参考人物面容，重新安排当前场景、自拍机位、姿态与已生效衣着。"
        "参考图仅提供以上分工，已有身份与可选美瞳规则继续适用。"
    )

async def resolve_current_selfie_prompt(plugin: Any, event: Any) -> tuple[str | None, str | None]:
    """Read the active plugin instance; do not initialize or load another store."""
    try:
        stars = plugin.context.get_all_stars()
        matches = [star for star in stars if
                   getattr(star, "root_dir_name", None) == "astrbot_plugin_dayflow_life_scheduler" and
                   getattr(star, "activated", False)]
        if len(matches) != 1:
            return None, "DayFlow 当前状态服务不可用，已取消当前生活自拍，避免沿用旧场景"
        getter = getattr(matches[0].star_cls, "get_current_life_context", None)
        if not callable(getter):
            return None, "DayFlow 当前状态接口未就绪，已取消当前生活自拍"
        state = await getter(session_id=event.unified_msg_origin)
        if not isinstance(state, dict) or not state.get("selfie_context"):
            return None, "DayFlow 没有此刻可核验的活动状态，已取消当前生活自拍"
        body = str(state["selfie_context"])
        return (
            "拍摄俞渝此刻的一张自然生活自拍。\n"
            "<DayFlow-Current-Selfie>\n" + body + "\n</DayFlow-Current-Selfie>\n"
            "保持绑定人物参考图的同一中国女生身份与面部特征；"
            "画面只表达此刻活动，穿搭按当前已生效状态，参考图里的旧服装与场景无需照搬。",
            None,
        )
    except Exception:
        # Do not silently fall back to a stale LLM scene or disclose session data.
        return None, "读取 DayFlow 当前状态失败，已取消当前生活自拍，请稍后重试"
