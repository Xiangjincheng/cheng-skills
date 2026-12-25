# cheng-skills

一组可以单独安装的 [Codex Skills](skills/)。每个目录包含一份 `SKILL.md`，以及该技能需要的脚本、模板或操作指南。

## 技能目录

| Skill | 用途 | 使用条件 |
| --- | --- | --- |
| [browser-agent](skills/browser-agent/SKILL.md) | 在后台浏览网页、填写表单并核验结果，也可在授权后操作指定的 Chrome 标签页 | Linux、Google Chrome、Node.js 22+、npm、flock |
| [project-handoff](skills/project-handoff/SKILL.md) | 整理任务进度、关键决定和下一步，方便在新会话接续 | 自动提醒需要 Python 和 [Hook 配置](skills/project-handoff/hooks/codex-hooks.example.json) |
| [absolute-result-paths](skills/absolute-result-paths/SKILL.md) | 交付前核对文件是否存在，列出可复制的绝对路径 | 无额外依赖 |
| [experiment-hub](skills/experiment-hub/SKILL.md) | 根据实验清单登记结果，校验报告和预览入口 | 需另行配置本地 `ExperimentHub` 服务 |
| [markdown-image-upload](skills/markdown-image-upload/SKILL.md) | 将获准上传的 Markdown 正文配图发布到 Gitee，并更新图片引用 | 需自行提供兼容的 `typora-gitee-upload.py` 和图床授权 |
| [rebuild-vps-vpn](skills/rebuild-vps-vpn/SKILL.md) | 为自有 VPS 生成服务端和客户端配置，检查分流、流量限额与回退方案 | 依赖与适用环境见 [部署指南](skills/rebuild-vps-vpn/references/deploy.md) |

## 安装单个 Skill

以 `browser-agent` 为例。在 Linux 上执行以下命令，其他技能可替换 `name`。复制前先检查目标目录，避免覆盖本地修改。

~~~bash
git clone https://github.com/Xiangjincheng/cheng-skills.git
cd cheng-skills
name=browser-agent
dest="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$dest"
if [ -e "$dest/$name" ] || [ -L "$dest/$name" ]; then
  printf '目标已存在，跳过复制：%s\n' "$dest/$name"
else
  cp -R "skills/$name" "$dest/"
fi
~~~

重新打开 Codex 会话，用 `$技能名` 指定要使用的技能。安装其他技能时，请先阅读对应目录的依赖说明。外部服务、上传器和账号凭据需由使用者自行配置。

## 试用 Browser Agent

首次使用时，在安装目录中安装锁定版本的 Playwright CLI，并运行隔离自测。

~~~bash
cd "${CODEX_HOME:-$HOME/.codex}/skills/browser-agent"
bash scripts/browser.sh setup
node scripts/selftest.mjs
~~~

在 Codex 中试试下面的请求。

> 使用 $browser-agent 在后台打开 https://example.org/ ，读取页面主标题并关闭这个测试会话。

默认使用独立的浏览器配置。需要登录时可打开可见窗口，由本人完成验证。要操作已打开的 Chrome 页面，请明确指定目标标签页和允许的操作范围。详见 [浏览器操作手册](skills/browser-agent/references/commands.md)。

## 许可证

本仓库采用 [GNU GPL 第 3 版](LICENSE)（`GPL-3.0-only`）。外部依赖遵循各自的许可证。
