import ast
import difflib
import json
import operator
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

from agent_backend.core.config import settings

WORKSPACE = Path(settings.agent_workspace).expanduser().resolve()

# read_file 单次返回的默认行数上限
READ_FILE_DEFAULT_LIMIT = 500
# 二进制判定只采样文件头部这么多字节
BINARY_SNIFF_BYTES = 8192


def resolve_inside_workspace(path: str) -> Path:
    target = (WORKSPACE / path).resolve()
    if not target.is_relative_to(WORKSPACE):
        raise PermissionError(f"路径越界: {path!r}，只能访问 workspace 内的相对路径")
    return target


# ---------- Schema ----------

TIME_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_current_time",
        "description": "获取用户电脑上的当前本地时间。"
        "凡涉及'现在/今天/几点'的问题必须调用。",
        "parameters": {"type": "object", "properties": {}},
    },
}


def get_current_time() -> str:
    return json.dumps({"unix": time.time(), "iso": time.strftime("%Y-%m-%d %H:%M:%S")})


CALCULATOR_SCHEMA = {
    "type": "function",
    "function": {
        "name": "calculator",
        "description": "计算四则运算表达式，支持 + - * / ( ) 与小数。"
        "凡需要精确算术的问题都应调用，避免心算出错。",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "要计算的表达式，如 '3.5 * 24 + 1'。"
                    "不支持乘方等其他运算。",
                }
            },
            "required": ["expression"],
        },
    },
}


def calculator(expression: str) -> str:
    try:
        result = _eval_node(ast.parse(expression, mode="eval"))
    except ZeroDivisionError:
        return json.dumps({"error": "除零错误"})
    except Exception as e:  # SyntaxError / 白名单拒绝等
        return json.dumps({"error": f"无法计算：{e}"})
    return json.dumps({"result": result})


# 安全求值:白名单节点递归下降,白名单外(变量、函数调用、乘方等)一律拒绝,
# 从根上杜绝 eval 注入
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        if isinstance(node.value, bool):  # bool 是 int 子类,True/False 不当数字
            raise ValueError("不支持布尔常量")
        return node.value
    if isinstance(node, ast.BinOp):
        op = _BIN_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"不支持的运算符 {type(node.op).__name__}")
        return op(_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        value = _eval_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    raise ValueError(f"不支持的表达式元素 {type(node).__name__}")


READ_FILE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "读取 workspace 内文本文件的内容。"
        f"长文件默认只返回前 {READ_FILE_DEFAULT_LIMIT} 行，"
        "用 offset/limit 翻页读取后续内容。"
        "修改文件前必须先调用本工具看清现状。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "workspace 内的相对路径，如 'src/main.py'",
                },
                "offset": {
                    "type": "integer",
                    "description": "可选。起始行号（从 1 计），默认 1",
                },
                "limit": {
                    "type": "integer",
                    "description": (
                        f"可选。本次读取行数上限，默认 {READ_FILE_DEFAULT_LIMIT}"
                    ),
                },
            },
            "required": ["path"],
        },
    },
}


def read_file(path: str, offset: int | None = None, limit: int | None = None) -> str:
    """读文本:offset(1 起)/ limit 翻页;超限截断;二进制报错。"""
    target = resolve_inside_workspace(path)
    if not target.is_file():
        return json.dumps({"error": f"文件不存在: {path}"})
    raw = target.read_bytes()
    if b"\x00" in raw[:BINARY_SNIFF_BYTES]:  # 头部采样判定二进制即可
        return json.dumps({"error": "二进制文件，不支持"})
    lines = raw.decode("utf-8", errors="replace").splitlines()
    start = max(offset or 1, 1) - 1
    limit = limit or READ_FILE_DEFAULT_LIMIT
    content = "\n".join(lines[start : start + limit])
    if start + limit < len(lines):
        content += (
            f"\n…（共 {len(lines)} 行，已截断，可用 offset={start + limit + 1} 翻页）"
        )
    return json.dumps({"path": path, "total_lines": len(lines), "content": content})


