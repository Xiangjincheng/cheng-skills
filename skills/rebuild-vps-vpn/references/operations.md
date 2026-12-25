# 验收与排障

优先在不切换系统默认路由的情况下验收。旧机服务名以现场为准，下文使用新模板名。日志仅在本机查看，汇报隐去密钥、客户端地址、完整域名清单和账号信息。

## 服务端只读检查

~~~bash
systemctl is-active ssh pvn@main wg-quick@wg0 pvn-meter.timer
systemctl list-timers pvn-meter.timer --all
systemctl show pvn-meter.service -p Result -p ExecMainStatus
ss -lnut
wg show wg0 latest-handshakes | awk '{print "last handshake epoch", $2}'
wg show wg0 transfer | awk '{print "rx", $2, "tx", $3}'
sysctl net.ipv4.ip_forward net.core.rmem_max net.core.wmem_max net.ipv4.tcp_congestion_control
iptables -t nat -S POSTROUTING
iptables -S FORWARD
nft list tables
cat /var/lib/pvn/usage.json
openssl x509 -in /etc/pvn/main/server.pem -noout -enddate -fingerprint -sha256
sshd -T -C user=pvn-proxy,host=localhost,addr=127.0.0.1 | grep -E '^(maxsessions|allowtcpforwarding|disableforwarding|authorizedkeysfile) '
sshd -T -C user=pvn-meter,host=localhost,addr=127.0.0.1 | grep -E '^(forcecommand|disableforwarding) '
~~~

