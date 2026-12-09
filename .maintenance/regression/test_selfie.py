"""Run actual tool functions in isolation; never initialize AstrBot or a provider."""
from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import dataclass
import enum
import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace as S
from typing import Any
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Log:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


@dataclass
class ImageData:
    data: bytes
    mime_type: str = "image/png"


class ContextReferenceImageNotFoundError(Exception):
    pass


class GenerationTaskCreationError(Exception):
    pass


class ImageCapability(enum.IntFlag):
    TEXT_TO_IMAGE = 1
    IMAGE_TO_IMAGE = 2


class Event:
    unified_msg_origin = "fixture:FriendMessage:synthetic"

    def __init__(self, text="发一张你的自拍", persona="feibao", components=None):
        self.text, self.persona, self.components = text, persona, components or []

    def get_extra(self, key):
        return self.persona

    def get_message_str(self):
        return self.text

    def get_messages(self):
        return self.components

    def get_sender_id(self):
        return "synthetic"

    def get_message_type(self):
        return "FriendMessage"

    def get_group_id(self):
        return ""


def execute_nodes(namespace, nodes, filename):
    module = ast.Module(body=[ast.ImportFrom(module="__future__",
        names=[ast.alias(name="annotations")], level=0), *nodes], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), filename, "exec"), namespace)


def load_functions(namespace, relative, names=None):
    path = ROOT / relative
    module = ast.parse(path.read_text(encoding="utf-8"))
    execute_nodes(namespace, [node for node in module.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and (names is None or node.name in names)], str(path))


class MaintainedSelfieTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ns = {"Any": Any, "Iterable": Iterable, "ImageData": ImageData,
            "ImageCapability": ImageCapability, "re": re, "json": json,
            "hashlib": hashlib, "logger": Log(), "LOG": "fixture",
            "UNSPECIFIED_OPTION": "不指定", "TEMPLATE_KEY_FIELD": "__template_key",
            "log_prefix": lambda *args: "fixture", "mask_sensitive": lambda value: "masked",
            "safe_log_error_body": lambda exc, *args: type(exc).__name__,
            "ContextReferenceImageNotFoundError": ContextReferenceImageNotFoundError,
            "GenerationTaskCreationError": GenerationTaskCreationError,
            "new_task_id": lambda: "synthetic-task"}
        load_functions(self.ns, "core/generation/reference_collector.py",
                       {"normalize_string_items", "ensure_image_data", "deduplicate_reference_images"})
        load_functions(self.ns, "core/config/templates.py")
        load_functions(self.ns, "core/llm/dayflow_context.py")
        load_functions(self.ns, "core/llm/tools.py",
                       {"extract_event", "_normalize_selfie_args", "_start_generation_task"})
        module = ast.parse((ROOT / "core/llm/tools.py").read_text(encoding="utf-8"))
        cls = next(node for node in module.body if isinstance(node, ast.ClassDef)
                   and node.name == "ImageGenerationTool")
        method = next(node for node in cls.body if isinstance(node, ast.AsyncFunctionDef)
                      and node.name == "call")
        execute_nodes(self.ns, [method], "ImageGenerationTool.call")
        self.cfg = S(personas={"俞渝": S(prompt="同一中国女生；可选美瞳规则", image="identity.fixture")},
            presets={"生活日常": S(prompt="自然手机自拍", image="daily.fixture", aspect_ratio="", resolution="")},
            default_aspect_ratio="不指定", default_resolution="不指定", default_image_count=1,
            match_templates_in_prompt_body=False)
        self.state = {
            "selfie_context": "实际当前时间：2030-01-01T14:40:00+08:00；此刻：休息；已生效：蓝卫衣高马尾",
            "current_time": "2030-01-01T14:40:00+08:00",
            "outfit": "蓝卫衣高马尾",
            "activity": {"title": "午后活动", "detail": "先吃午饭，再到邮局咖啡馆写信"},
            "sub_activity": {"title": "休息", "detail": "坐在公园长椅上"},
        }
        self.read_sessions = []
        async def getter(**kwargs):
            self.read_sessions.append(kwargs)
            return self.state
        self.star = S(root_dir_name="astrbot_plugin_dayflow_life_scheduler", activated=True,
                      star_cls=S(get_current_life_context=getter))
        self.stars = [self.star]
        self.plugin = S(config_manager=self.cfg, context=S(get_all_stars=lambda: self.stars))
        self.captured = []
        self.start_real = self.ns["_start_generation_task"]
        async def capture(plugin, event, **kwargs):
            self.captured.append(kwargs)
            return "captured"
        self.ns["_start_generation_task"] = capture
        self.ns["split_gif_prompt_option"] = lambda prompt: (prompt, False)
        self.ns["is_explicit_size"] = lambda value: False

    def normalize(self, event=None, arguments=None):
        return self.ns["_normalize_selfie_args"](event or Event(), arguments or {}, self.cfg)

    async def call(self, event=None, **kwargs):
        return await self.ns["call"](S(plugin=self.plugin), S(context=S(event=event or Event())), **kwargs)

    def test_current_selfie_defaults_and_legacy_refs_are_scoped(self):
        original = {"prompt": "old lunch", "refs": "/untrusted/local", "aspect_ratio": "3:4"}
        for text in ["自拍", "来个今天的自拍", "发一张你的自拍", "你今天的自拍来一张", "来个今天的自拍！"]:
            with self.subTest(text=text):
                result, required, error = self.normalize(Event(text), original)
                self.assertTrue(required)
                self.assertIsNone(error)
                self.assertEqual((result["persona"], result["preset"]), ("俞渝", "生活日常"))
                self.assertNotIn("refs", result)
                self.assertEqual(result["aspect_ratio"], "3:4")
        self.assertIn("refs", original)
        self.assertNotIn("persona", original)

    def test_explicit_requests_and_other_roles_are_preserved(self):
        cases = [(Event("画一座山"), {"prompt": "mountain"}),
                 (Event(persona="other"), {"prompt": "selfie"}),
                 (Event("发张她的自拍"), {"prompt": "other person"}),
                 (Event("发张昨天的自拍"), {"prompt": "yesterday"}),
                 (Event(), {"persona": "other"}), (Event(), {"preset": "other"}),
                 (Event(), {"reference_images": ["https://example.invalid/ref.png"]}),
                 (Event(), {"avatar_references": ["sender"]}),
                 (Event(), {"use_context_images": True}),
                 (Event(components=[type("Image", (), {})()]), {})]
        for event, arguments in cases:
            with self.subTest(arguments=arguments, text=event.text):
                result, required, error = self.normalize(event, arguments)
                self.assertFalse(required)
                self.assertEqual(result, arguments)
                self.assertIsNone(error)

    def test_untrusted_legacy_refs_are_rejected_outside_scope(self):
        args, required, error = self.normalize(Event("画一座山"), {"refs": "/private/file"})
        self.assertFalse(required)
        self.assertTrue(error)

    def test_missing_identity_binding_cancels(self):
        self.cfg.personas["俞渝"].image = ""
        self.assertTrue(self.normalize()[2])

    async def test_real_tool_keeps_chat_scene_and_effective_outfit(self):
        scene = "学校门口等公交，站在公交站牌下举手机自拍，阴天街道背景"
        result = await self.call(prompt=scene, aspect_ratio="3:4")
        self.assertEqual(result, "captured")
        request = self.captured[-1]
        self.assertIn(scene, request["prompt"])
        self.assertNotIn("邮局咖啡馆", request["prompt"])
        self.assertNotIn("公园长椅", request["prompt"])
        self.assertIn("14:40", request["prompt"])
        self.assertIn("蓝卫衣高马尾", request["prompt"])
        self.assertIn("可选美瞳规则", request["prompt"])
        self.assertEqual(len(request["template_images"]), 2)
        self.assertTrue(request["require_reference_images"])
        self.assertEqual(self.read_sessions, [{"session_id": Event.unified_msg_origin}])

    async def test_empty_scene_uses_the_current_sub_activity(self):
        self.assertEqual(await self.call(), "captured")
        prompt = self.captured[-1]["prompt"]
        self.assertIn("公园长椅", prompt)
        self.assertNotIn("邮局咖啡馆", prompt)
        self.assertIn("蓝卫衣高马尾", prompt)

    async def test_empty_scene_without_current_activity_cancels(self):
        self.state.pop("activity")
        self.state.pop("sub_activity")
        self.assertIn("取消", await self.call())
        self.assertFalse(self.captured)

    async def test_missing_or_ambiguous_dayflow_cancels_before_task_creation(self):
        for stars in [[], [self.star, self.star], [S(root_dir_name=self.star.root_dir_name, activated=False)]]:
            with self.subTest(stars=len(stars)):
                self.stars = stars
                result = await self.call(prompt="old lunch")
                self.assertIn("取消", result)
                self.assertFalse(self.captured)

    async def test_missing_state_or_interface_cancels(self):
        self.state = None
        self.assertIn("取消", await self.call(prompt="old lunch"))
        self.star.star_cls = S()
        self.assertIn("取消", await self.call(prompt="old lunch"))
        self.assertFalse(self.captured)

    async def test_state_read_failure_is_closed(self):
        async def broken(**kwargs):
            raise RuntimeError("synthetic private details")
        self.star.star_cls.get_current_life_context = broken
        result = await self.call(prompt="old lunch")
        self.assertIn("取消", result)
        self.assertNotIn("private details", result)
        self.assertFalse(self.captured)

    async def test_ordinary_generation_does_not_need_dayflow(self):
        self.stars = []
        self.assertEqual(await self.call(Event("画一座山"), prompt="mountain"), "captured")
        self.assertEqual(self.captured[-1]["prompt"], "mountain")
        self.assertFalse(self.captured[-1]["require_reference_images"])
        self.assertFalse(self.read_sessions)

    async def task_fixture(self, *, identity=True, preset=True, duplicate=False, capable=True):
        self.submitted, self.collect_calls = [], []
        async def collect(processor, event, **kwargs):
            self.collect_calls.append(kwargs)
            result = []
            for label, ref in kwargs.get("template_images") or []:
                if "人设" in label and identity:
                    result.append(ImageData(b"identity"))
                elif "预设" in label and preset:
                    result.append(ImageData(b"identity" if duplicate else b"daily"))
            return result
        async def audit(*args, **kwargs):
            return True, ""
        self.ns["collect_tool_reference_images"] = collect
        cap = ImageCapability.TEXT_TO_IMAGE | (ImageCapability.IMAGE_TO_IMAGE if capable else 0)
        plugin = S(get_generator_for_session=lambda origin: (S(adapter=S(get_capabilities=lambda: cap)), "fixture/model"),
            normalize_image_count=lambda number: number, is_usage_limit_admin=lambda event: False,
            has_required_api_key=lambda origin: True,
            usage_manager=S(check_rate_limit=lambda *args, **kwargs: None),
            safety_auditor=S(audit_prompt=audit),
            task_manager=S(get_generation_queue_rejection=lambda: None), image_processor=object(),
            create_generation_task=lambda **kwargs: self.submitted.append(kwargs),
            llm_result_handler=S(format_tool_start_result=lambda **kwargs: "submitted"))
        args = dict(prompt="identity rules\n<DayFlow-Current-Selfie>current desk</DayFlow-Current-Selfie>",
                    aspect_ratio="3:4", resolution="不指定", require_reference_images=True,
                    template_images=[("预设「生活日常」", "daily.fixture"), ("人设「俞渝」", "identity.fixture")])
        return plugin, args

    async def test_task_identity_bytes_are_first_and_roles_follow_actual_references(self):
        plugin, args = await self.task_fixture()
        self.assertEqual(await self.start_real(plugin, Event(), **args), "submitted")
        self.assertEqual([image.data for image in self.submitted[0]["images_data"]], [b"identity", b"daily"])
        self.assertIn("其余实际附带", self.submitted[0]["prompt"])
        self.assertEqual(self.submitted[0]["prompt"].count(args["prompt"]), 1)

    async def test_preset_cannot_substitute_for_unreadable_identity(self):
        plugin, args = await self.task_fixture(identity=False)
        self.assertIn("取消", await self.start_real(plugin, Event(), **args))
        self.assertFalse(self.submitted)

    async def test_missing_optional_preset_uses_only_identity(self):
        plugin, args = await self.task_fixture(preset=False)
        self.assertEqual(await self.start_real(plugin, Event(), **args), "submitted")
        self.assertEqual([image.data for image in self.submitted[0]["images_data"]], [b"identity"])
        self.assertNotIn("其余实际附带", self.submitted[0]["prompt"])

    async def test_optional_preset_error_keeps_verified_identity(self):
        plugin, args = await self.task_fixture()
        collect = self.ns["collect_tool_reference_images"]

        async def optional_failure(processor, event, **kwargs):
            if any("预设" in label for label, _ in kwargs.get("template_images") or []):
                raise RuntimeError("optional fixture failure")
            return await collect(processor, event, **kwargs)

        self.ns["collect_tool_reference_images"] = optional_failure
        self.assertEqual(await self.start_real(plugin, Event(), **args), "submitted")
        self.assertEqual([image.data for image in self.submitted[0]["images_data"]], [b"identity"])
        self.assertNotIn("其余实际附带", self.submitted[0]["prompt"])

    async def test_identity_collection_error_still_cancels(self):
        plugin, args = await self.task_fixture()

        async def identity_failure(*args, **kwargs):
            raise RuntimeError("identity fixture failure")

        self.ns["collect_tool_reference_images"] = identity_failure
        self.assertIn("取消", await self.start_real(plugin, Event(), **args))
        self.assertFalse(self.submitted)

    async def test_duplicate_references_do_not_claim_a_second_image(self):
        plugin, args = await self.task_fixture(duplicate=True)
        self.assertEqual(await self.start_real(plugin, Event(), **args), "submitted")
        self.assertEqual(len(self.submitted[0]["images_data"]), 1)
        self.assertNotIn("其余实际附带", self.submitted[0]["prompt"])

    async def test_text_only_model_cancels_before_read_or_task(self):
        plugin, args = await self.task_fixture(capable=False)
        self.assertIn("不支持图生图", await self.start_real(plugin, Event(), **args))
        self.assertFalse(self.submitted)
        self.assertFalse(self.collect_calls)

    async def test_ordinary_prompt_is_not_wrapped(self):
        plugin, args = await self.task_fixture()
        args.update(prompt="mountain", require_reference_images=False, template_images=[])
        self.assertEqual(await self.start_real(plugin, Event(), **args), "submitted")
        self.assertEqual(self.submitted[0]["prompt"], "mountain")


if __name__ == "__main__":
    unittest.main()
