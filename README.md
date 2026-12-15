# gemini-app-cli

用命令行和 Mac 上的 **Gemini 桌面应用**对话：把消息发进去（支持「任务模式」），再把它的回答取回来。

不调 Google API、不需要额外登录、不依赖任何未公开协议 —— 走的是 macOS 的无障碍（Accessibility）接口，
也就是读屏软件用的那套东西。所以它操作的就是你电脑上那个真实的 Gemini 客户端：同样的账号、同样的模型、
同样的 MCP 工具与任务执行能力。

```
$ gcli ask "把 reports/ 里的三个 docx 合并成一份，并生成目录"
（Gemini 应用里开始跑任务，终端等到结束，把结果打出来）
```

## 特性

- **任务模式 / 对话模式**：`--mode task` 或 `--mode ask`
- **工作文件夹**：`--folder PATH`，任务模式下手把手指定 Gemini 能读写的目录
- **后台运行**：普通对话可在后台收发。首次选择工作文件夹时可能会切到 Gemini 前台
- **读回答**：纯文本输出，或 `--json` 给脚本用
- **流式输出**：`--stream` 边生成边打印
- **多轮**：`--current` 接着当前对话聊，`--chat "标题"` 切到指定对话
- **自动回答权限卡**：`--auto-approve` 在 Gemini 弹出工具授权卡时自动点「始终允许」
- 其它：`read` / `chats` / `new` / `open` / `mode` / `wait` / `status` / `doctor`

## 需要什么

- macOS 15+，已经安装并登录 **Gemini** 应用（`/Applications/Gemini.app`）
- Python 3.9+（用系统自带的就行，**没有任何第三方依赖**）

## 安装

```bash
git clone git@github.com:Soldier233/gemini-app-cli.git
cd gemini-app-cli
./gcli doctor          # 先看看环境和权限
```

三种用法，任选一种：

```bash
# 1) 不安装，直接跑
./gcli ask "用一句话解释量子纠缠"

# 2) 加进 PATH（推荐）：软链到已经在 PATH 里的目录
ln -s "$PWD/gcli" ~/.local/bin/gcli     # 或者 /usr/local/bin/gcli
gcli ask "用一句话解释量子纠缠"

# 3) 用 pipx（会生成 gcli 命令）
pipx install .
```

升级就是 `git pull` —— 没有依赖、没有构建步骤，改完立刻生效。

## 第一次使用：给无障碍权限

本工具需要「辅助功能」权限才能读取和控制 Gemini 窗口。授权给 **运行这条命令的程序**：

- 在终端里跑 → 授权你的终端（Terminal / iTerm / VS Code ...）
- 在别的 App 里跑 → 授权那个 App

```bash
./gcli doctor --request     # 弹出系统授权提示
```

然后到 *系统设置 → 隐私与安全性 → 辅助功能*，把对应的 App 打开开关，再：

```bash
./gcli doctor               # 应该看到 accessibility permission: True
```

## 用法

下面用 `./gcli` 举例；如果你按上面的方式装过，直接写 `gcli` 也一样。

```bash
./gcli ask "用一句话解释量子纠缠"                 # 新开一个对话，默认沿用上次的模式
./gcli ask --mode task "把 docs/ 整理成索引"      # 任务模式
./gcli ask --mode ask  "写一个快排"               # 对话模式
./gcli ask --current "继续"                      # 接在当前对话后面
./gcli ask --chat "项目周报" "再精简 10%"          # 指定对话
./gcli ask --stream "讲讲 TCP 拥塞控制"           # 边生成边输出
./gcli ask --folder ~/Desktop "把桌面上的报告合并一下"  # 指定工作文件夹
./gcli ask --auto-approve --mode task "用 run_shell 执行 ls"  # 自动点「始终允许」
./gcli ask --json "列出三个 Python Web 框架"       # 给脚本用
./gcli "直接给一句话"                             # 等价于 gcli ask
```

其它命令：

```bash
./gcli status            # 应用状态：进程、模式、模型、是否正在生成
./gcli read              # 打印当前对话的内容
./gcli read -n 2         # 只看最后 2 条
./gcli chats -n 20       # 侧边栏最近的对话
./gcli open "某个标题"    # 打开某个对话
./gcli new               # 新建对话
./gcli mode              # 看当前模式
./gcli mode task         # 切模式（只对新建的空对话有效，见下）
./gcli folders           # 列出当前能直接指定的文件夹
./gcli wait              # 等当前这一轮跑完并打印结果
./gcli ask --force "..."  # 上一轮还没结束时强制发送（会打断它）
./gcli doctor --tree     # 打印无障碍树，排查问题用
```

退出码：`0` 成功，`1` 超时，`2` 环境问题（没授权 / 应用没开）。

## 作为 Skill 使用（DeepSeek Harness）

仓库里带了一个 DSH skill（`skills/gemini-app-cli/SKILL.md`），装上之后 Agent 会自己知道怎么用它：

```bash
./gcli skill install     # 软链到 ~/.dsh/skills/gemini-app-cli
./gcli skill status      # 看装没装
./gcli skill uninstall   # 卸载
```

装完在 DeepSeek Harness 里新开一个会话，技能目录里就会出现 `gemini-app-cli`，你直接说
「让 Gemini 帮我…」它就会走这个工具。软链指向仓库，改 `SKILL.md` 立刻生效。

