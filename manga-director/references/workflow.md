# 总监工具与交接

[director.py](../scripts/director.py) 使用 Python 3.10+ 和支持 WebP 的 Pillow。总监决定路数、选分界并实际派活，工具只生成清单、核对成品和合卷。PowerShell 中 `$director` 是本 Skill 目录，`$src` 是只含本话源图的目录，`$job` 是输入树、Skill 和引擎外的新任务目录。使用绝对路径和 UTF-8 JSON。逐条检查退出码。

盘点、计划、登记、状态和验图命令默认只输出摘要。需要原有逐页输出时追加 `--full`。不要把整份清单或验收 JSON 贴进会话。

## 盘点和分段

```powershell
$tool = Join-Path $director 'scripts\director.py'
python -B -X utf8 $tool init $job $src
```

核对 `inventory.json`。页码取源文件名去掉扩展名，保留前导零。ZIP 先解到独立目录。同名或杂图在独立输入副本中处理，不改源。

总监按实际工作量写 `$job/spec.json`。以下示例共 100 页，001 是保留页，其余正文经通读后适合三路。每项代表一名执行器的连续工作范围，`through` 是该段最后一张正文页，包含该页。工具按读序展开为 002–034、035–067、068–100。

```json
{
  "mode": "parallel",
  "preserve": ["001"],
  "context": "两位主角是同学。012 和 086 用同一句引文。",
  "segments": [
    {"through": "034", "context": "校内、车站两场。012 的引文见全话说明。"},
    {"through": "067", "context": "次日开始。058 改用名字称呼。"},
    {"through": "100", "context": "沿用 058 的称呼。086 回应 012。"}
  ]
}
```

默认 parallel。精校填 editorial。`lead` 指定负责统一提取的现有执行器，默认第一路。可附 `materials` 转达主组员的共享材料位置。特殊读序用完整 `order` 数组，包含保留页。也可用每段的 `pages` 数组显式列出全部正文页码。全话保留时 segments 为空数组。

```powershell
python -B -X utf8 $tool plan $job (Join-Path $job 'spec.json')
```

核对 `dispatch/plan.json` 和每路 `dispatch/scene-xx/task.json`。目录编号对应执行器，每路可以包含多场戏。锁定后不改清单。每路只写自己负责的页，选版放在其 output 下，文件名、子目录和组员内部流程自定。清单不能代替权限隔离。

分段后同时派活。主组员负责一次共享提取并处理自己的段。其他路复用其结果，材料未到时先做不依赖提取的工作。并发示例。

> 调用当前 manga-scanlation，按本段原图先译写和润色。统一提取就绪后核对文字归属与漏字，再修图嵌字、自检。跨段疑点单独报回，其他页继续做。交回最终选版、自检范围、已返修页和未解决问题。如有实测阶段耗时可一并告诉我。

精校时总监在共享提取期间统译，组员按定稿台本核实、嵌字和自检。不要让组员为总监生成专用 JSON。

## 登记交回结果

### 优先批量登记

已明确该路的获选成图且取得自检结论，才用 `--checked`。指定该路 output 内的专用平铺子目录。图片主文件名匹配源页码，扩展名可不同。工具核验图片、原图与文件哈希，按任务读序生成记录。缺图、重名多版、越界页、子目录或损坏图片会拒绝整批。不要扫描组员的内部工程，也不要按修改日期选版。

例如第一路确认 `最终版` 下 002 至 034 已自检，014、026 已修但轮数未知。只需在 `$job/issues.json` 记另外的例外。无例外可省略 `--exceptions`。

```json
{
  "012": {"risk": "与 086 对照引文"},
  "032": {"stage": "needs_review", "note": "右下发丝旁有残影"}
}
```

```powershell
python -B -X utf8 $tool submit-dir $job scene-01 最终版 --checked --repaired 014 026 --exceptions (Join-Path $job 'issues.json')
python -B -X utf8 $tool status $job
python -B -X utf8 $tool status $job --pages 014 032
```

不传 `--pages` 时要求该路首次完整交回。分批或换版明确列 `--pages 014 026`，只登记选中的页。其余同路图片可以留在目录，例外和返修列表只写本批。遇到歧义先向组员核实。自检未通过的页须标清，失败页用下面的显式登记。

### 手动指定选版

任意文件名、混合版本或失败页用 `submit`。以下是替代前述批量命令的示例，若第一路只交回两页，可先写 `$job/a.json`。

```json
[
  {"page": "002", "stage": "ready", "file": "成品/本次采用.png"},
  {"page": "003", "stage": "needs_review", "file": "返修/选版.webp", "note": "右下衣褶旁有浅灰残笔", "clean": "对照/底图.png"}
]
```

