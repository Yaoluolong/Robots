"""Robots-only roles using a shared Paseo provider, without a Codex launcher."""
import os
import re

from policy import load_json, require
from guardrail import validate_guardrail

ENGINES = {"claude", "copilot", "opencode", "pi", "antigravity"}


def fields_for(fields, previous=None):
    engine = fields.get("engine", (previous or {}).get("engine"))
    require(engine in ENGINES, "不支持此提供方")
    require(not previous or engine == previous["engine"], "更换提供方请新建角色")
    name, category, model = (fields[k].strip() for k in ("name", "category", "model"))
    require(0 < len(name) <= 120 and 0 < len(category) <= 80 and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+@\[\]-]{0,255}", model) and
            isinstance(fields["systemPrompt"], str) and len(fields["systemPrompt"]) <= 65536,
            "名称、分类、模型或提示词无效")
    result = dict(engine=engine, name=name, category=category, model=model, systemPrompt=fields["systemPrompt"])
    previous_fields = previous or {}
    notes = fields.get("notes", previous_fields.get("notes", ""))
    require(isinstance(notes, str) and len(notes) <= 400, "职责摘要最多 400 字")
    if notes or "notes" in fields or "notes" in previous_fields:
        result["notes"] = notes
    if "guardrail" in fields or "guardrail" in previous_fields:
        result["guardrail"] = validate_guardrail(fields.get("guardrail", previous_fields.get("guardrail")))
    thinking = fields.get("thinkingOptionId", previous.get("thinkingOptionId")
                          if previous and previous["model"] == model else None)
    if thinking is not None:
        require(isinstance(thinking, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", thinking),
                "思考强度 ID 无效")
        result["thinkingOptionId"] = thinking
    return result


def read_native(path, config):
    if not path.exists() and not path.is_symlink():
        return None, {}
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o022, "原生角色文件必须由当前用户控制")
    raw = path.read_bytes()
    saved = load_json(raw)
    require(isinstance(saved, dict), "原生角色配置格式无效")
    ids = {p["id"] for p in config.get("daemon", {}).get("agentProfiles", [])}
    for ident, role in saved.items():
        require(re.fullmatch(r"robot-native-[a-f0-9]{32}", ident) and ident not in ids, "原生角色 ID 无效或冲突")
        require(fields_for(role) == role, "原生角色配置包含无效字段")
    return raw, saved


def native_issue(engine, config):
    provider = config.get("agents", {}).get("providers", {}).get(engine, {})
    if provider.get("enabled") is False:
        return f"请先在 Paseo 启用 {engine}"
    if provider.get("extends") not in (None, engine):
        return f"{engine} 已绑定其他提供方"
    return None
