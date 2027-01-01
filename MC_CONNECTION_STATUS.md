# Minecraft Java 版联机状态查询指南

适用于 Windows 上的两台电脑通过 IPv6 直接联机。**A 是房主，B 是加入者。** A 可以开放单人世界，也可以运行独立服务端。B 应使用实际游玩时的网络。

| 想确认什么 | 操作 | 成功标志 |
| --- | --- | --- |
| 双方地址是否正确 | 第 1、2 步 | A 持有目标地址，B 有到 A 的 IPv6 路由 |
| 游戏是否在运行 | 第 3 步 | 游戏显示的端口由对应进程监听 IPv6 |
| 外网能否连入 | 第 4 步 | B 从自己的网络建立 TCP 连接 |
| 玩家是否真正加入 | 第 5 步 | B 进入世界，A 的玩家列表出现 B |
| 连接是否持续 | 第 6 步 | 双方能持续互动，连接保持 Established |

## 准备

双方各自在项目目录打开 PowerShell。每台电脑按顺序使用自己的同一个窗口，变量不会跨窗口同步。新开窗口后重新输入所需变量。以下命令用于查询和连通性测试，不修改系统或路由器配置。

```powershell
python --version
python mcdiag.py --help
```

需要 Python 3.10 或更高版本。如果只有 Python Launcher，下文将 `python` 替换为 `py -3`。系统查询遇到权限不足时，可用管理员 PowerShell 重试。

**隐私提醒**　具体地址、端口、玩家名及口令只在双方私下核对。命令输出可能包含这些信息，分享截图前请打码，不要将输出提交到仓库。下文通过交互输入获取本次参数。

## 1. 双方检查 IPv6，A 选择本次地址

两台电脑都执行以下命令。第一条默认隐藏地址，第二条显示完整地址，第三条便于识别临时地址。

```powershell
python mcdiag.py
python mcdiag.py --show
netsh interface ipv6 show addresses
Get-NetConnectionProfile | Format-Table InterfaceAlias, NetworkCategory, IPv6Connectivity
```

- 在实际联网的网卡下找「IPv6 公网候选」。排除回环、链路本地、无关虚拟网卡和已经弃用的地址。脚本默认检查的端口可能与游戏不同，先看地址。
- A 有多个候选时，优先选状态为 `Preferred` 的非临时全球地址，例如 `Public` 或有效的 `Dhcp` 地址。它们仍可能因重新拨号或租约变化而改变。
- 如果只有链路本地地址，先检查网卡 IPv6、路由器的前缀分配及局域网路由通告。浏览器通过代理上网不代表游戏有可用的原生 IPv6 路径。

**A 执行**，输入选中的完整 IPv6。只填地址，不带方括号、端口或前缀长度。

```powershell
$A6 = (Read-Host '输入 A 本机的 IPv6').Trim()
Get-NetIPAddress -AddressFamily IPv6 -IPAddress $A6 -ErrorAction Stop |
    Format-Table InterfaceAlias, IPAddress, AddressState, PrefixOrigin, SuffixOrigin
```

确认地址属于 A 且状态为 `Preferred`，再将该地址私下发给 B。不要填光猫或路由器 WAN 口的地址。

## 2. B 核对去往 A 的实际源地址

**B 执行**，输入 A 发来的地址。Windows 会根据目标地址选择出站网卡和源地址。

```powershell
$A6 = (Read-Host '输入房主 A 的 IPv6').Trim()
$PathToA = Find-NetRoute -RemoteIPAddress $A6 -ErrorAction Stop
$PathToA | Format-List InterfaceAlias, IPAddress, DestinationPrefix, NextHop
$B6 = $PathToA | Where-Object { $_.IPAddress } |
    Select-Object -First 1 -ExpandProperty IPAddress
Write-Output "B 预计使用的源地址为 $B6"
```

确认输出中的网卡与预期一致。没有路由、没有源地址或走了非预期虚拟网卡时，先解决 B 的路由问题。若 A 使用来源白名单，B 将这个完整地址私下发给 A。连接后再用第 5 步的实际连接记录核对。

**A 执行**，保存 B 的地址用于比对。

```powershell
$B6 = (Read-Host '输入 B 确认的源 IPv6').Trim()
```

## 3. A 开放世界，查出本次游戏端口

