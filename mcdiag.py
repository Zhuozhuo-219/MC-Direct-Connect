"""Windows network checks for Minecraft Java. No files or external lookup services."""
import argparse
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import subprocess
import sys
import time

# Use .NET directly so the inventory does not require the WMI/CIM service.
INVENTORY = r"""
$ErrorActionPreference = 'Stop'
$net = [System.Net.NetworkInformation.NetworkInterface]
$rows = @()
foreach ($n in $net::GetAllNetworkInterfaces()) {
    if ($n.OperationalStatus -ne 'Up' -or $n.NetworkInterfaceType -eq 'Loopback') { continue }
    $p = $n.GetIPProperties()
    $rows += @{
        kind = [string]$n.NetworkInterfaceType
        ips = @($p.UnicastAddresses | ForEach-Object { $_.Address.ToString() })
        gw = @($p.GatewayAddresses | ForEach-Object { $_.Address.AddressFamily.ToString() })
    }
}
$ports = $null
try {
    $all = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties()
    $ports = @($all.GetActiveTcpListeners() | Where-Object { $_.Port -eq PORT_NUMBER } |
        ForEach-Object { $_.Address.ToString() })
} catch { $ports = $null }
@{ rows = $rows; ports = $ports } | ConvertTo-Json -Depth 5 -Compress
"""

def inventory(port):
    exe = os.path.join(os.environ['SystemRoot'], 'System32', 'WindowsPowerShell',
                       'v1.0', 'powershell.exe')
    proc = subprocess.run([exe, '-NoProfile', '-NonInteractive', '-Command',
                           INVENTORY.replace('PORT_NUMBER', str(port))],
                          capture_output=True, timeout=15, check=True)
    return json.loads(proc.stdout)


def category(ip):
    if ip.is_unspecified:
        return '全部接口'
    if ip.is_loopback:
        return '回环'
    if ip.is_link_local:
        return '链路本地'
    if ip.version == 4 and ip in ipaddress.ip_network('100.64.0.0/10'):
        return '共享地址'
    if ip.is_global and not ip.is_multicast and not ip.is_reserved:
        return '公网候选'
    return '局域网或特殊地址'


def report(data, port, show):
    print('本机网络检查 | 仅本地读取 | 地址' + ('可见，请勿公开' if show else '已隐藏'))
    for i, row in enumerate(data['rows'], 1):
        gateways = [v for k, v in [('InterNetwork','IPv4'), ('InterNetworkV6','IPv6')]
                    if k in row['gw']]
        print(f"接口 {i} ({row['kind']})  网关记录 {'/'.join(gateways) or '未见'}")
        for addr in row['ips']:
            ip = ipaddress.ip_address(addr)
            print(f'  IPv{ip.version} {category(ip)}', addr if show else '')
    if not data['rows']:
        print('未找到已启用的非回环接口')
    ports = data['ports']
    if ports is None:
        print(f'TCP {port} 监听状态未知（系统查询受限）')
    elif not ports:
        print(f'TCP {port} 未发现监听')
    else:
        for addr in ports:
            ip = ipaddress.ip_address(addr)
            print(f'TCP {port} 监听中 IPv{ip.version} {category(ip)}', addr if show else '')
    print('公网入站、运营商 NAT 和对端连通性尚未验证。')


def family(ip):
    return socket.AF_INET6 if ip.version == 6 else socket.AF_INET


def receive(conn, size, deadline):
    data = bytearray()
    while len(data) < size:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        conn.settimeout(left)
        block = conn.recv(size - len(data))
        if not block:
            raise ConnectionError
        data.extend(block)
    return bytes(data)


def proof(key, role, challenge):
    return hmac.digest(key, role + challenge, hashlib.sha256)


def serve(listener, key, seconds):
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        listener.settimeout(left)
        try:
            conn, _ = listener.accept()
        except TimeoutError:
            break
        with conn:
            try:
                deadline = min(end, time.monotonic() + 4)
                conn.settimeout(max(0, deadline - time.monotonic()))
                nonce = secrets.token_bytes(32)
                conn.sendall(nonce)
                reply = receive(conn, 32, deadline)
                if hmac.compare_digest(reply, proof(key, b'client', nonce)):
                    conn.sendall(proof(key, b'server', nonce))
                    return True
            except OSError:
                continue
    return False


def listen(ip, port):
    with socket.socket(family(ip), socket.SOCK_STREAM) as sock:
        if ip.version == 6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.bind((str(ip), port))
        sock.listen(4)
        key = secrets.token_bytes(16)
        print(f'正在监听 TCP {port}，120 秒内有效。请私下交换目标地址、端口和下方一次性口令。')
        print(key.hex(), flush=True)
        ok = serve(sock, key, 120)
        print('收到有效测试请求，已发送回执。' if ok else '超时，未收到有效测试请求。')
        return 0 if ok else 1


def connect(ip, port, key=None):
    with socket.socket(family(ip), socket.SOCK_STREAM) as sock:
        sock.settimeout(6)
        start = time.monotonic()
        sock.connect((str(ip), port))
        elapsed = (time.monotonic() - start) * 1000
        print(f'TCP 连接成功，建立连接耗时 {elapsed:.1f} ms')
        if key is None:
            print('仅验证端口可达，未验证游戏登录。')
            return 0
        end = time.monotonic() + 4
        try:
            nonce = receive(sock, 32, end)
            sock.sendall(proof(key, b'client', nonce))
            if hmac.compare_digest(receive(sock, 32, end), proof(key, b'server', nonce)):
                print('双向收发及口令验证成功。反向发起连接需要交换角色另测。')
                return 0
        except OSError:
            pass
        print('TCP 已通，但未收到有效回执，请核对口令和服务。')
        return 1


def main():
    p = argparse.ArgumentParser(description='MC 双机网络诊断（默认执行本机检查）')
    p.add_argument('mode', nargs='?', choices=['local','listen','join','check'], default='local')
    p.add_argument('--port', type=int, help='local/check 默认 25565，listen/join 默认 39001')
    p.add_argument('--show', action='store_true', help='在本机显示地址')
    a = p.parse_args()
    port = a.port if a.port is not None else (39001 if a.mode in ('listen','join') else 25565)
    if not 1 <= port <= 65535:
        p.error('端口范围为 1 至 65535')
    if a.mode == 'local':
        report(inventory(port), port, a.show)
        return 0
    ip = ipaddress.ip_address(input('本机绑定 IP：' if a.mode == 'listen' else '对方 IP：').strip())
    if ip.is_unspecified or ip.is_multicast or '%' in str(ip):
        p.error('请指定单个不带作用域标记的单播地址')
    if a.mode == 'listen':
        return listen(ip, port)
    key = None
    if a.mode == 'join':
        key = bytes.fromhex(input('一次性口令：').strip())
        if len(key) != 16:
            p.error('口令应为 32 位十六进制字符')
    return connect(ip, port, key)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit('已取消。')
    except (subprocess.SubprocessError, KeyError, json.JSONDecodeError):
        sys.exit('无法读取 Windows 网络信息。可单独运行 listen、join 或 check。')
    except ValueError:
        sys.exit('输入无效，请检查 IP 或口令。IPv6 不加方括号。')
    except TimeoutError:
        sys.exit('连接超时，无法仅凭超时定位阻断位置。')
    except ConnectionRefusedError:
        sys.exit('连接被拒绝，请核对监听状态和目标端口。')
    except OSError as exc:
        sys.exit(f'网络操作失败，系统错误码 {exc.errno}。请核对地址、端口和权限。')