- 主服务应持续运行。计量服务是 oneshot，每次正常结束后可处于 inactive，timer 应 active，JSON 的 updated 应持续前进。SSH 代理应为 maxsessions 0、仅 local 转发。计量用户应禁用转发并强制只读命令。再从另一终端实测管理密钥仍能登录。
- 开启访客时检查 `systemctl is-active pvn@guest` 和 `nft list table inet pvn_guest`。确认 guest 的用户过滤规则存在，公网域名解析和 HTTPS 正常。先用自有无敏感数据的临时监听做负例，不要请求云元数据。若防火墙刷新导致隔离表消失，先停访客再修复并复验。访客 DNS 依赖 1.1.1.1:853。
- HY2 的 QUIC 和内核 TCP 拥塞控制分开处理。默认不填写固定 up/down，不进行端口跳跃。依据 [HY2 服务端配置](https://v2.hysteria.network/docs/advanced/Full-Server-Config/) 和 [客户端配置](https://v2.hysteria.network/docs/advanced/Full-Client-Config/) 逐项验证。先检查丢包、时延、CPU、内存和 UDP 缓冲警告，再决定是否改动。

## 最小验收矩阵

本地用实际混合端口。不要把包含内网信息、登录态或令牌的请求交给第三方测速工具。

~~~bash
P=http://127.0.0.1:7890
curl -qfsS --proxy "$P" --noproxy '' --max-time 15 https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(ip|loc|http)='
for url in https://github.com/ https://chatgpt.com/robots.txt https://www.baidu.com/; do
  curl -qsS --proxy "$P" --noproxy '' --max-time 18 -o /dev/null \
    -w 'code=%{http_code} connect=%{time_connect} tls=%{time_appconnect} first=%{time_starttransfer} total=%{time_total}\n' "$url"
done
~~~

| 验收 | 成功证据 |
| --- | --- |
| 三条通道 | 依次手选 QUIC、TCP、WG，对各通道新建连接。日志命中预期节点，trace 出口与本机 VPS 相符，WG 有新握手和双向字节 |
| AI 与浏览器 | 普通组和 AI 组分别命中。用已登录页面观察列表或对话请求的首字节和总耗时。robots.txt 只验证公共入口，403 或挑战页单独记录 |
| 国内与内网 | 国内常用网站、实际内网域名和内网 IP 可用，规则命中 DIRECT。工作 VPN 公网端点走物理网卡，内网地址仍走工作隧道 |
| 降级 | 在私有测试副本把首选节点端口临时改成已确认未监听的端口，等待健康检查，实测新请求使用下一条路径。恢复副本或切回原配置，确认自动组恢复。不要停现网服务制造故障 |
| 手机及访客 | 手机分 Wi-Fi、蜂窝两次检查。访客只收到访客文件，验证其入口和隔离。未接触到实际设备时明确标作待测 |
| 用量 | 请求前后至少跨一个采样周期，确认计数增加、仪表盘和订阅头可读。只在隔离环境模拟触顶，不能在现网压低限额测试 |

每组至少三次，记录时段、运营商、代理组、HTTP 状态和中位耗时。经本地代理时 connect 主要反映本机连接。测速网页高吞吐和交互页面低延迟需分开比较，先看规则和出口，防止把 DIRECT 结果误作 VPN 成绩。端口都在同一主机，不能覆盖整机或跨境线路中断。

## 按现象定位

- **手机晚上开关已开，Wi-Fi 和蜂窝都打不开**。同步确认时间和时区，在同一时刻用电脑分测 HY2、WG、SSH。先查限额、主机和证书有效期，再查 `journalctl -u pvn@main --since '20 min ago'` 是否收到新握手。不要公开原始日志。无握手查手机实际选中的节点、UDP 端口、云防火墙和网络。握手后失败查认证、pin、规则和 DNS。手机先暂时用全局代理测试一个公开 HTTPS 请求，再还原规则。两条 UDP 都失败且 SSH 正常时保留桌面 TCP 回退，手机 WG 同样依赖 UDP。不要据此认定是家庭路由器或带宽问题。
- **国内或内网慢**。确认系统代理忽略项、TUN、fake-ip 和工作 VPN 端点。`ip route get "$WORK_ENDPOINT"` 应走真实上联网卡。`resolvectl query "$LAN_NAME"` 应返回真实内网答案。用 `curl -q --noproxy '*' --interface "$IFACE" --resolve "$NAME:443:$REAL_IP" --max-time 10 "https://$NAME/"` 隔离 DNS 与路由影响，仅用于本人获准访问的服务，不跳过 TLS。检查有线和 Wi-Fi 是否同网段同时在线、metric 与源地址是否合理。必要时只在当前连接临时加端点 /32 路由，提前记录网关和撤销命令，不要改默认路由或清空全部规则。
- **仅大页面卡顿**。分别对比冷热缓存、首次握手和流式请求，检查浏览器是否尝试 UDP/HTTP3。检查 WG 的 MTU，只有出现大包问题时再单独测试 1380 到 1320，记录并还原无效改动。不要因为一次失败购买中转。
- **触顶或卡片过期**。网卡 tx_bytes 包含系统、管理、本人、手机、访客和重传。计量器按 UTC 月初（北京时间 08:00）重置，跨月采样增量归入新月，重启按新计数重新累加。触顶后 pvn_quota 限制代理进程、UDP 入口和 WG 转发，保留管理通道。计量进程停摆、网卡变更、计数归零、重启空窗和采样间隔都可能造成偏差。它不能代替云厂商账单或保证绝不超费。要改限额时先核算，再将新值按整数**字节**原子写入 /etc/pvn/limit-bytes，启动 pvn-meter.service 并检查 JSON 和表状态，不手动清零。

## 维护与回退

1. **切换失败**。先在客户端选回旧配置和旧组，恢复原系统代理、DNS、TUN 与临时路由。仅在本次新装时禁用 `systemctl --user disable --now pvn-usage.service`，保留旧读数和密钥。打不开新管理连接时保持原会话，使用云控制台。
2. **撤销访客**。只停 `systemctl disable --now pvn@guest` 并关闭对应云防火墙和 UFW 的 UDP 8443。轮换时只更新该角色的证书、密码和客户端指纹。勿发送个人配置替代。访问者持有的旧文件无法靠删除本地副本撤销。
3. **更新证书或恢复单个角色**。提前用 `openssl x509 -checkend 2592000 -noout -in /etc/pvn/main/server.pem` 检查未来 30 天。生成器证书有效期 825 天。在私有临时目录生成同参数的新材料，核对新证书和 SHA-256 DER 摘要。只替换需要更新的角色目录及其关联客户端字段，保留目录属组和权限。更新桌面普通、AI 两个 HY2 节点以及手机 URI 和二维码。仅重启对应 pvn@ 实例，验证后销毁过期副本。更换公网 IP 或 SSH 主机密钥须重新通过可信渠道核对并同步所有引用。
4. **新机安装部分失败**。先核对实际创建的项。只停本次创建的 pvn@main、pvn@guest、wg-quick@wg0 与 pvn-meter.timer，确认 WG PostDown 撤销本机添加的规则。对比 /etc/pvn/sshd.before 和当前 sshd_config，只移除本次追加的 Include，执行 `sshd -t && systemctl reload ssh`，全新 SSH 登录通过后才退出原会话。不得覆盖他人后续修改。
5. **清理范围**。先让新增代理账户失去访问权限，确认没有残余会话后再按用户授权移除这些账户、专有单元、文件和专有表 pvn_guest、pvn_quota。按 /etc/pvn/sysctl.before 逐项恢复仍由本次任务控制的值，移除本次新增的 90-pvn.conf，执行 systemctl daemon-reload。只撤销本次新增的 UDP 放行，不关闭 SSH，不重置 UFW，不清空 nftables，不自动销毁实例。确认旧业务、其他 VPN、路由及账单状态。
