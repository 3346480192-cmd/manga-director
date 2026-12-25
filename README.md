# Manga Director

面向 Codex 的漫画汉化总监 Skill。把长篇漫画分给几个独立执行器并行处理，统一跨段称谓、伏笔和画面风格，最后在本地生成离线阅读版与整话 ZIP。

[下载 Windows 迁移包](https://github.com/3346480192-cmd/manga-director/releases/latest) · [操作手册](manga-director/references/workflow.md) · [换机交接](Manga-Director-交接.md) · [汉化组员](https://github.com/3346480192-cmd/manga-scanlation)

## 使用示例

> Manga Director，汉化我指定的整话，按实际工作量分段，直接做到成图。

> Manga Director，三路并发，统一称谓，重点看段落交界和返修页。

> Manga Director，精校模式，由总监统译，组员按定稿制作。

| 模式 | 总监 | 组员 |
| --- | --- | --- |
| 并发（默认） | 通读原图，分配连续页段，协调跨段问题 | 共享提取期间先读原图并译写，材料就绪后核实并完成制作和自检 |
| 精校 | 全话统一翻译、润色，交定稿台本 | 核对原图，按稿嵌字、自检和返修 |

执行器数量按工作量决定。一条路可以处理多个场景。普通密度的 100 页漫画可分三路，分界尽量放在换场处。总监只传递各段需要的内容，不重复审批中间稿。

## 安装

1. 在 Windows 上完整解压迁移包，运行 `01-Install.cmd`。默认安装到当前用户的 `.codex/skills/manga-director`，设置了 `CODEX_HOME` 时优先使用该路径。
2. 运行 `02-Check.cmd`。安装器核对文件哈希，遇到不同版本会停止，保留现有文件。手动安装和自定义路径见 [README.txt](README.txt)。
3. 开启新的 Codex 会话，确认能识别 `manga-director`。处理真实漫画前另行配置组员和宿主的多代理能力。

总监工具使用 Python 3.10+ 和支持 WebP 的 Pillow。自动浏览器检查另需 Node.js、Playwright 与 Edge。安装脚本不下载依赖。Python 工具用本地合成页即可自测，多代理派活由宿主完成。OCR、修图、嵌字依赖独立的 [manga-scanlation](https://github.com/3346480192-cmd/manga-scanlation) 及其运行环境，本项目不打包组员、模型、字体或漫画。

## 任务处理

- **精简输出**　盘点、计划和进度默认显示摘要。用 `status --pages` 查询指定页，或用 `--full` 查看完整输出。
- **批量登记**　组员确认选版并完成自检后，`submit-dir` 按页码匹配最终成图。发现同页多版、缺页或跨段文件就停止。特殊命名可用 `submit` 指定。
- **独立验收**　默认逐页对照。时间紧时可以用 `review --focus` 优先检查分界、疑点、返修和换版。仅经过组员自检的页单独统计，换版必须重新验收。
- **本地合卷**　核对最终文件和页序，生成单文件 HTML、平铺 ZIP、发布记录与耗时统计。材料只在本地工具间传递，脚本不调用第三方翻译接口。
- **如实计时**　区分工具耗时、从盘点到合卷复验的总用时以及各路提供的实测值，避免把同时发生的工作加在一起。

[工作流程](manga-director/references/workflow.md) 提供完整命令与 JSON 示例。

## 开发与自测

在仓库根目录，使用已具备 Pillow 和 WebP 支持的 Python 运行以下命令。

```powershell
python -B -X utf8 manga-director/tests/test_director.py -v
python -B -X utf8 manga-director/scripts/director.py --help
```

测试只生成临时合成页。修改 Skill 文件后，请在制作迁移包前同步更新 `SHA256SUMS.txt` 与 `setup.py` 的清单摘要。请勿提交个人配置、密钥、工作目录或未获授权的作品。

## 许可

[MIT](LICENSE) · 仅适用于本仓库发布的代码与文档。请使用有权处理的素材。