## 关于「任务模式」

Gemini 的输入框支持两种模式：

| 模式 | 界面上的名字 | 行为 |
| --- | --- | --- |
| `task` | 任务 | 交给 Gemini 当任务去做，可以调工具、跑 MCP、后台执行 |
| `ask`  | 对话 | 普通问答，回答直接出现在对话里 |

模式选择按钮**只在全新对话里出现**；对话一旦开始，模式就固定了。所以：

- 想换模式 → 加 `--mode task` / `--mode ask`（会自动新建对话再发）
- 在已有对话里 `--mode` 不生效，这是应用本身的设计

任务模式下较长的任务可能会转成后台任务，这时 `gcli` 会一直等到这一轮结束再返回（`--timeout` 控制上限，
默认 600 秒，`0` 表示一直等）。

等待时请展开侧边栏并保持原会话打开。如果 10 秒内无法识别选中的会话，或等待期间会话标识变化或消失，
`gcli` 会停止等待并返回退出码 2。任务本身不会被取消。切回原会话后运行 `./gcli wait` 即可取回答复，
无需重发任务。

## 工作文件夹

Gemini 的任务模式可以让它在你指定的一个目录里干活（读文件、跑命令、写结果）。界面上是输入框旁边的
**「文件夹」**按钮，挂上之后输入框里会出现一个目录小卡片，旁边有「移除」。

命令行里：

```bash
./gcli folders                                  # 看看现在有哪些可选
./gcli ask --mode task --folder ~/Documents/报告 "把 reports 里的 docx 合并"
./gcli ask --mode task --folder ~/code/my-project "整理一下这个仓库"
```

它是怎么选的：

1. 先在 Gemini 的「文件夹」菜单里匹配完整路径。已有的目录卡片只能显示名称，同名目录也需要重新核对
2. 没有的话会打开系统文件夹选择器。附在主窗口上的选择器用「前往文件夹」定位目录，核对选中的完整路径后再确认；
   独立窗口型选择器则直接滚动列表，把目标从几十行之外滚进可视区域再选中。选取期间请保持 Gemini 在前台
3. 首次访问时，工具只会在授权提示中找到匹配的完整路径后点「允许」

如果选择器打开在别的目录（不是目标所在的父目录），可以先在 Gemini 中选一次目录，再用 `--folder` 复用。

## 工具权限卡

任务模式下第一次调用某个工具（本地 MCP、shell、python 等）时，Gemini 会在对话里插一张授权卡：
「要允许 Gemini 使用“…”吗？」并带「不允许 / 允许一次 / 始终允许」三个按钮。卡片在等回答时这一轮会停在
「正在等待输入」，`gcli` 不会替你作答。

```bash
./gcli ask --auto-approve --mode task "用 Gemini Shell 的 run_shell 执行 ls"
./gcli wait --auto-approve
```

`--auto-approve` 会在轮询时检测这张卡并点「始终允许」（中文 / English 界面都识别；找不到配对按钮就不点）。
「始终允许」是账号/设备级的，同一个工具点过一次以后不再弹卡。

## 它是怎么工作的

1. 通过 PID 找到 Gemini 进程，拿 `AXUIElementCreateApplication` 的根节点
2. 定位输入框（`AXTextArea`），直接把文本写进 `AXValue` —— **不模拟键盘**，所以不会打断你手头的事
3. 按 `send_button`（同样是无障碍的 `AXPress`，不需要窗口在前台）
4. 根据 `stop_button` 的状态判断是否还在生成。读取回答时跳过任务备份提示，过滤回答下方文件卡片的名称和时间
5. 文本停止变化一小会儿 → 判定结束，返回

每一步都设了消息超时，应用卡住时命令会报错而不是一直挂着。

## 已知限制

- 只支持 **单个窗口**（Gemini 桌面端本来就是单窗口），操作的是当前会话
- 侧边栏对话很多时（几百个），列出对话和检查当前会话可能较慢
- 特别长的回答如果被列表虚拟化，滚动区外的内容读不到；目前读到什么返回什么
- 工作文件夹受 macOS 授权限制：全新目录第一次要在授权提示里放行（工具会自动点「允许」），授权提示若被系统拿走则仍需手动确认
- 用户自己发的那一条在无障碍树里只有截断的标题，所以 `read` 里你的问题可能不全，回答是完整的
- 应用必须装在这个路径：`/Applications/Gemini.app`（可以改 `geminicli/gemini.py` 里的常量）

## 隐私

- 工具只读写 Gemini 窗口里的内容，**不联网、不上报、不落盘**
- 仓库里没有任何账号信息、令牌或对话记录；`chats` / `read` 只在终端里显示
- 输出的内容可能包含你的对话，转发/截图/提 issue 时自己注意

## 开发

```
gcli                 启动脚本
geminicli/ax.py      ctypes 封装的 Accessibility / CGEvent
geminicli/gemini.py  Gemini 应用驱动（定位元素、发消息、读回答、挂文件夹）
geminicli/cli.py     命令行入口
skills/gemini-app-cli/SKILL.md   DSH skill（`gcli skill install` 安装）
tools/axdump.py      打印无障碍树，调试用
```

调试时先看 `./gcli doctor --tree --depth 8`，界面上元素的 `AXIdentifier` 基本都能对上。
