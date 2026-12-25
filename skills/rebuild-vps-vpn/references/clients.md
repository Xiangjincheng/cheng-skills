# 终端与流量

`$OUT` 指本次已核验的部署输出目录。旧节点接入先确认真实服务名、端口、指纹和可用文件。不要拿新建的随机密钥连接旧服务器。

## Linux 桌面

1. 仅安装用户指定的客户端。原桌面是 Clash Party，内核为 Mihomo。先看该版本实际的数据目录、混合端口、当前配置、覆写脚本、系统代理与 TUN 状态。保存旧配置及选择，备份权限设为 0600。核对 `geosite.dat` 和 `country.mmdb` 等规则数据来自可信来源，确保含 cn、private、openai、geolocation-!cn。缺库时先修复客户端规则数据。
2. SSH 节点引用相对路径 `pvn-keys/proxy-key`。原环境的 work 和 test 都要有这个文件。迁移到已有同名路径时，为新密钥改用唯一名称，同步改 personal.yaml 和 backup-profile.yaml 的 private-key 引用，保留旧密钥供回退。新环境按下例放置。先确认所有路径可用再执行。

~~~bash
PARTY="$HOME/.config/mihomo-party"
for dir in "$PARTY/work" "$PARTY/test"; do
  test -d "$dir" && test ! -e "$dir/pvn-keys/proxy-key" || exit 1
done
for dir in "$PARTY/work" "$PARTY/test"; do
  install -d -m 700 "$dir/pvn-keys"
  install -m 600 "$OUT/desktop/proxy-key" "$dir/pvn-keys/proxy-key"
done
CORE=/opt/clash-party/resources/sidecar/mihomo
"$CORE" -t -d "$PARTY/test" -f "$OUT/desktop/personal.yaml"
"$CORE" -t -d "$PARTY/test" -f "$OUT/desktop/usage/backup-profile.yaml"
~~~

