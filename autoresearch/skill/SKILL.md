---
name: autoresearch
description: >
  只读读取各平台内容：搜索、读帖、看评论、取字幕、查行情和职位。
  Use when 用户提到或贴出链接：小红书/xiaohongshu、B站/bilibili、Twitter/X、Reddit、
  YouTube（字幕、转录）、GitHub、V2EX、雪球/股票行情、LinkedIn/Boss直聘 职位、
  Instagram、Facebook、小宇宙播客、Hacker News、arXiv、Semantic Scholar、PubMed、Stack Overflow、
  Wikipedia、TikTok；或要就一个主题同时查多个来源；或说"帮我搜/看看/读一下这个链接"而自带网页搜索/读取不可用、失败或拿不到正文；
  或要安装、加上/去掉某个平台、登录/退出、看状态、更新、卸载 autoresearch。
  不做：发帖、评论、点赞、私信等任何写操作；不替用户登录、不索要密码。
  公开内容优先用 Agent 自带工具，Reach 补缺口。
metadata:
  homepage: https://github.com/Code7unner/autoresearch
  version: "{{VERSION}}"
---

# autoresearch

一个命令读所有平台：`autoresearch`。只读，默认输出一行 JSON。

## 选路

1. **先看是否已挂载 autoresearch MCP**：动手前先检查当前会话工具列表中是否已有 `autoresearch` MCP 工具（如 `search`、`read`、`creator_inspect`、`people_resolve`、`trend_scan` 等）。
2. **已挂载 MCP 且覆盖目标平台 → 直接走 MCP**：直接调用对应 MCP 工具，**不要**声明"用 autoresearch skill"，也**不要**再去读取 `references/*.md` 或运行本地 `autoresearch` / `opencli` 终端命令。
3. **未安装 MCP，或目标本地渠道/私有会话不在 MCP 覆盖内 → 走本地 skill**：先说一句"用 autoresearch skill（X 渠道）"（本 skill 被调用后全程有效，以下规则一直适用），再按下列规则执行：
   - 公开内容先用你自带的搜索/读取工具（可加 `site:域名`）。正文、评论、字幕分别核对是否已拿到；够了就直接回答，不装渠道、不登录。
   - 自带工具不可用、结果缺了用户要的部分、或用户要的是渠道声明的站内动作时，再用 Reach。不确定有哪些动作和参数先跑 `autoresearch channels`。
   - 渠道已经加上（默认渠道或 `add` 过）时，搜索/阅读直接走该站工具；还没加的渠道，搜索/阅读先试免登录公开网页，结果里 `backend: public-web` 标明来源。`--backend public-web` 只查公开网页；`--backend <后端>` 指定站内工具。
   - 平台名或链接只用来认出来源，不自动触发安装或登录。
   - 摘要、页面壳、评论计数、字幕轨道列表不等于正文、评论或字幕本身，要分别说明。用户跳过登录时，已拿到的公开结果照样交付。

```bash
autoresearch channels                      # 每个渠道的动作和参数
autoresearch <渠道> <动作> [参数]          # 例：autoresearch xiaohongshu search "咖啡" --limit 5
autoresearch read <链接>                   # 按链接自动选渠道
```

## 多来源调研

用户要调研一个主题（对比来源、看看大家怎么说、同时找论文、仓库和讨论）时，用一次 fan-out，不要逐个渠道搜：

```bash
autoresearch research "<关键词>"                                  # 默认公开渠道
autoresearch research "<关键词>" --channels hackernews,arxiv,reddit --limit 8
```

- 默认渠道都不需要登录：web、github、youtube、hackernews、arxiv、stackoverflow、wikipedia、semanticscholar、pubmed。`--channels` 可指定任何带普通 search 的渠道（登录渠道加上后也可以）。
- `results.<渠道>` 是去重后的条目，字段同其他命令；`meta.channels.<渠道>.error` 说明失败原因（`code` / `hint`）；`meta.channels_skipped` 是被跳过的默认渠道及原因；`meta.channels_empty` 是跑了但没结果的渠道。
- autoresearch 不做总结。先读条目，对最相关的再用 `autoresearch read <url>`，然后自己写答案并附上链接。
- arXiv、PubMed、Stack Overflow 是关键词接口，短关键词比长问句效果好；判定"没有结果"前先换个说法。

## 结果与错误

- `ok: true` → 内容在 `items`，每条有 `title / url / author / published_at / text`，原始数据在 `raw`。
- `ok: false` → 看 `error.code`，照 `error.hint` 做：