LIST_DIR_SCHEMA = {
    "type": "function",
    "function": {
        "name": "list_dir",
        "description": "列出 workspace 内某目录的直接子项（目录优先、字母序）。"
        "不确定文件路径时先用本工具查看，不要猜路径。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "可选。workspace 内的相对目录路径，默认根目录",
                }
            },
        },
    },
}


def list_dir(path: str | None = None) -> str:
    """列目录:目录优先、名字母序,每项 {name, type, size}。"""
    target = resolve_inside_workspace(path or ".")
    if not target.is_dir():
        return json.dumps({"error": f"目录不存在: {path}"})
    entries = [
        {
            "name": item.name,
            "type": "dir" if item.is_dir() else "file",
            "size": item.stat().st_size,
        }
        for item in target.iterdir()
    ]
    entries.sort(key=lambda e: (e["type"] != "dir", e["name"].lower()))
    return json.dumps({"path": path or ".", "entries": entries})


WRITE_FILE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "write_file",
        "description": "在 workspace 内新建或整篇覆盖写入文本文件，"
        "父目录不存在会自动创建。写入前需用户审批。"
        "创建新文件或大幅重写时用本工具；只改局部用 edit_file。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "workspace 内的相对路径",
                },
                "content": {
                    "type": "string",
                    "description": "完整的文件新内容",
                },
            },
            "required": ["path", "content"],
        },
    },
}


def write_file(path: str, content: str) -> str:
    """覆盖或新建;顺序:拼路径 → resolve → 校验 → mkdir parents → 写。"""
    target = resolve_inside_workspace(path)  # 校验必须先于建目录
    created = not target.exists()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return json.dumps(
        {"path": path, "created": created, "bytes": len(content.encode("utf-8"))}
    )


EDIT_FILE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "edit_file",
        "description": "对 workspace 内文本文件做精确字符串替换。"
        "old_text 必须与文件内容逐字符精确匹配（包括缩进与空格），"
        "且在全文中恰好出现一次。修改文件局部时用本工具而非 write_file。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "workspace 内的相对路径",
                },
                "old_text": {
                    "type": "string",
                    "description": "要被替换的原文，须逐字符精确匹配且全文唯一",
                },
                "new_text": {
                    "type": "string",
                    "description": "替换后的新文本",
                },
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
}


def edit_file(path: str, old_text: str, new_text: str) -> str:
    """精确替换:0 次命中时附最接近片段提示(repr 展示空白字符);多次命中报错。"""
    if not old_text:
        return json.dumps({"error": "old_text 不能为空"})
    target = resolve_inside_workspace(path)
    if not target.is_file():
        return json.dumps({"error": f"文件不存在: {path}"})
    content = target.read_text(encoding="utf-8")
    count = content.count(old_text)
    if count == 0:
        # 不匹配通常是空白/缩进差异,repr 能暴露不可见字符
        closest = difflib.get_close_matches(
            old_text, _snippets(content, len(old_text.splitlines())), n=1
        )
        hint = f"，文件中最接近的片段: {closest[0]!r}" if closest else ""
        return json.dumps(
            {"error": f"old_text 在文件中出现 0 次{hint}；请逐字符核对（含缩进与空格）"}
        )
    if count > 1:
        return json.dumps(
            {"error": f"old_text 出现 {count} 次；请带上更多上下文使 old_text 全文唯一"}
        )
    target.write_text(content.replace(old_text, new_text, 1), encoding="utf-8")
    return json.dumps({"path": path, "replaced": True})


def _snippets(content: str, width: int) -> list[str]:
    """按 width 行把文件切成重叠片段,供 get_close_matches 查找相近内容。"""
    lines = content.splitlines()
    return ["\n".join(lines[i : i + width]) for i in range(len(lines))]


# ---------- 变更预览(审批 diff)----------


class DiffLine(TypedDict):
    """结构化 diff 行:前端按 type 染色(ctx 灰、add 绿、del 红)。"""

    type: Literal["ctx", "add", "del"]
    text: str