3. 导入本地 `desktop/personal.yaml`。先保持规则模式，检查客户端全局覆写是否又开启 TUN、IPv6、允许局域网访问或改写 DNS。先只用显式代理测试，再切换系统代理。不要立刻打开透明代理。系统代理忽略列表保留 localhost、127.0.0.1、局域网和实际内网域名。
4. 选 `VPS-Route → VPS-Auto` 及 `VPS-Route-AI → VPS-Auto-AI`。AI 与通用流量可各自手选，SSH 和 HY2 分别使用独立节点名，共享单机出口。自动组按顺序选可用节点，120 秒健康检查，5500 毫秒超时。参考 [Mihomo fallback](https://wiki.metacubex.one/config/proxy-groups/fallback/) 和 [HY2](https://wiki.metacubex.one/config/proxies/hysteria2/)。UDP 应用本身不走 SSH。需要临时验证纯 TCP 时可单独切换 SSH 备用配置，它拒绝外部 UDP。
5. `--local-domain` 把内网后缀放在直连规则、fake-ip 排除项和系统 DNS 策略。核实系统解析器真的能访问内网 DNS，若有 DNS 劫持或循环，改为现场验证过的内网 DNS。域名命中 DIRECT 仍需系统有可用路由。默认 fake-ip 段 198.18.0.0/16 不得与真实网络重叠。

## 手机

- `phone/shadowrocket.txt` 是个人 HY2 URI，`--qr` 另生成同名 PNG。用受控的本地传输导入或在手机首页扫码。核对地址、UDP 443、SNI、证书 SHA-256 指纹和校验开关。该节点与本人桌面共用个人口令。单条链接不含桌面分流规则，需单独检查 Shadowrocket 的配置模式、规则和 DNS。
- `phone/wireguard.conf` 或 `phone/wireguard.png` 供官方 WireGuard 客户端导入，独立 peer，MTU 1380，保活 25 秒。此配置把全部 IPv4 送往隧道，含国内和内网访问，IPv6 不在覆盖范围。调试时仅开一个 VPN。不要在两个同时在线的设备复用同一个 WireGuard 私钥。
- 自签证书使用 [HY2 URI 的 pinSHA256](https://v2.hysteria.network/docs/developers/URI-Scheme/)。若客户端版本丢弃指纹或无法确认校验，先更新或改用支持固定指纹的客户端，手机也可用 WG。不要用全局跳过证书验证来消除报错。扫码可读和软件实际完成握手须分别验收。
- 只有个人节点资料丢失时，从本人受保护的本地副本恢复或受控轮换。新增 WG 设备要在设备端生成独立密钥，挑空闲 /32，将公钥和对应 peer 的转发、回程及 NAT 规则同时加到运行态和持久配置，保留原 peer。

## 朋友使用

只在已启用并实测访客服务时交付 `guest/clash.yaml` 或 `guest/v2raya.txt`，可以私下交付对应访客二维码。不要发送整个 bundle。访客为 UDP 8443 单节点，使用独立账户和证书，限制访问主机、私网、云元数据和 IPv6。访客之间共用同一份凭据和整机额度，不能单独撤销其中一个人。需要逐人撤销时改为每人独立凭据与隔离服务并同步计量规则。

Windows 上先在 PowerShell 运行 `Test-NetConnection 127.0.0.1 -Port 2017`。失败时检查本机 v2rayA 服务、进程和监听端口。2017 属于本地管理界面，无需在 VPS 开放。可访问后粘贴文本内完整 hysteria2:// 链接，不要粘贴 Linux 路径或把本地文件路径当作订阅 URL。核对 [v2rayA 对 HY2 的支持](https://github.com/v2rayA/v2rayA/blob/v2.5.18/service/kernel/serverObj/hysteria2.go)、实际内核和指纹是否保留。支持有差异时优先试访客 Clash 配置。先系统代理和国内直连，测试正常再视需求单独评估 TUN。无需在本人的电脑恢复 v2rayA。

## 独立流量卡片

服务器 pvn-meter 用独立只读 SSH 密钥返回 JSON。桌面 reader.py 严格校验主机密钥，只听 127.0.0.1:18763。原有流量服务可能占用同端口。先用 `ss -ltnp 'sport = :18763'` 检查，冲突时保留原服务，另选空闲端口并同步替换新副本 reader.py 中所有 18763 和下列 URL。以下命令用于首次安装，需要 systemd 用户会话，桌面通知另需 notify-send。

~~~bash
DATA="$HOME/.local/share/pvn-usage"
UNIT="$HOME/.config/systemd/user/pvn-usage.service"
test ! -e "$DATA" && test ! -e "$UNIT" || exit 1
install -d -m 700 "$DATA"
mkdir -p "$(dirname "$UNIT")"
cp -a "$OUT/desktop/usage/." "$DATA/"
install -m 600 "$DATA/pvn-usage.service" "$UNIT"
python3 -B "$DATA/reader.py" sync
systemctl --user daemon-reload
systemctl --user enable --now pvn-usage.service
curl -qfsSI --noproxy '*' http://127.0.0.1:18763/usage.yaml
~~~

浏览器打开 http://127.0.0.1:18763/ 查看余量。将 http://127.0.0.1:18763/usage.yaml 单独添加为 Clash Party 订阅卡片，手动设置约 15 分钟刷新并观察实际刷新时间，主配置保持 personal.yaml。返回头 subscription-userinfo 中 upload 为 0，download 表示该机累计出站，total 是自设限额，expire 表示月初重置时间。HTTP 正文只包含 SSH 备用配置和密钥相对路径，不内嵌私钥，但含主机和直连规则信息。仅供可信单用户电脑本机使用，切勿端口转发。

桌面每 300 秒拉取一次，上午 9 点后每日首次同步及 50、75、90、95、100% 阈值通知。服务器读数相差超过 150 秒会被拒，缓存超过 30 分钟时订阅返回 503。先查 UTC 时钟、SSH 密钥权限、定时器、通知服务和缓存时间。没有新数据不能解读为零用量。
