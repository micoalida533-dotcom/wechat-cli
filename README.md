# wechat-cli — 微信聊天记录离线索引与查询

把**已经导出的**微信群聊/私聊记录导入本地 SQLite 索引，按时间、群、发送者、关键词查询，输出 JSON。
不连接微信客户端、不发送消息、不联网。Windows x64 解压即用（自带运行时，**不需要安装 Python**）。

> 想要免手工导出、直接从本机微信抓新消息 → 用配套仓库 **[wechat-collector](https://github.com/micoalida533-dotcom/wechat-collector)**（见下文「拿新消息」）。

## 快速开始（3 步）

1. 到 [Releases](../../releases) 下载 `wechat-cli-1.1-win-x64.zip`，解压到一个固定目录（不要在压缩包里直接运行；别放网络同步盘）。
2. 在解压目录打开 PowerShell，跑自检：

   ```powershell
   .\verify.ps1
   .\wechat-cli.cmd --version
   .\wechat-cli.cmd doctor
   ```
   - `verify.ps1` 显示 `PASS: 3 messages, 2 chats, 0 duplicate inserts ...` 就是能用。
   - `doctor` 显示 `readable: false / freshness: "missing"` 属正常（还没导入数据）。
3. 导入、查询（见下）。

命令返回 **UTF-8 JSON**（`{"ok": true, "data": ...}`），成功退出码 0、失败 2。中文在管道里是 `\uXXXX` 转义，解析 JSON 即还原。

## 导入

```powershell
wechat-cli.cmd sync --source "D:\Exports\manifest.json"
wechat-cli.cmd sync --source "D:\Exports\chat.csv" --account work --chat team --kind group --name 设计组
wechat-cli.cmd sync --source "D:\Exports\messages.jsonl" --account work --only-chat team --only-chat client1
```

支持：每行一个 JSON 对象的 **JSONL**、JSON 数组 / 含 `messages` 数组的 JSON、带表头的 **UTF-8 CSV**、以及清单 `manifest.json`（单批一个子目录，内含清单 + 数据文件）。

**一张表的格式约定**（字段越多越好用）：

| 字段 | 约定 |
|---|---|
| `account`、`chat_id` | 稳定账号 / 会话标识（单会话导入可用 `--account --chat` 补） |
| `chat_name`、`kind` | 显示名；`group` 或 `direct`（ID 以 `@chatroom` 结尾默认 group） |
| `message_id` | **强烈建议提供**稳定 ID；唯一键 = 账号+会话+消息 ID |
| `time` / `timestamp` | ISO 时间，或 Unix 秒 / 毫秒；缺省按北京时间 |
| `sender_id`、`sender` | 发送者 ID 与显示名 |
| `content` / `text`、`type` | 正文；`type` 默认 `text` |
| `sort_seq` | 同时刻排序参考 |

```json
{"account":"demo","chat_id":"main","chat_name":"示例群","kind":"group","message_id":"m0","time":"2026-12-18T18:00:00+08:00","sender":"主持","type":"text","content":"请在19点前提交。"}
```

清单示例（`manifest.json`，数据文件与它同级）：

```json
{"account":"demo","groups":[{"username":"main","kind":"group","nick_name":"示例群","file":"group-01.jsonl","message_count":2}]}
```

`sync` 按（账号、会话、`message_id`）去重，**只追加新消息，不覆盖旧正文**；缺 `message_id` 时会用「时间+发送者+类型+正文」摘要代替（真实重复发言可能被合并）。清单里的 `message_count` 与实际条数不符会整批回滚。

## 查询

```powershell
wechat-cli.cmd accounts
wechat-cli.cmd groups --account <账号>
wechat-cli.cmd groups --search 设计
wechat-cli.cmd history --account <账号> --chat <群名或ID> --since 2026-12-01 --until 2026-12-19 --limit 200
wechat-cli.cmd search --account <账号> --keyword 提交 --sender 某甲 --since 2026-12-01
```

- 时间区间**左闭右开**，缺省 UTC+8；`history`/`search` 默认从新到旧，`--limit` 默认 100、最大 10000。
- 翻页：取返回的 `data.next_offset` 作为下一次 `--offset`，直到为 `null`；写入期间分页可能移动，建议先限定 `--until`，再按 `message_id` 去重。
- `--chat` 精确匹配群名或 ID；重名时请带 `--account` 并用 ID。

## 拿新消息：配合 wechat-collector

本仓库只做「离线导入 → 索引 → 查询」。要**免手工导出**，请安装配套仓库：

**https://github.com/micoalida533-dotcom/wechat-collector**

它从本机已登录的微信数据库只读导出成标准 JSONL + manifest 目录（`export-<时间戳>\`），把这个目录投进收件箱即可入库：

```powershell
# 1) 导出（在 wechat-collector 目录里跑，细节看那边 README）
#    得到 out\export-20261219-003423\{manifest.json, group-01.jsonl, ...}
# 2) 把整份 export 目录复制到 inbox 的子目录（清单不能直接放 inbox 根目录）
#    D:\wechat-index\inbox\batch1\...
# 3) 入库
wechat-cli.cmd --home D:\wechat-index watch --once --inbox D:\wechat-index\inbox
```

环境提示（collector 侧）：Windows x64；微信 4.1.x **已登录且 Weixin.exe 在运行**；已实测微信版本 **4.1.15.13**——其它版本会**警告但仍会尝试（不阻断）**，失败请升级/回退微信或反馈版本号。

## 持续监听 / 手动粘贴

```powershell
wechat-cli.cmd --home D:\wechat-index watch --interval 15   # 每 15 秒扫 inbox
wechat-cli.cmd --home D:\wechat-index status                # running / last_scan / errors / latest
wechat-cli.cmd --home D:\wechat-index stop
```

- 投递约定：先写成点号开头的临时文件/目录，写完再改名；`manifest.json` 必须放在 inbox 的子目录里；监听按 文件名+修改时间+大小 判重。
- `status` 的 `latest` / `doctor` 的 `freshness` 只代表**全库最新一条**，不代表某个群有新消息；`running` 只代表监听进程存活。
- 手动粘贴：把同一会话的文本复制到剪贴板后
  ```powershell
  $OutputEncoding = [Text.UTF8Encoding]::new($false)
  Get-Clipboard -Raw | .\wechat-cli.cmd --home D:\wechat-index paste --account demo --chat copied --kind group --date 2026-12-18
  ```

## 环境检查与常见问题

| 现象 | 先看什么 / 怎么办 |
|---|---|
| 命令找不到 | 用绝对路径或 `.\wechat-cli.cmd`；`doctor` 的 `on_path` 只是当前目录匹配，不代表已配置 PATH |
| `readable=false` / `freshness=missing` | 还没导入数据；核对 `--home` 路径 |
| `running=true` 但没有新消息 | 看 `status` 的 `last_scan`、`scan.errors`、`inbox` 和逐群 `latest`；空目录只说明没收到文件 |
| `freshness=stale` | 全库最新一条超过阈值（默认 24 小时，`doctor --max-age-hours N` 可改） |
| 数据重复/缺失 | 对比账号、会话、`message_id`、批次条数、时区；先在新 `--home` 重放，保留原库 |
| 非 Windows / 没装 Python | `python3 -I -B wechat-cli.pyz doctor`（Python 3.10+，纯标准库，无第三方依赖）；或直接用系统 Python 跑 `wechat_cli.py` |
| 需要固定数据目录 | `--home <目录>`（写在子命令前，优先于环境变量 `WECHAT_CLI_HOME`，默认是程序旁 `private\`） |

## 边界与注意事项

- **数据边界**：索引是明文 SQLite。`--only-chat` 等参数只是导入过滤，**不是权限隔离**；不同用途请用不同的 `--home` 目录并用系统目录权限控制。
- **不连接微信**：`watch` 只监视收件箱文件；`sync`/`paste` 只读你给的文件。图片/语音只保留上游给的描述，不解析二进制。
- **同 ID 不覆盖**：撤回、编辑需由上游另行表达。
- **分发**：分享程序时排除 `private\`、`.venv\`、index、导出文件与收件箱。程序本身不含任何账号或聊天数据。

## 测试

```powershell
.\runtime\python.exe -I -B .\test_cli.py
.\runtime\python.exe -I -B .\test_watch.py
```

## 许可

Apache License 2.0（见 [LICENSE](LICENSE) / [NOTICE](NOTICE)）。
