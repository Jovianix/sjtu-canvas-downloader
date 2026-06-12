# SJTU Canvas Downloader

SJTU Canvas Downloader 是一个用于从上海交通大学 Canvas 平台
`oc.sjtu.edu.cn` 下载课堂视频与字幕的本地脚本项目。

项目当前支持：

- 读取 Canvas API Key
- 列出用户可访问的课程
- 列出指定课程下的课堂视频节次
- 按节次选择下载内容
- 获取教室监控与屏幕录屏两个视频通道
- 获取转写字幕并保存为 `.srt`
- 生成 `aria2` 下载任务并调用 `aria2c`
- 为 Agent 提供稳定的 JSON CLI 接口

下载结果默认写入：

```text
videos/
```

视频与字幕会放在同一路径下，并使用同名 stem，例如：

```text
xxx.screen.mp4
xxx.screen.srt
xxx.classroom.mp4
xxx.classroom.srt
```

## 环境配置

### 安装 uv

本项目使用 `uv` 管理 Python 环境。请按照 uv 官方安装文档安装：

https://docs.astral.sh/uv/getting-started/installation/

安装完成后，在项目根目录同步依赖：

```bash
uv sync
```

`uv sync` 只会安装 Python 依赖，不会安装系统命令 `aria2c`。

### 安装 aria2

本项目使用 `aria2c` 执行实际视频下载。程序会先获取视频地址、保存字幕、
生成 `videos/download.txt`，然后调用 `aria2c` 读取这个任务文件。

如果只使用 `--no-aria2` 准备字幕和下载任务文件，可以暂时不安装 `aria2c`。
如果要让程序直接开始下载视频，必须安装 `aria2c`。

检查本机是否已经安装：

```bash
aria2c --version
```

macOS 使用 Homebrew：

```bash
brew install aria2
```

Ubuntu 使用 apt：

```bash
sudo apt update
sudo apt install aria2
```

### 配置 Canvas API Key

项目只从根目录 `.env` 文件读取 `CANVAS_API_KEY`。

先复制模板：

```bash
cp .env.example .env
```

然后编辑 `.env`：

```env
CANVAS_API_KEY="your-real-canvas-api-key"
```

> [!IMPORTANT]
>
> - 不要把真实 API Key 填进 `.env.example`
> - 不要把 `.env` 提交到 git
> - 当前 `.gitignore` 已经忽略 `.env`
> - 不要在聊天、日志、issue、PR 或文档中粘贴真实 API Key

`.env.example` 只应该保留占位符：

```env
CANVAS_API_KEY="replace-with-your-canvas-api-key"
```

## 运行方法

### 人工交互运行

面向普通用户，直接运行：

```bash
uv run main.py
```

程序会依次执行：

1. 检查 `CANVAS_API_KEY`
2. 列出课程
3. 让用户输入课程序号
4. 列出课程节次
5. 让用户输入节次范围
6. 选择视频通道
7. 选择字幕字段
8. 确认后下载

节次选择支持：

```text
all
S001
S001,S003
S003-S005
1,3-5
```

视频通道支持：

```text
both       同时下载教室监控和屏幕录屏
classroom 只下载教室监控
screen    只下载屏幕录屏
```

字幕字段默认是：

```text
res
```

如果不需要字幕，可以输入：

```text
none
```

### Agent / 脚本运行

Agent 不应该驱动 `main.py` 的交互输入，而应该使用 `src.cli`。

列出课程：

```bash
uv run python -m src.cli list-courses --json
```

列出指定课程的节次：

```bash
uv run python -m src.cli list-lectures --course-id COURSE_ID --json
```

下载指定节次：

```bash
uv run python -m src.cli download \
  --course-id COURSE_ID \
  --lectures S001,S003-S005 \
  --channel screen \
  --subtitle-lang res \
  --json
```

只生成字幕和 `videos/download.txt`，不启动 `aria2c`：

```bash
uv run python -m src.cli download \
  --course-id COURSE_ID \
  --lectures 1,3-5 \
  --channel both \
  --subtitle-lang res \
  --no-aria2 \
  --json
```

## Agent SKILL 配置

本仓库提供 [SKILL.md](SKILL.md)，用于告诉 Agent 如何安全调用 CLI 后端。

### Codex

在 Codex 中操作本仓库时，让 Agent 先阅读并遵循：

```text
SKILL.md
```

如果需要作为个人 Skill 复用，可以把本仓库或其中的 `SKILL.md` 放到你的
Codex skills 目录中，例如：

```bash
mkdir -p ~/.codex/skills/sjtu-canvas-downloader
cp SKILL.md ~/.codex/skills/sjtu-canvas-downloader/SKILL.md
```

使用时向 Codex 发出类似请求：

```text
使用 sjtu-canvas-downloader skill，列出课程并帮我选择要下载的课程视频。
```

Codex 应使用：

```bash
uv run python -m src.cli ...
```

不要让 Codex 自动化 `uv run main.py` 的交互过程。

### Claude Code

Claude Code 支持项目级 Skills。为了让 Agent 在当前仓库内找到代码和
`SKILL.md`，推荐只把 skill 安装到本项目目录，不要安装到全局
`~/.claude/skills`。

项目级路径：

```text
.claude/skills/sjtu-canvas-downloader/SKILL.md
```

不要复制一份独立文件，使用符号链接指向仓库根目录的 `SKILL.md`：

```bash
mkdir -p .claude/skills/sjtu-canvas-downloader
ln -s ../../../SKILL.md .claude/skills/sjtu-canvas-downloader/SKILL.md
```

这样后续只需要维护根目录 [SKILL.md](SKILL.md)，Claude Code 项目级 skill
会同步读取同一份内容。

使用时向 Claude Code 发出类似请求：

```text
使用 sjtu-canvas-downloader skill，列出课程并帮我选择要下载的课程视频。
```

Claude Code 应使用：

```bash
uv run python -m src.cli ...
```

不要让 Claude Code 自动化 `uv run main.py` 的交互过程。

## 使用示例

### 下载某课程全部节次

先查课程：

```bash
uv run python -m src.cli list-courses --json
```

假设目标课程 id 为 `12345`，下载全部节次：

```bash
uv run python -m src.cli download \
  --course-id 12345 \
  --lectures all \
  --channel both \
  --subtitle-lang res
```

### 只下载屏幕录屏

```bash
uv run python -m src.cli download \
  --course-id 12345 \
  --lectures S001-S004 \
  --channel screen \
  --subtitle-lang res
```

### 只准备 aria2 任务

```bash
uv run python -m src.cli download \
  --course-id 12345 \
  --lectures S001,S003 \
  --channel both \
  --subtitle-lang res \
  --no-aria2
```

生成的下载任务位于：

```text
videos/download.txt
```

该文件可能包含完整视频下载 URL，不要提交或公开。

## 注意事项

- 运行课程和节次查询会访问 `oc.sjtu.edu.cn` 和 `v.sjtu.edu.cn`
- `uv sync` 只安装 Python 依赖；实际视频下载依赖本机安装 `aria2c`
- 输出目录 `videos/` 已在 `.gitignore` 中忽略
- `.env`、下载 URL、session URL、token 都属于敏感信息
- 如果命令报错 `CANVAS_API_KEY is not set`，请检查 `.env` 是否位于项目根目录