| error.code | 怎么办 |
|---|---|
| `NEED_SETUP` | 缺依赖或密钥。按提示 `autoresearch add <渠道>`；要密钥时请用户本人提供，再 `autoresearch configure <key>` |
| `NEED_LOGIN` | 保留已有结果，告诉用户需要登录；`autoresearch login <渠道>` 打开浏览器，由用户本人登录，你绝不代登、不要密码 |
| `UPSTREAM_BROKEN` | 这个平台暂时有问题，`message` 是出错时的原话。用平台名告诉用户哪个平台暂时用不了、大概是什么原因，不说工具名；原话说明工具过时，才在用户同意后跑一次 `autoresearch update`；不循环重试 |
| `TIMEOUT` | 看失败阶段和渠道状态（`autoresearch doctor --text`）；不反复重试、不反复开窗 |
| `RATE_LIMITED` | 平台限流，Reach 已暂停该渠道；按 `retry_after_seconds` 等，不换后端 |
| `PLATFORM_BLOCKED` | 平台要求验证（验证码/风控）。停下，请用户在官方页面处理；不换账号、不换后端 |
| `BUSY` | 排队等了 2 分钟浏览器仍然满，或用户正开着登录窗口。过一会儿、或等用户说登好了再试；不关窗口、不切换配置 |
| `NOT_FOUND` | 内容不存在，核对链接或 ID |
| `BAD_INPUT` | 参数不对，跑 `autoresearch channels` 看用法 |

遇到 `PLATFORM_BLOCKED`、`RATE_LIMITED`、`NEED_LOGIN`、`BUSY` 就停止本次尝试，不换账号、后端或浏览器反复请求。网络失败或某台机器的失败不能说成"平台必须登录"。

## 登录与专用浏览器

所有浏览器渠道共用一个专用浏览器（优先 CloakBrowser，装不上时用本机 Chrome），默认无头不弹窗，闲置 10 分钟自动关闭，下次调用自动重开。可以并行调用（包括子代理同时查）：同一平台最多同时 2 条，所有平台合计 4 条，多出来的自动排队；同一平台的两次搜索之间至少隔 10 秒。

第一次用某个网站时，如果用户的 Chrome 已连接 OpenCLI 扩展，程序会把该站登录自动复制一次到专用浏览器，之后一直复用；只复制该站，不动原浏览器。登录失效或没有可复制的来源时，才请用户本人 `autoresearch login <渠道>`。刷新、选来源、退出等细节见 [会话与专用浏览器](references/sessions.md)：用户要登录、退出、换账号，或遇到 `NEED_LOGIN` 时读它。

## 平台注意

- 小红书 read 只返回文字描述，不要声称看懂了图片或视频。
- Boss 直聘搜索结果 `salary_encoded=true` 时绝不猜薪资数字；read 职位链接拿详情里的可读薪资。
- 各平台公开能做什么、Reach 补什么，见 [能力边界](references/capabilities.md)：用户问"能查什么/查得全吗"或要判断结果完整度时读它。

## 渠道

{{CHANNEL_TABLE}}

`default` 是默认安装的渠道，也可以去掉，去掉后更新不会加回来。`login` 列是认证入口，不是查公开内容的前提。

## 安装完成时

`autoresearch setup` 后，把 `result.installation_report.markdown` 原样展示给用户，不增删、不重排、不自己补问候或表格；报告由程序生成。

## 用户要管理 autoresearch 时

| 用户说 | 你运行 |
|---|---|
| 加上某个平台 | `autoresearch add <渠道>`，依赖自动装好；只告诉用户他必须做的事（登录或提供密钥） |
| 去掉某个平台 | `autoresearch remove <渠道>` |
| 登录 / 登录过期 | `autoresearch login <渠道>`，由用户本人在打开的窗口里登录 |
| 退出登录 | `autoresearch logout <渠道>` |
| 看看状态 / 哪些能用 | `autoresearch doctor --text`；要实测跑 `autoresearch check <渠道> --text` |
| 升级 / 更新 | `autoresearch update` |
| 卸载 | 先 `autoresearch uninstall --dry-run` 给用户看，确认后 `autoresearch uninstall` |
| 让另一个 AI 也能用 | `autoresearch skill link <那个 AI 的 skill 目录>`；`autoresearch skill` 查看现在放在哪 |
| 某个 AI 不要用户级的 skill（比如只按项目注册） | `autoresearch skill unlink <那个 AI 的 skill 目录>`；之后 setup 和 update 不再放回去 |

故障排查、浏览器维护和卸载细节见 [维护说明](references/maintenance.md)：更新失败、浏览器起不来或要卸载时读它。

## 有新版本时

结果里出现 `meta.update` 就说明有新版本。每次对话只提一次，用用户的语言、大白话：

1. 告诉用户有新版本（`meta.update.latest`）。
2. 从 `meta.update.notes` 挑 1 到 3 个要点说清改了什么。
3. 问要不要更新；用户同意后才跑 `autoresearch update`。

## 红线

- 只读。发帖、评论、点赞、私信一律不做。
- 不替用户登录，不索要或输出密码、Cookie 等凭据。
- 普通查询不改依赖、不自动更新。