1. **单人世界**　进入世界，按 Esc，选择「对局域网开放」。如版本支持，可手动指定空闲端口。开始后以聊天栏本次显示的端口为准。重新开放后端口可能改变。
2. **独立服务端**　在服务端目录查看 `server.properties` 的 `server-port` 和 `server-ip`，启动后结合控制台及下方监听表确认。不要把管理或查询端口当作游戏端口。

忘记端口时，A 可在游戏实例的 `logs/latest.log` 搜索 `Published LAN server on port` 或「对局域网开放」。也可以列出 Java 当前监听的 TCP 端口。

```powershell
$Java = Get-Process -Name java,javaw -ErrorAction SilentlyContinue
$Java | Format-Table Id, MainWindowTitle, Path
Get-NetTCPConnection -State Listen |
    Where-Object { $_.OwningProcess -in $Java.Id } |
    Format-Table LocalAddress, LocalPort, OwningProcess
```

将 `OwningProcess` 与游戏进程的 `Id` 对照。存在多个 Java 进程时，以游戏提示、日志和进程三者匹配的端口为准。

**A 执行**，输入实际端口并验证。

```powershell
$GamePort = [int](Read-Host '输入本次游戏 TCP 端口')
if ($GamePort -lt 1 -or $GamePort -gt 65535) { throw '端口超出有效范围' }
Get-NetTCPConnection -State Listen -LocalPort $GamePort -ErrorAction Stop |
    Format-Table LocalAddress, LocalPort, OwningProcess
python mcdiag.py --port $GamePort
'[{0}]:{1}' -f $A6, $GamePort
```

- `LocalAddress` 为 `::` 表示监听所有本机 IPv6 地址，显示 A 选定的地址也可以。
- 仅有 IPv4、回环地址或其他特定 IPv6 时，尚未确认 A 的目标地址可用。核对游戏绑定地址、Java 启动参数和实例。
- 最后一行生成 Minecraft 可直接填写的服务器地址。A 私下发给 B，并保持世界或服务端运行。

## 4. B 测试游戏端口并进入世界

**B 执行**，使用第 2 步保存的 A 地址和本次游戏端口。

```powershell
$GamePort = [int](Read-Host '输入 A 告知的游戏 TCP 端口')
if ($GamePort -lt 1 -or $GamePort -gt 65535) { throw '端口超出有效范围' }
$A6 | python mcdiag.py check --port $GamePort
'[{0}]:{1}' -f $A6, $GamePort
```

没有安装 Python 时，B 可在定义上述两个变量后使用 Windows 自带命令。

```powershell
Test-NetConnection -ComputerName $A6 -Port $GamePort -InformationLevel Detailed |
    Format-List RemoteAddress, RemotePort, InterfaceAlias, SourceAddress, TcpTestSucceeded
```

看到「TCP 连接成功」或 `TcpTestSucceeded = True` 后，B 启动兼容的 Minecraft Java 版，核对游戏版本、模组加载器和必需模组。进入「多人游戏 → 直接连接」，粘贴生成的 `[A的IPv6]:游戏端口`，点击加入。跨网络时无需等待局域网列表自动发现。

**不要把诊断口令输入游戏。** `check` 只建立一次短连接，随后立即关闭。已有游戏服务时不要对同一端口再运行 `listen`。尚未开服时可按 [双机诊断说明](DIAGNOSTICS.md) 单独测试 `listen` 和 `join`，再回到第 3 步验证实际游戏端口。

## 5. 双方核对已建立的游戏连接

等 B 完全进入世界后再检查。B 可以移动或发送一条游戏聊天消息，由 A 确认玩家列表与互动正常。

**A 查询入站连接**。第一次查看保留所有来源，避免因 B 地址变化漏掉连接。

```powershell
Get-NetTCPConnection -State Established -LocalPort $GamePort -ErrorAction SilentlyContinue |
    Format-Table LocalAddress, LocalPort, RemoteAddress, RemotePort, OwningProcess
```

**B 查询出站连接**。

```powershell
Get-NetTCPConnection -State Established -RemoteAddress $A6 -RemotePort $GamePort -ErrorAction SilentlyContinue |
    Format-Table LocalAddress, LocalPort, RemoteAddress, RemotePort, OwningProcess
```

