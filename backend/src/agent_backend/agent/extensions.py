import json
from dataclasses import dataclass
from pathlib import Path

from agent_backend.tools import WORKSPACE

AGENTS_MD = "AGENTS.md"
CLAUDE_MD = "CLAUDE.md"
SKILL_FILE = "SKILL.md"

USER_AGENTS_DIR = Path.home() / ".agents"

SKILL_ROOTS: list[Path] = [
    WORKSPACE / ".agent" / "skills",
    WORKSPACE / ".claude" / "skills",
    USER_AGENTS_DIR / "skills",
]
COMMAND_ROOTS: list[Path] = [
    WORKSPACE / ".agent" / "commands",
    WORKSPACE / ".claude" / "commands",
    USER_AGENTS_DIR / "commands",
]
# 指令文件按层注入:项目层之后是用户级全局层
INSTRUCTION_FILES: list[tuple[Path, str]] = [
    (WORKSPACE / AGENTS_MD, "# 项目指令（来自 AGENTS.md，用户为本工作区定的规矩）"),
    (WORKSPACE / CLAUDE_MD, "# 项目指令（来自 CLAUDE.md，用户为本工作区定的规矩）"),
    (
        USER_AGENTS_DIR / AGENTS_MD,
        "# 全局指令（来自 ~/.agents/AGENTS.md，用户为所有工作区定的规矩）",
    ),
]


@dataclass(frozen=True)
class SkillMeta:
    name: str
    description: str
    path: str  # 绝对路径:技能可能来自 workspace 之外的 ~/.agents


@dataclass(frozen=True)
class CommandMeta:
    name: str
    description: str
    template: str


def load_agents_md() -> str:
    """各层指令原文按注入顺序拼接(项目 AGENTS.md/CLAUDE.md + 全局
    ~/.agents/AGENTS.md);全都不存在时为空串。"""
    return "\n\n".join(content for _, content in _load_instructions())


def list_skills() -> list[SkillMeta]:
    metas: dict[str, SkillMeta] = {}
    for root in SKILL_ROOTS:
        for skill_md in sorted(root.glob(f"*/{SKILL_FILE}")):
            meta = _parse_skill(skill_md)
            if meta is not None:
                metas.setdefault(meta.name, meta)
    return list(metas.values())


def list_commands() -> list[CommandMeta]:
    """子目录递归,相对路径的 / 换成 : 作命名空间(Claude Code 约定:
    commands/wiwork_h5/test-case.md -> wiwork_h5:test-case);
    frontmatter 的 description 供菜单展示,正文作模板。同名先到先得。"""
    metas: dict[str, CommandMeta] = {}
    for root in COMMAND_ROOTS:
        for md in sorted(root.glob("**/*.md")):
            name = md.relative_to(root).with_suffix("").as_posix().replace("/", ":")
            if name in metas:
                continue
            try:
                text = md.read_text(encoding="utf-8")
            except OSError:
                continue
            fields, body = _split_frontmatter(text)
            metas[name] = CommandMeta(
                name=name,
                description=fields.get("description", ""),
                template=body.strip(),
            )
    return list(metas.values())


def render_skill(name: str) -> str:
    """按名取 SKILL.md 全文(工具约定的 JSON 载荷)。
    未知技能返回 error 键——错误回传给模型,让它对照可用清单自我修正。"""
    for meta in list_skills():
        if meta.name == name:
            instructions = Path(meta.path).read_text(encoding="utf-8")
            return json.dumps(
                {"skill": name, "instructions": instructions}, ensure_ascii=False
            )
    available = ", ".join(m.name for m in list_skills()) or "无"
    return json.dumps(
        {"error": f"未知技能 {name!r}，可用技能：{available}"}, ensure_ascii=False
    )


def build_system_suffix() -> str:
    """拼进 system prompt 的扩展块:分层指令 + 技能清单(渐进披露的常驻层)。
    清单只放 name + description,正文等模型用 read_skill 按需取。"""
    parts = [f"{header}\n\n{content}" for header, content in _load_instructions()]
    skills = list_skills()
    if skills:
        lines = "\n".join(f"- {m.name}：{m.description}" for m in skills)
        parts.append(
            "# 可用技能（渐进式加载：判断当前任务匹配某技能时，先调用 read_skill"
            " 工具读取其说明书，然后严格照说明行事）\n\n" + lines
        )
    return "\n\n".join(parts)


def _load_instructions() -> list[tuple[str, str]]:
    """(标题, 正文) 逐层读取;不存在或不可读 = 该层没有指令,静默跳过。
    AGENTS.md 与 CLAUDE.md 常互为软链,正文相同的层只保留靠前的一个。"""
    blocks: list[tuple[str, str]] = []
    seen: set[str] = set()
    for path, header in INSTRUCTION_FILES:
        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if content and content not in seen:
            seen.add(content)
            blocks.append((header, content))
    return blocks


def _parse_skill(path: Path) -> SkillMeta | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    fields, _ = _split_frontmatter(text)
    return SkillMeta(
        name=fields.get("name") or path.parent.name,
        description=fields.get("description", ""),
        path=path.as_posix(),
    )


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """最小 frontmatter 解析:首行 --- 开始、到下一个 --- 行为止的 key: value,
    其后为正文。没有起始 --- 或没有闭合 --- 时,字段为空、正文原样返回。
    支持 YAML 块标量(description: > 后跟缩进行,技能文件常用)。"""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text
    fields: dict[str, str] = {}
    i = 1
    while i < len(lines):
        line = lines[i]
        if line.strip() == "---":
            return fields, "".join(lines[i + 1 :])
        key, sep, value = line.partition(":")
        if sep:
            value = value.strip()
            if value in {">", "|", ">-", "|-", ">+", "|+"}:
                value, i = _read_block_scalar(lines, i + 1, folded=value[0] == ">")
                fields[key.strip()] = value
                continue
            fields[key.strip()] = _unquote(value)
        i += 1
    return {}, text


def _read_block_scalar(lines: list[str], start: int, folded: bool) -> tuple[str, int]:
    """从 start 起的空行/缩进行拼成块标量值;返回 (值, 下一行下标)。"""
    block: list[str] = []
    i = start
    while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t"):
        if lines[i].strip():
            block.append(lines[i].strip())
        i += 1
    return (" " if folded else "\n").join(block), i


def _unquote(value: str) -> str:
    """去掉成对的首尾引号(name: "foo" 的 foo)。"""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value
