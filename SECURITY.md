# 安全策略

## 报告安全问题

如果发现**登录态泄漏、任意文件写入、命令注入**这类问题，请不要开公开 Issue，
直接发邮件到仓库主页可见的联系邮箱，或使用 GitHub 的
[私密漏洞报告](https://docs.github.com/zh/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)。

## 本项目会接触到的敏感数据

| 数据 | 存放位置 | 说明 |
|---|---|---|
| 登录态 Cookie | `~/.lms2notes/cookies.json` | 等价于你的登录凭证，**不要外传、不要提交** |
| 课程视频 | 你指定的输出/缓存目录 | 受版权保护，仅个人复习使用 |
| 转写与 OCR 文本 | 输出目录 | 可能含个人信息（点名、学号等），分享前自行脱敏 |

## 设计上的防护

- 所有 ffmpeg 调用都用参数列表（`subprocess.run([...])`），**不经过 shell**，避免命令注入；
- 外部路径一律用 `pathlib.Path`，不拼接字符串；
- 中间产物目录名来自视频文件名，做了 slug 化，避免路径穿越；
- 仓库 `.gitignore` 默认排除 `cookies.json`、`*.mp4`、`*.wav`、模型目录等。

## 支持的版本

只有最新发布版（见 Releases）会收到安全修复。