| A 看到的字段 | B 对应的字段 | 预期 |
| --- | --- | --- |
| LocalAddress | RemoteAddress | A 的目标 IPv6 |
| LocalPort | RemotePort | 本次游戏端口 |
| RemoteAddress | LocalAddress | B 实际使用的 IPv6 |
| RemotePort | LocalPort | B 系统分配的临时源端口 |

B 的临时端口重连后可能改变，不要把它写成固定游戏端口。仅有 `Listen` 表示服务在等待连接。仅有 `Established` 也不能证明玩家已通过身份验证，最终以游戏内成功加入为准。

## 6. 持续观察与断线重连

**A 可选监控**。每两秒查看监听和当前连接，按 Ctrl+C 结束查询，不会关闭游戏。

```powershell
while ($true) {
    Clear-Host
    Get-Date
    $Rows = Get-NetTCPConnection -LocalPort $GamePort -ErrorAction SilentlyContinue |
        Where-Object { $_.State -in @('Listen','Established') }
    if ($Rows) {
        $Rows | Format-Table State, LocalPort, RemoteAddress, RemotePort, OwningProcess
    } else {
        Write-Output '未查到监听或已建立连接，请确认游戏和端口，并检查查询权限。'
    }
    Start-Sleep -Seconds 2
}
```

Minecraft 自行维持连接，无需持续运行诊断脚本或远控软件。A 应保持网络在线并避免休眠。开放单人世界时房主需留在世界中。独立服务端只需保持服务进程运行，房主客户端可退出。

| 发生变化 | 重新核对 |
| --- | --- |
| B 切换 WiFi、热点或临时地址轮换 | 重做第 2 步，核对 A 的来源白名单，再重新加入 |
| A 重新拨号、换网或地址失效 | 重做第 1、2 步，核对目标地址和规则，更新 B 保存的服务器地址 |
| A 重新开放世界 | 重做第 3、4 步，核对端口与防火墙 |
| Java 或启动器升级 | 重新核对监听进程路径与防火墙程序条件 |

## 7. 连接失败时按顺序定位

| 现象 | 首先检查 |
| --- | --- |
| 绑定时报错 10049 | 运行监听的机器是否持有输入的地址，是否误填了对方地址 |
| A 没有监听 | 世界是否仍开放，端口是否变化，服务端是否启动完成 |
| B 连接超时 | 双方地址和路由、A 的监听时间、B 出站策略、沿途 IPv6 入站策略及 A 的防火墙 |
| B 连接被拒绝 | 目标端口、绑定接口、服务进程及主动拒绝规则 |
| TCP 成功但游戏无法加入 | 核对版本、模组、账号认证、玩家白名单，以及双方同一时刻的游戏日志 |
| 加入后掉线 | 对照第 5、6 步及日志时间，检查休眠、网络切换、服务器退出或卡顿 |

**A 只读核对防火墙**。以下命令列出常见的相关入站允许规则，并显示程序、端口及地址范围。它不是对全部策略的审计。

```powershell
Get-NetFirewallProfile -PolicyStore ActiveStore |
    Format-Table Name, Enabled, DefaultInboundAction
Get-NetFirewallRule -PolicyStore ActiveStore -Enabled True -Direction Inbound -Action Allow |
    ForEach-Object {
        $Rule = $_
        $App = ($Rule | Get-NetFirewallApplicationFilter).Program
        $Ports = $Rule | Get-NetFirewallPortFilter
        if ($App -match 'javaw?\.exe$' -or $Rule.Name -like 'MC-*' -or
            $Ports.LocalPort -contains "$GamePort") {
            $Addr = $Rule | Get-NetFirewallAddressFilter
            [pscustomobject]@{
                Rule = $Rule.DisplayName
                Profile = $Rule.Profile
                Program = $App
                Protocol = $Ports.Protocol
                LocalPort = $Ports.LocalPort -join ', '
                LocalAddress = $Addr.LocalAddress -join ', '
                RemoteAddress = $Addr.RemoteAddress -join ', '
            }
        }
    } | Format-List
```

核对当前网络配置文件、Java 路径、A 地址、TCP 本地端口及 B 实际来源地址。已有的宽泛允许规则可能让其他来源也能连接。B 主动加入通常无需新增入站放行。

若网关的 IPv6 会话保护拒绝外部新连接，单独修改 A 的规则无法覆盖上游策略。优先使用网关针对单个来源、目标和端口的入站例外。不要为排查长期关闭全网防护。仅凭 Ping 或一次超时无法确定拦截位置。
