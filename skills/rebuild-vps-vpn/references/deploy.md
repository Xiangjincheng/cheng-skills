# 新机与迁移

以下命令分为本地 Bash 和已验证的服务器管理 shell 两处。逐段执行，任何一步失败先诊断。用户只要方案或 Skill 时，停在离线演练。

## 1. 盘点和预算

1. 确认实例区域、实际价格和当月出站额度。在实际使用网络上分别测试日常与晚高峰的时延、丢包和网页加载。不要为测试自动下单、停机或销毁旧实例。
2. 查控制台的用量与归集方式，参考 [Vultr 带宽说明](https://docs.vultr.com/support/platform/billing/how-are-bandwidth-caps-calculated)。从本月可用总字节扣掉已用、其他实例后续预算和安全预留，除以 1073741824 向下取整。首次计数会含新机本次开机以来已发出的字节。不能让新旧两机各享完整预算。模板不需要云 API 或账单凭据。
3. 保持旧管理 SSH 连接，检查新机云控制台可用。在可信控制台核对 SSH 主机指纹，另开终端用管理密钥登录并按已核对的指纹登记 known_hosts。身份不符时先确认原因，不能盲删记录或关闭校验。
4. 本地检查 `ip -4 route show table all`、`ip rule`、`resolvectl status`，记录需直连的内网后缀、网段和其他 VPN 的公网端点。专用隧道网段不得重叠。不要沿用历史机器的家庭或工作网络地址。

服务器只读检查，禁止打印完整节点配置、环境变量或私钥。

~~~bash
cat /etc/os-release
uname -m
ip -br -4 addr
ip -4 route get 1.1.1.1
ip -4 route show table all
ss -lntup
ufw status verbose
nft list tables
systemctl list-units --all 'wg-quick*' '*hy*' '*meter*' '*pvn*'
sshd -t
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
timedatectl status
~~~

安装器面向全新 Ubuntu 24.04 amd64，单公网 IPv4 直绑网卡，OpenSSH 管理端口 22，systemd、UFW、iptables 和 nftables。已有 VPN、Docker 转发、自定义 SSH Match、NAT 云主机、IPv6 双栈或其他发行版须先逐项审核。发现现网时只补差异，绝不把全量安装器直接覆盖到现网。改变 IPv4 转发会影响整机路由行为。

## 2. 离线生成

本地需 Python 3.10+、PyYAML、OpenSSH 客户端、OpenSSL、wireguard-tools。二维码另需 qrcode 和 PIL。Debian/Ubuntu 软件包为 python3-yaml、openssh-client、openssl、wireguard-tools、python3-qrcode、python3-pil。生成器不访问网络。测试地址仅用于演练。准备好真实目标后，在同一个本地 shell 操作。复用先前已核实的参数，缺少时再填入变量。

~~~bash
cd "$HOME/.codex/skills/rebuild-vps-vpn"
python3 -B scripts/selftest.py
umask 077
BASE=$(mktemp -d "$HOME/pvn-rebuild.XXXXXXXX")
OUT="$BASE/bundle"
read -rp '新机公网 IPv4 ' IP
read -rp '公网网卡名 ' WAN
read -rp '本机本月可用的整数 GiB ' LIMIT
read -rp '管理 SSH 私钥在本机的文件路径 ' ADMIN_KEY
ADMIN=(ssh -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -i "$ADMIN_KEY" "root@$IP")
"${ADMIN[@]}" 'cat /etc/ssh/ssh_host_ed25519_key.pub' >"$BASE/host.pub"
ssh-keygen -lf "$BASE/host.pub"
~~~

只有指纹与独立可信来源一致才继续。上例假定已具备可信 root 管理连接。仅有 sudo 账号时，用原管理员读取公钥，在其私有目录上传后用 sudo 执行安装。不要为此启用 root 密码或放宽登录策略。

~~~bash
EXTRA=()
# 按需选用，把示例换成本机实测值
# EXTRA+=(--guest --qr)
# EXTRA+=(--bypass 192.0.2.24/32 --local-domain office.test)
# EXTRA+=(--subnet 10.77.43.0/24)
python3 -B scripts/build.py --out "$OUT" --server "$IP" --wan "$WAN" \
  --host-key "$BASE/host.pub" --limit-gib "$LIMIT" "${EXTRA[@]}"
python3 -B scripts/verify.py "$OUT"
~~~

每个额外端点或后缀重复一次参数。默认 WireGuard 地址为 10.77.43.1/24，桌面 .2 和手机 .3 使用不同密钥。`--out` 的父目录应是私有目录，目标必须全新且位于 Skill 外。每次生成均轮换全部接入凭据，旧客户端不会自动跟随。失败产生的残留目录按敏感件处理。输出中只有 server 子目录可上传服务器。不要把手机或访客文件上传到公共订阅转换网站。

## 3. 取得经校验的组件

以原部署验证过的 [Hysteria 2 v2.14.1 发行版](https://github.com/apernet/hysteria/releases/tag/app%2Fv2.14.1) 作为可复现基线。部署前核查维护状态与安全公告。摘要不符立即停止。升级时从官方发行页独立核对新版本、架构、摘要，并同步更新下方命令、assets/host/install.sh 与 scripts/isolated-test.sh，重新生成并测试。不要直接执行远程安装脚本。

~~~bash
curl -qfL --proto '=https' --proto-redir '=https' --retry 2 \
  https://github.com/apernet/hysteria/releases/download/app/v2.14.1/hysteria-linux-amd64 \
  -o "$OUT/server/pvn-hy"
echo "365d2ad2c8c3c5318930ed85f9ed2c204154af4159da327d44253f66fc200115  $OUT/server/pvn-hy" | sha256sum -c -
chmod 600 "$OUT/server/pvn-hy"
~~~

可选隔离联测需要普通 Linux 用户能用 unshare 创建用户和网络命名空间，并有 nft、ip、curl、wg-quick、内核 WireGuard 及可信的 Mihomo 可执行文件。使用临时密钥和保留地址，检查 HY2 正反例、WG 双 peer 加载、手机配置握手和 nft 语法。若系统禁用该能力，记录未测项，不能移除隔离在宿主机运行测试体。

~~~bash
bash scripts/isolated-test.sh "$OUT/server/pvn-hy" /opt/clash-party/resources/sidecar/mihomo
~~~

## 4. 安装和切换

在已授权的新机上先安装依赖。云防火墙与 UFW 均要允许实际来源访问 TCP 22、UDP 443、51820。只有访客需要 UDP 8443。SSH 代理与计量共用 22，限制来源时兼顾本机动态出口。不得开放本地 7890、18763 或管理面板。启用 UFW 前核对已有规则，保留控制台和第二条管理连接。已启用则不要重置。以下为全新专用机示例。

~~~bash
apt-get update
apt-get install -y wireguard-tools iptables nftables ufw python3 iproute2 kmod
ufw allow 22/tcp
ufw allow 443/udp
ufw allow 51820/udp
# 仅在启用访客时执行 ufw allow 8443/udp
ufw status verbose
# 若当前为 inactive 且核对无误，执行 ufw enable，再测试全新 SSH 连接
~~~

保留系统已有的 SSH 策略。确认管理员公钥登录正常后，检查是否意外开放密码登录。不要启用会清空已有表的 nftables 全局配置。从本地传输到新建的 root 私有目录。

~~~bash
REMOTE=$("${ADMIN[@]}" 'umask 077 && mktemp -d /root/pvn-stage.XXXXXXXX')
[[ $REMOTE =~ ^/root/pvn-stage\.[a-zA-Z0-9]+$ ]] || exit 1
set -o pipefail
tar -C "$OUT/server" -cf - . | "${ADMIN[@]}" "tar -C '$REMOTE' -xf -" || exit 1
"${ADMIN[@]}" "cd '$REMOTE' && bash install.sh --check" || exit 1
~~~

预检通过且本次任务包含实际部署，才运行下行。安装器会创建专用用户、配置 WG 转发与 NAT、开启 IPv4 转发、提高低于 16 MiB 的收发缓冲上限、尝试启用内核 TCP BBR、启动服务和计量定时器，最后在 sshd_config 末尾追加限定用户的 Include，校验后 reload。不会改管理密钥或自动修改 UFW。中途失败可能留有部分组件，按维护与回退处理，不能反复强行执行。

~~~bash
"${ADMIN[@]}" "cd '$REMOTE' && bash install.sh --apply"
"${ADMIN[@]}" 'id -u && systemctl is-active pvn@main wg-quick@wg0 pvn-meter.timer && ss -lun'
~~~

新建独立管理连接确认登录，再按 [终端与流量](clients.md) 导入，按 [验收与排障](operations.md) 验收。核对 staging 目录确属本次任务后只清理该副本。客户机上的部署输出用受控的加密存储保管。旧机、备份和账户计费的处理听从用户决定。