- 每行填 page 和 stage。自检通过填 ready，有可读选版但问题未解决填 needs_review，失败填 failed。后两种要有 note，失败页无需 file。未自检的正文暂不登记。
- file 指向该路 output 下的选版。普通说明写 note，需总监查看的原因用 risk，未解决必须用 needs_review 加 note。可选 rounds 为实际返修次数，已知修过但不知轮数写 `repaired: true`。均未知就省略，不算首轮通过。可选 work、clean 是工作图和净底。可选 attachments 是其他证据路径数组。参考材料可放在任务区内其他位置。相对路径从该路 output 计算。工具只记附件哈希，不解释内部格式。
- 每路可分批登记，提交记录只追加。变更时仅重交受影响页。status 可查等待、失败、选版变化或交回状态，无需频繁轮询。

```powershell
python -B -X utf8 $tool submit $job scene-01 (Join-Path $job 'a.json')
python -B -X utf8 $tool review $job review-a --pages 002 003
```

## 边做边验

默认 review 给本批每页生成对照图。从左到右为源图、可选工作图、可选净底、成图。疑点回原尺寸看。每批用新目录，`--pages` 省略时覆盖整话。

若逐页复看会明显拖延交付，只给剩余页加 `--focus`。它自动保留各路首尾正文页、待复核、明确风险、已知返修及重新交回的页供总监检查。普通说明如“自检通过”不会单独触发。旧备注含残笔、返修等明确线索也会提示。轮数未知时结合组员反馈和风险判断，不能把未知填成零。把已知跨段回扣或其他疑点页码跟在参数后，可不加额外页。以下假设上例 002、003 已验，其余已全部交回。

```powershell
$remaining = (Get-Content -LiteralPath (Join-Path $job 'dispatch/plan.json') -Raw -Encoding UTF8 | ConvertFrom-Json).pages.page | Where-Object { $_ -notin '002','003' }
python -B -X utf8 $tool review $job review-b --pages $remaining --focus 012 086
```

按本批 `inspect.json` 列出的全部页码实际对图（命令行较长列表会截短），只填写各目录 `decisions.json` 的 verdict 与 issue。总监目检通过填 accepted，保留页填 preserved，待复核填 needs_review 并写清页格、严重度和影响。组员标记未解决的不得直接升为通过。重点检查时，普通自检通过页已标 worker_checked，保留页已核原字节。要补看仅自检的页，清空旧表该页 verdict，再用 `review --pages` 单独生成对照，不直接改为通过。

换版时将旧表对应页 verdict 留空，重新 submit 后只 review 变更页。所有验收表合起来每页恰有一个有效结论。文件或选版变化时旧验收失效。

## 合卷与复验

```powershell
python -B -X utf8 $tool publish $job 交付 --reviews review-a review-b
node (Join-Path $director 'scripts\browser-check.cjs') (Join-Path $job '交付')
```

publish 写全新目录并自动回读，核对全部获选文件、平铺 ZIP 原字节和顺序、阅读版解码像素、编码哈希及发布记录。需独立复查时用相同参数将 publish 换为 verify。失败目录不交付，恢复后换新目录。报告分别记录组员交回状态、总监结论、仅自检页及待复核问题。返修次数未知时不推断首轮通过。

[browser-check.cjs](../scripts/browser-check.cjs) 用 Node、Playwright 和 Edge 离线逐页解码并检查首末导航，可追加 Chromium 可执行文件路径。环境缺失时用本地浏览器等价核验。另记浏览器结果与遗留影响，不改机器生成的发布记录。

## 耗时统计

命令自动把成功的盘点、分工、登记、生成预览与发布步骤写到任务目录 `timing.jsonl`。发布时在交付目录生成 `耗时统计.json`。单位为秒。wall_seconds 从 init 启动计到 publish 完成回读，包含等待，不含随后浏览器检查。每路 plan_to_last_registration 表示分工完成到该路最后登记的时间间隔。工具生成预览的耗时不等于人工验图时间。

已有实测值时，在上面的 publish 命令**同一次**追加 `--durations 路径`，提供如下格式的 JSON。数字仅为示例，省略未测的字段和路次。director 可列 prepare、translate 和 review，分别表示总监准备、统译和额外验收。各路可列提取、译写、修图嵌字、自检及独立测得的总耗时。各项可重叠，禁止累加推算整话耗时。

```json
{
  "director": {"prepare": 81, "review": 45},
  "scene-01": {"extract": 91, "translate": 280, "letter": 316, "self_check": 70, "total": 690},
  "scene-02": {"translate": 339}
}
```

已有旧任务缺开始时间时，统计保留空值。不要为了补数据重跑汉化。
