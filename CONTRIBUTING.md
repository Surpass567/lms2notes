# 贡献指南

感谢你想帮忙！这个项目最初的动机很朴素：**让同学复习时能搜到老师说过的话**。

## 报告问题

开 Issue 前请先：

1. 搜一遍 [FAQ](docs/faq.md) 和现有 Issue；
2. 跑一次 `lms2notes doctor`，把输出贴进 Issue（它会打印 Python/ffmpeg/依赖版本）；
3. 描述**你期望的结果**与**实际结果**，附上最小复现命令。

## 提 PR

```bash
git clone https://github.com/Surpass567/lms2notes.git
cd lms2notes
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[all,dev]"

ruff check .        # 必须通过
pytest -q           # 必须全绿
```

约定：

- **提交信息**：`feat:` / `fix:` / `docs:` / `refactor:` / `test:` / `chore:` 前缀（Conventional Commits）；
- **一个 PR 一件事**，别把格式化改动和功能改动混在一起；
- **新增逻辑要带测试**：本项目把关键算法都写成了纯函数，就是为了好测；
- **不要提交**：录像、音频、模型、`cookies.json`、任何含个人信息的数据（`.gitignore` 已挡住大部分）。

## 想接入别的学校/平台？

最受欢迎的一类贡献。做法：

1. 在 `src/lms2notes/providers/` 新建 `myschool.py`，继承 `Provider`，实现
   `list_lessons()` 与 `resolve(lesson)`（返回带 `url` 的 `Track` 列表）；
2. 把「响应 → 数据类」的解析写成**纯函数**，并在 `tests/fixtures/` 放一份**脱敏**的响应快照；
3. 在 `providers/__init__.py` 注册，然后 `lms2notes --provider myschool ...` 即可。

## 代码风格

- 行宽 110，`ruff` 规则见 `pyproject.toml`；
- 中文注释/日志是可以的（面向中文用户），但**变量名、函数名用英文**；
- 注释解释「为什么」，不要复述「做了什么」；
- 出错信息写给人看：说清**发生了什么** + **怎么办**（参考 `errors.py` 的 `hint`）。

## 安全与隐私

- 登录态、课程视频、转写文本都属于个人数据，**不要**贴到公开 Issue；
- 提 Issue 时请把学号、姓名、课程名做脱敏处理。