def make_diff(old: str, new: str) -> list[DiffLine]:
    """行级 diff:SequenceMatcher opcodes → 结构化行。
    equal→ctx;replace→先 del 后 add;delete→del;insert→add。"""
    old_lines, new_lines = old.splitlines(), new.splitlines()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    out: list[DiffLine] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            out.extend({"type": "ctx", "text": line} for line in old_lines[i1:i2])
        elif tag == "replace":
            out.extend({"type": "del", "text": line} for line in old_lines[i1:i2])
            out.extend({"type": "add", "text": line} for line in new_lines[j1:j2])
        elif tag == "delete":
            out.extend({"type": "del", "text": line} for line in old_lines[i1:i2])
        else:  # insert
            out.extend({"type": "add", "text": line} for line in new_lines[j1:j2])
    return out


def build_diff_preview(name: str, arguments: dict) -> list[DiffLine] | None:
    """组装审批卡的 diff 预览:name 是模型发起的工具调用名,
    arguments 是该次调用的参数 dict;非写入类工具或无法构造 diff 时返回 None。"""
    try:
        if name == "write_file":
            target = resolve_inside_workspace(arguments["path"])
            old = target.read_text(encoding="utf-8") if target.is_file() else ""
            return make_diff(old, arguments["content"])
        if name == "edit_file":
            target = resolve_inside_workspace(arguments["path"])
            if not target.is_file():
                return None
            content = target.read_text(encoding="utf-8")
            old_text, new_text = arguments["old_text"], arguments["new_text"]
            if content.count(old_text) != 1:
                return None
            lines = content.splitlines()
            line_no = content.count("\n", 0, content.index(old_text))  # 起始行
            width = old_text.count("\n") + 1  # 命中占的行数
            before = lines[max(0, line_no - 2) : line_no]
            after = lines[line_no + width : line_no + width + 2]
            # 字面量行须标注 DiffLine:否则与 make_diff 返回值联合成
            # list[DiffLine | dict],撞上 list 的不变性(invariant)类型不匹配
            ctx_before: list[DiffLine] = [
                {"type": "ctx", "text": line} for line in before
            ]
            ctx_after: list[DiffLine] = [
                {"type": "ctx", "text": line} for line in after
            ]
            return ctx_before + make_diff(old_text, new_text) + ctx_after
    except (KeyError, OSError, ValueError):
        return None
    return None


# ---------- 注册表 ----------


@dataclass(frozen=True)
class Tool:
    """一个工具的完整登记:name 对外(模型调用/SSE 事件/审批),
    schema 是给模型的说明书,fn 是执行体,requires_approval 标记写入类。"""

    name: str
    schema: dict
    fn: Callable[..., str]
    requires_approval: bool = False


READ_SKILL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "read_skill",
        "description": "读取一个技能的完整说明书(渐进式加载)。"
        "先按 system 提示里的「可用技能」清单判断哪个匹配当前任务,"
        "再调用本工具读取,然后严格照说明行事。",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "技能名,见 system 提示中的技能清单",
                },
            },
            "required": ["name"],
        },
    },
}


def read_skill(name: str) -> str:
    from agent_backend.agent.extensions import render_skill

    return render_skill(name)


# 列表顺序 = schema 提交给模型的顺序;新增工具在这里登记一行即可
TOOLS: list[Tool] = [
    Tool(get_current_time.__name__, TIME_TOOL_SCHEMA, get_current_time),
    Tool(calculator.__name__, CALCULATOR_SCHEMA, calculator),
    Tool(read_file.__name__, READ_FILE_SCHEMA, read_file),
    Tool(list_dir.__name__, LIST_DIR_SCHEMA, list_dir),
    Tool(read_skill.__name__, READ_SKILL_SCHEMA, read_skill),
    Tool(write_file.__name__, WRITE_FILE_SCHEMA, write_file, requires_approval=True),
    Tool(edit_file.__name__, EDIT_FILE_SCHEMA, edit_file, requires_approval=True),
]

# agent 循环靠它分发:名字 -> 工具单元
TOOL_REGISTRY: dict[str, Tool] = {tool.name: tool for tool in TOOLS}


def all_tool_schemas() -> list[dict]:
    """全部工具的 schema,发给模型作为可用工具清单。"""
    return [tool.schema for tool in TOOLS]
