Manga Director ｜ Windows 迁移说明
v1.0.0 · a381506d（7 个总监文件的校验清单 SHA-256 前八位）

一、在目标电脑上安装

1. 把整个 ZIP 复制到有权限使用的本机目录，右键“全部解压”。
   不要直接在压缩包里双击，也不要只拿其中一个脚本。
2. 双击 01-Install.cmd，核对窗口显示的安装路径。
   默认安装到 %USERPROFILE%\.codex\skills\manga-director。
   如果已设置 CODEX_HOME，则安装到 %CODEX_HOME%\skills\manga-director。
   安装器只复制总监的 7 个文件，不修改系统配置，不下载依赖。
3. 双击 02-Check.cmd。看到 38 项测试通过，表示总监工具可运行。
   组员和浏览器环境会单独提示。测试只用合成页，不使用漫画或公司文件。
4. 重新打开 Codex，开启新会话，输入下面这句话确认识别。

   请读取本机 Manga Director，告诉我目前有哪些模式，并检查组员是否可用。
   只做检查，不派活、不处理漫画。

二、这份包里有什么

manga-director 文件夹包含 SKILL.md、操作说明、调度和合卷工具、
计时工具、浏览器检查脚本以及测试。全部是普通文件，无需原电脑的 Magpie 链接。
根目录的 setup.py、两个 CMD、SHA256SUMS.txt 和本说明只用于迁移。
换机时可先让 Codex 阅读 Manga-Director-交接.md。

这份包只迁移总监。完整汉化还需要目标电脑上的 manga-scanlation、
组员使用的本地引擎、模型、字体和可用的多代理环境。
总监测试通过不代表组员的 GPU、模型或字体已配置好。
没有携带账号、密钥、聊天记录、漫画、工程、运行日志或原设备配置。
请遵守公司对本地脚本、软件安装和素材处理的规定。

三、环境不允许运行脚本时

若允许手动安装 Skill，请将解压后的整个 manga-director 文件夹复制到
Codex 的 skills 文件夹里，确保路径是 skills\manga-director\SKILL.md。
不要复制整个解压目录，不要多嵌套一层。
如果使用 Magpie 统一管理，按该电脑的管理方式导入这个实体文件夹。
已有同名目录时先核对版本，不要合并覆盖。受策略限制时请联系 IT。

四、已有安装和自定义位置

同版本重复运行安装程序只做校验。检测到不同文件或已有旧版时会停下，
不会替换、删除或合并任何原有文件。原安装保留，按公司流程备份后再更新。
自定义 skills 目录时，可在解压目录打开终端，按实际路径执行以下示例。

  python -B -X utf8 setup.py install --skills-root "D:\Tools\skills"
  python -B -X utf8 setup.py check --skills-root "D:\Tools\skills"

参数指向 skills 父目录。安装到自定义位置不会改变 Codex 的搜索设置。
手动复制后仍可使用 check 验证。脚本如被禁用，请使用公司认可的方式。

五、运行环境

• 总监工具需要 Python 3.10 或更新版本及支持 WebP 的 Pillow。
  启动器先尝试 Codex 本地运行环境，再寻找系统 Python。
  自检会显示可用解释器的路径。若终端中的 python 指向别处，
  请让 Codex 使用自检显示的完整路径调用工具。
  缺少依赖时，请通过公司批准的软件源给同一解释器配置 Pillow。
• 自动浏览器核验用 Node.js、Playwright 和 Edge。
  常规自检只查找 Node.js 和 Playwright，不启动浏览器。
  条件允许时，在解压目录执行下面的命令，可额外测试 Edge 解码与首末页。
  
  python -B -X utf8 setup.py check --browser

  如未安装自动化工具，可用本机浏览器打开阅读版核对。
• 不包含 Python、Node.js、Pillow、Playwright 或浏览器安装程序。
  核验总监文件时使用 SHA256SUMS.txt。请从可信的原始 ZIP 安装。

六、使用示例

默认并发
  Manga Director，汉化这个文件夹里的整话，按工作量自行分段。
指定三路
  Manga Director，三路并发汉化，按剧情调整分界，直接做到成图。
精校
  Manga Director，精校模式，总监统译，组员按定稿嵌字。

总监只负责统筹，组员按目标机当前版本完成专业工作。
并发时不需逐段审批译稿。共享提取和原图译写可同时进行。
总监批量登记获选成图，区分实查和仅组员自检，合卷时生成耗时统计。
详细用法见 manga-director/references/workflow.md。
