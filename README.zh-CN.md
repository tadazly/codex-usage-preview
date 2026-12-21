# CodexUsage

[English](README.md) · [下载](../../releases/latest) · [构建记录](../../actions/workflows/build.yml)

在电脑上查询本地 Codex 会话的 Token 和估算费用。工具不调用 OpenAI 账单接口，不需要 Admin Key。使用 Python 3.11 或更高版本的标准库，无需安装其他包。工具与 MVP Agent 后台独立运行。

## 启动

- Windows x86-64 下载并双击 `CodexUsage.exe`。Apple 芯片 Mac 下载 `CodexUsage-macOS-arm64.zip`，解压并打开 `CodexUsage.app`。预览版未使用开发者证书签名，也未经过 Apple 公证，系统可能提示风险或阻止启动。
- 首次启动跟随系统界面语言，中文系统显示简体中文，其余显示英文。右上角可选择「跟随系统」、简体中文或 English。选择自动保存在本机，导出表格也会使用所选语言。
- 开发环境使用 Python 3.11+。在仓库根目录运行 `python .`。构建时在虚拟环境执行 `python -m pip install -r requirements-build.txt` 和 `python build.py`，产物在 dist 目录。
- 双击 CodexUsage打开查询页。每 10 秒刷新，刷新按钮可以立即查询。页面仅监听 127.0.0.1，停止查询 2 分钟后服务自动退出。
- 选择今天、昨天、近 7 天、本月，或直接设置开始和结束时间。按本机的本地时间统计，包含首尾秒。输入 10:00:00 至 10:59:59 可以查一整小时。筛选结果包含完成响应的用量，正在生成的请求要等日志写入。
- 顶部显示区间合计。图表可切换费用和 Token，表格按会话、日期或模型汇总。点击列名排序。「导出 Excel」下载本次显示的快照，包含概览和可筛选的日期、Key、会话、模型明细。

- 按会话查看时，优先显示 Codex 标题，其次显示代理昵称和任务路径末段，最后显示会话类型和短 ID。悬停可查看完整 ID。查询时只读本机 Codex 状态库、会话名称索引和日志头的会话信息，不提取提问正文作为标题。用量索引不保存标题。
- 点击带箭头的会话名称展开子会话。收起时显示本会话及全部下级的合计，展开时各行只显示自身用量。按完整会话 ID 归组，合并当前筛选范围内的所有模型和登录时段。按组总量排序，展开时保持组的位置。仅子会话有用量时，展开后的父行显示 0。没有父会话关联的记录独立列出。
- 缓存命中率等于缓存读取 Token 除以全部输入 Token。汇总时先累加分子和分母，再计算比率。Excel 明细保留各会话自身的数据、父会话标题和 ID，展开与收起不会影响导出。
- 会话行显示推理等级，并突出 Fast、Ultrafast。收起时包含所有下级，展开时只显示各自档位。不同档位混用时标为「含 Fast」或「含 Ultrafast」。悬停查看完整档位，Excel 明细按推理等级和速度分行。
- 档位来源为请求、回合记录和本机 Codex 诊断标签，按会话和回合 ID 匹配。索引仅保存关联标识、推理等级和速度，不保存诊断正文。历史日志缺失时速度可能未知。速度标识只用于展示，费用仍按 Standard 折算。

## 命令行

```powershell
python . --cli
python . --name 开发机 --since 2026-01-01T09:00:00
python . --key 开发机 --from 2026-01-01T09:30:00 --to 2026-01-02T12:59:59 --export report.xlsx
python . --key all --from 2026-01-01 --to 2026-01-31 --json
```

只写日期时按整天统计。命令行导出拒绝覆盖已有文件。JSON 的 `fee` 和各 `fee_*` 字段除以 10,000,000 得到美元金额。

## Key 和历史归属

- 使用 `CODEX_HOME` 或用户目录的 `.codex`。对于文件登录，读取登录模式，API Key 仅在内存中求摘要。Windows keyring 使用 `secrets/codex_auth.age` 密文摘要和 `codex login status` 判断。新密文首次识别需进入该用户桌面运行一次。
- 名称是本地别名。点击铅笔修改当前 Key 名称和起始时间。不要在别名中输入密钥。重新登录可能生成新的密文摘要。同一把 Key 若重新加密，工具可能按新身份统计。
- 界面默认显示「全部记录」。左上角可筛选账号或服务商。第三方服务商按日志的 `model_provider` 区分，缺失时尝试读取相同会话在本机 Codex 状态库里的服务商标识。名称取自本机 `config.toml` 的 `model_providers`，没有名称时显示服务商标识。服务商名称不代表具体账号。
- 本地用量事件没有 Key ID。OpenAI 记录依据本机凭据修改时间、观察到的登录切换和手动校正的起点分段。无法还原首次识别前的切换、两次观察间的多次切换、并发账号、环境变量覆盖或其他程序用量。无法确认的记录列入「未归属」。命令行默认查询当前登录，`--key unknown`、`--key chatgpt` 和 `--key all` 分别查看未归属、ChatGPT 和全部记录。
- 先筛选时间区间和来源，再点击用量明细右上方的「历史归属」。可选择当前结果或一个会话自身，归入已有账号或新建本地别名。确认时只修改打开窗口前已显示的请求，后续新请求仍自动判断。重复指定时最后一次生效，可从「修改记录」逐次撤销。原日志、登录和服务商信息保持不变。
- 所有已收录的模型都按内置 OpenAI Standard 价格折算，包含第三方服务商及未归属记录。没有参考价的模型仍统计 Token。Excel 明细附服务商与归属依据。
- 支持写入 `token_usage_record` 的 Codex 日志。按响应 ID 摘要去重，忽略复制来的其他线程记录，推理包含在输出中。旧记录若只有 `token_count`，不纳入统计。会话类型根据本机 MVP Agent 绑定和 Codex 元数据识别。
- Windows 增量索引与设置保存在 `%LOCALAPPDATA%\CodexUsage`，macOS 保存在 `~/Library/Application Support/CodexUsage`。只保存统计字段、标识、别名、设置和扫描位置。索引会保留已读历史，删除源日志不会自动清除这份统计。清除索引也会丢失本地别名和切换记录。

请勿分享本地页面地址。导出的 Excel 和 JSON 含有会话标题、标识、服务商和账号别名，分享前请检查内容。

## 费用

参考 [OpenAI Standard 价格](https://developers.openai.com/api/docs/pricing?latest-pricing-expanded=true) 和 [缓存计价说明](https://developers.openai.com/api/docs/guides/prompt-caching)，单价见 `usage.py` 的 `RATES`。普通输入、缓存读、缓存写和输出分别计费。每次请求超过 272,000 输入 Token 时按长上下文价格计算。设置中可调整缓存写入时长和人民币折算汇率。默认 30 分钟和 6.7087，不自动获取汇率。

费用只供参考，未计价的模型单独提示。未包含套餐折扣、服务层级差异、额外工具费或税费。ChatGPT 记录显示 API 折算值，不代表真实扣费。

## 验证

```powershell
python -m unittest -v
```
