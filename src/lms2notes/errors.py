"""异常类型：让 CLI/GUI 能给用户一句人话，而不是堆栈。"""

from __future__ import annotations


class Lms2NotesError(Exception):
    """所有可预期错误的基类。"""

    hint = ""

    def __str__(self) -> str:  # pragma: no cover - 纯展示
        base = super().__str__()
        return f"{base}\n\n提示：{self.hint}" if self.hint else base


class DependencyError(Lms2NotesError):
    """缺少可选依赖或外部程序（ffmpeg 等）。"""

    hint = "缺少依赖时请参考 README「安装」一节：pip install -e '.[all]'"


class ConfigError(Lms2NotesError):
    """数据目录不可写、配置项非法等。"""

    hint = (
        "用 --home 指定一个可写目录，或设置环境变量：\n"
        "  set LMS2NOTES_HOME=D:\\lms2notes"
    )


class AuthError(Lms2NotesError):
    """登录态缺失/过期。"""

    hint = "运行 `lms2notes login` 重新导出登录态（或 --cookie-file 导入 cookies）。"


class ProviderError(Lms2NotesError):
    """接口返回不符合预期（结构变化、权限不足等）。"""


class MediaError(Lms2NotesError):
    """ffmpeg 处理失败。"""


class Cancelled(Lms2NotesError):
    """用户取消（GUI 停止按钮）。"""
