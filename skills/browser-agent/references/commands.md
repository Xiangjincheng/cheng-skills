# 操作手册

以下命令中的 B 是脚本绝对路径。切换模式前核对当前会话，stop 会关闭该独立窗口及其未保存内容。默认会话名为 default。命名会话使用小写字母开头，限 24 个小写字母、数字和短横线。

~~~bash
"$B" status --session=work
"$B" start --headed --session=work
"$B" run --session=work <<'JSON'
{"steps":[{"op":"goto","url":"https://example.org/"},{"op":"snap","at":{"role":"heading"}}]}
JSON
"$B" stop --session=work
"$B" start --session=work
~~~

可见窗口需要图形桌面。不要把个人 Chrome 配置复制到独立配置中。登录后同名会话可复用持久 Cookie 与本地存储。仅在内存中的会话可能随关闭失效。执行只读和写入批次均走标准输入，不在命令行传入敏感值。

## 批次与验证

示例是模拟表单。改为真实可信的站点及已观察的控件。origin 必须精确到协议、主机和非默认端口，不含末尾斜线、路径或查询串。只读探测跳转后先确认真实站点。不要将登录令牌放在 URL 中。

~~~bash
"$B" run --session=work <<'JSON'
{
  "origin":"https://example.org",
  "id":"draft-region-001",
  "timeout":10000,
  "steps":[
    {"op":"click","at":{"role":"button","name":"下一步"},"expect":{"label":"备注"}},
    {"op":"fill","at":{"label":"备注"},"value":"demo"},
    {"op":"select","at":{"label":"区域"},"value":"硅谷"},
    {"op":"check","at":{"label":"监控"},"checked":true},
    {"op":"click","at":{"role":"button","name":"保存草稿"},"expect":{"text":"已保存"}},
    {"op":"read","at":{"css":"#msg"}}
  ]
}
JSON
~~~

- 每批 1 至 30 步，timeout 是单次等待的毫秒数，默认 8000，可设 250 至 45000。一次 CLI 调用上限 150 秒。长流程按结果拆分，避免批次中跨域或跨标签。
- at 只选一种定位方式。可用 `{"role":"button","name":"保存"}`、`{"label":"地区"}`、`{"text":"详情"}`、`{"placeholder":"搜索"}`、`{"testId":"save"}` 或 `{"css":"main article"}`。嵌入页面使用 `{"frame":"iframe#editor","label":"标题"}`。匹配不唯一会失败，应收窄范围。网页重绘时由 Playwright 重新定位和等待。
- goto 打开 http/https 网址，可加 expect。wait 只检查 expect。expect 可为任一定位对象，默认等待可见，加 hidden 为 true 等待隐藏，或只传 `{"url":"https://example.org/done"}` 检查完整地址。点击前后条件必须有变化，若提示本来就存在则另选证据。若出现新窗口，先在可见模式检查，不能把旧页的点击当成新窗口已完成。
- snap 可以省略 at，默认深度 5、上限 1800 字符。read 读取指定元素可见文字，默认 1000 字符。用 limit 缩小到需要的范围，最大 5000。每批至多四次文本观察和一次 shot。shot 返回私有目录中的 PNG 路径，默认遮挡常见表单框，无法保证覆盖所有敏感内容，交付前自行检查。
- fill 用于普通输入框，select 用于原生下拉框的可见选项名，check 用于复选框。自定义下拉框使用两次各带 expect 的 click。每一步都会核验结果。写操作 id 最长 80 字符，可用字母、数字、下划线和短横线，首字符用字母或数字。不要在 id 写入个人信息。
- 识别到高影响按钮时返回 confirmation_required。无论是否触发关键词检测，都必须先核实授权。已获明确批准的动作单独成批，只保留一个 click 或 check，设置 `"sensitive":true` 和 `"approvedLabel":"经核对的精确按钮文字"`。不清楚对象或后果时交由用户确认。词表只能辅助，无法覆盖所有语言与控件。

## 授权接管

仅在有授权时调用 `"$B" tabs`，返回标签 ID、站点、截短标题，不向用户复述无关标签信息。Linux 默认读取当前用户的 Google Chrome DevToolsActivePort，非标准目录以 `--port-file=/绝对路径/DevToolsActivePort` 显式指定，tabs 和 run 两处均须带上。只连接本机回环地址。不要自动打开调试端口，不扫端口。Chrome 可能要求本人允许调试，连接等待上限 45 秒。接管会在每批结束时断开，浏览器仍保持打开。合并步骤可减少授权次数。

~~~bash
"$B" run --target="$TARGET" <<'JSON'
{"origin":"https://example.org","steps":[{"op":"snap","at":{"role":"main"},"limit":900}]}
JSON
~~~

TARGET 必须是刚刚确认过的完整 ID。接管模式不能使用 goto 或 resume。站点不符、标签已关闭、调试未授权时立即停下核对。接管可能影响前台标签，要求完全后台时用独立会话。

## 恢复

独立会话空闲约一小时后会自动退出。以 goto 开头的批次在明确未启动时可重新打开浏览器。只读批次可额外指定 `{"origin":"https://example.org","resume":"https://example.org/","steps":[{"op":"snap"}]}`，关闭后重新打开这个已知安全的同源地址。restored 表示本批曾启动浏览器，无法还原未保存表单。不要用会产生副作用的 URL 作为恢复页。

- timeout 或 ambiguous_locator 时重新获取小范围快照，核对按钮是否被遮挡、是否有重名及 iframe，按现场修正定位。
- session_closed_reopen_at_known_url 时先从安全入口重新打开，只读核实进度。浏览器崩溃或网络中断后同样处理。
- duplicate_id_check_previous_result、uncertain、CLI 报错时查状态和实际业务结果。journal 只记操作状态、步号和时间。记录按会话隔离，不能代替站点自身的幂等保障。不要自动重放可能已成功的操作。
- last-error.json 只存最近一次执行失败摘要。需要截图时另行指定 shot，避免错误页自动落盘。私有目录可能还有浏览器和 CLI 生成的文件，禁止加入 Git。

## 验证安装

在技能目录运行 `node scripts/selftest.mjs`。它会在新临时目录安装锁定依赖，启动只绑定本机的模拟网页和测试浏览器，检查动态表单、嵌入页面、局部快照、截图权限、敏感按钮提示、重复提交拦截、会话恢复以及独立 CDP 连接。结束时关闭测试进程并清理临时目录。此测试不访问日常 Chrome 的调试端点。带界面登录另需在图形桌面验收。

上游说明见 [Playwright CLI](https://github.com/microsoft/playwright-cli)、[自动等待](https://playwright.dev/docs/actionability) 和 [浏览器连接](https://playwright.dev/docs/api/class-browsertype#browser-type-connect-over-cdp)。
