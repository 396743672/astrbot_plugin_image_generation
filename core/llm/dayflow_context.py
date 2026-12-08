# Maintained changes (2026-12-08): preserve chat scenes in current selfies.
# This modified version continues under AGPLv3; see LICENSE and MAINTENANCE.md.
"""Combine the current chat scene with DayFlow's effective outfit."""

from __future__ import annotations

from typing import Any


def frame_current_selfie_prompt(prompt: str, reference_image_count: int) -> str:
    """Assign reference roles after collection.

    Args:
        prompt: Resolved templates, shooting content, and current outfit.
        reference_image_count: Actual deduplicated reference count.

    Returns:
        A prompt with one consistent scene and reference policy.
    """
    reference_roles = "第1张参考图只用于同一人物的面容、五官比例和眼角极小泪痣。"
    if reference_image_count > 1:
        reference_roles += "其余实际附带的参考图只提供手机摄影质感。"
    return (
        "[当前自拍拍摄规则]\n"
        "为同一位中国女生俞渝拍摄一张新的手机前置自拍。"
        "地点、活动、表情与构图按本轮拍摄内容；衣着及明确给出的发型以当前已生效穿搭为准。"
        + reference_roles
        + "所有参考图的背景、衣着和姿态均不沿用，按本轮场景重新绘制背景。\n\n"
        + prompt
    )


async def resolve_current_selfie_prompt(
    plugin: Any, event: Any, shooting_prompt: str = ""
) -> tuple[str | None, str | None]:
    """Keep this turn's scene and read only the effective DayFlow outfit.

    Args:
        plugin: Active image-generation plugin instance.
        event: Current message event identifying the session.
        shooting_prompt: Scene and camera description submitted by the chat model.

    Returns:
        Resolved shooting prompt and no error, or no prompt and a safe error.
    """
    try:
        stars = plugin.context.get_all_stars()
        matches = [
            star
            for star in stars
            if getattr(star, "root_dir_name", None)
            == "astrbot_plugin_dayflow_life_scheduler"
            and getattr(star, "activated", False)
        ]
        if len(matches) != 1:
            return (
                None,
                "DayFlow 当前状态服务不可用，已取消当前生活自拍，避免沿用旧场景",
            )
        getter = getattr(matches[0].star_cls, "get_current_life_context", None)
        if not callable(getter):
            return None, "DayFlow 当前状态接口未就绪，已取消当前生活自拍"
        state = await getter(session_id=event.unified_msg_origin)
        if not isinstance(state, dict) or not state.get("selfie_context"):
            return None, "DayFlow 没有此刻可核验的活动状态，已取消当前生活自拍"
        scene = str(shooting_prompt or "").strip()
        if not scene:
            activity = state.get("sub_activity") or state.get("activity") or {}
            if isinstance(activity, dict):
                scene = "\n".join(
                    str(activity.get(key) or "").strip()
                    for key in ("title", "detail")
                    if str(activity.get(key) or "").strip()
                )
        if not scene:
            return None, "没有可核验的本轮拍摄场景，已取消当前生活自拍"
        outfit = str(state.get("outfit") or "").strip()
        return (
            "[本轮拍摄内容：地点、活动、表情与构图]\n"
            + scene
            + "\n<DayFlow-Current-Selfie>\n"
            + "实际当前时间："
            + str(state.get("current_time") or "未知")
            + "\n当前已生效穿搭及已知发型："
            + (outfit or "未知，未指定的衣着发型不从参考图照搬")
            + "\n</DayFlow-Current-Selfie>",
            None,
        )
    except Exception:
        # Do not fall back to stale state or disclose session data.
        return None, "读取 DayFlow 当前状态失败，已取消当前生活自拍，请稍后重试"
