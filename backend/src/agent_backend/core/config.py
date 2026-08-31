from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ---- 调试 ----
    debug: bool = False

    # ---- 数据库 ----
    # postgresql+psycopg:// = SQLAlchemy 的 psycopg 异步驱动写法
    database_url: str = "postgresql+psycopg://127.0.0.1:5432/mini_agent"
    database_echo: bool = False

    # ---- LLM provider ----
    # openai（含 DeepSeek/GLM/Qwen 等兼容端点）| anthropic
    agent_provider: str = "openai"

    # ---- OpenAI ----
    agent_openai_api_key: str = ""
    agent_openai_base_url: str = ""
    agent_openai_model: str = ""

    # ---- Anthropic ----
    agent_anthropic_api_key: str = ""
    agent_anthropic_base_url: str = ""
    agent_anthropic_model: str = ""

    # ---- workspace ----
    # 智能体唯一可读写的目录(文件工具的第一道安全边界);支持 ~ 展开。
    # 默认值须指向仓库外的专用目录——绝不能默认到项目目录,否则文件工具可改到自身代码
    agent_workspace: str = "~/mini-agent-workspace"

    # ---- 上下文预算(单位 token) ----
    # 模型上下文窗口(换模型时同步修改)
    agent_context_window: int = 1000000
    # 输出预留: 回复正文 + 工具调用参数
    agent_output_reserve: int = 8000

    @property
    def agent_context_budget(self) -> int:
        """历史 token 上限 = 窗口 − 输出预留 − 安全余量 2k;trim_history 的裁剪阈值。"""
        return self.agent_context_window - self.agent_output_reserve - 2000

    # ---- 思考流 ----
    # 推理模型的思考增量随流转发(前端"思考中"面板)
    agent_thinking: bool = True
    # anthropic 协议 thinking 的 budget_tokens(须小于请求的 max_tokens)
    agent_thinking_budget: int = 2048


settings = Settings()
