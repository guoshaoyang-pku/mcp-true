+++
id = "dot"
name = "Dot (ChatGPT)"
layer = "conversation"
summary = "ChatGPT Dot 共享主会话；经 mcp-true 网关网页 worker 逐轮投递。"
best_for = "个人事务与跨项目跟进"
requires = ["网页通道必须使用原生默认浏览器与已登录 profile、后台打开"]

[ops.new]
usage = "--request-id ID [--host m2|m5] < prompt     (省略 URL = 账号共享主会话)"
cmd = ["{python}", "{gateway_head}", "submit", "dot", "{request_id}", "--host", "{host=m2}", "--timeout", "{timeout=300}"]
stdin = true

[ops.send]
usage = "--to https://chatgpt.com/dots/<…> --request-id NEW_ID < prompt"
cmd = ["{python}", "{gateway_head}", "submit", "dot", "{request_id}", "--host", "{host=m2}", "--url", "{to}", "--timeout", "{timeout=300}"]
stdin = true

[ops.status]
usage = "--request-id ID [--wait 45]"
cmd = ["{python}", "{gateway_head}", "result", "{request_id}", "--wait", "{wait=45}"]
+++

## 接收方须知

- Dot 是对等方，不是强制路由中心。链接无效或跳到别的线程时先核对目标。
- Dot 回复里另开的子任务按实际返回的子任务链接验收；定时唤醒或子任务不等于已完成的回复。
- Dot 的对话与委派给 Work/Codex 的任务分别消耗各自额度。
- 共享网关规则见 `verdent.md`。

## 作为发起方

- 启用 RDC 的 Dot 可在目标主机上运行 `python3 ~/.agents/skills/mcp-true/scripts/a2a.py --from dot list` 进入同一套调用方式。
- Dot 自己没有被外部直接投递的官方会话 API；对外承诺回复路径时写明 `a2a send <agent> --to …`。
