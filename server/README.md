# EasyDesk 自建中继

需要 Docker 和 Docker Compose v2 或更新版本。所有命令都在解压后的 `server` 目录运行。包中没有登记记录、域名证书、访问令牌或 TURN 密钥。

## 先登记被控电脑

1. 在电脑端打开「设置 → 中继服务器 → 复制登记标识」。使用源码启动时，也可以在客户端项目根目录执行 `python desktop/main.py --route`。
2. 复制模板。每台被控电脑的登记标识都是 64 个小写十六进制字符。将这些字符串用英文双引号括起，以逗号分隔，填入 `registry.json` 的方括号内。不要填写配对码。未登记任何设备时中继会拒绝启动。
3. 容器以 UID 65534 运行，需要能读取挂载的登记文件。

```sh
cp .env.example .env
cp registry.example.json registry.json
# 编辑 .env 和 registry.json 后启动
```

## 选择一个 HTTPS 入口

### 使用内置的 Caddy 配置

把域名指向服务器。在 `.env` 把 `EASYDESK_DOMAIN` 改为自己的域名，例如 `relay.example.com`。放通 TCP 80 和对外 HTTPS 端口，确保没有其他程序占用。Caddy 自动申请证书。若 HTTPS 使用非标准端口，请保持公网 80 指向 Caddy，以便验证域名。

```sh
docker compose -f compose.yaml -f compose.https.yaml up -d --build
docker compose -f compose.yaml -f compose.https.yaml ps
```

### 已有 Nginx 和有效证书

```sh
docker compose up -d --build
docker compose ps
```

将 `location.conf` 中的位置块放入同一宿主机的 Nginx HTTPS 虚拟主机，按实际的 `EASYDESK_PORT` 修改上游端口，验证配置后重载。若反向代理也在容器里，请把两者加入同一 Docker 网络，并改用服务名 `relay` 访问上游。保持 WebSocket Upgrade 和真实源地址转发。

## 端口与客户端设置

| 设置 | 默认值 | 用途 |
| --- | --- | --- |
| `EASYDESK_HTTPS_PORT` | 443 | Caddy 对外 WSS 端口。自有 Nginx 使用其实际监听端口 |
| `EASYDESK_PORT` | 8765 | 中继进程和宿主机回环端口，供反向代理使用 |
| `EASYDESK_STUN_PORT` | 3478 | 可选 FRP 地址发现服务在宿主机的 UDP 回环端口 |

三端进入「设置 → 中继服务器」。服务器前缀填写 `wss://relay.example.com`，端口填写对外 HTTPS 端口。客户端自动添加 `/easydesk/ws`。域名必须与受信任的 TLS 证书匹配。端口或配置变更后使用原来的 Compose 文件组合重新执行 `up -d`。修改登记表后加 `--force-recreate`，现有连接会中断。

## 可选组件

- 默认中继可独立使用。若需要通过 FRP 提供 STUN 地址发现，请将 `frpc-stun.toml` 段合并到自己的 FRP 配置，匹配本地 UDP 端口，保留 PROXY v2。示例用户服务从系统可执行文件搜索路径启动 frpc。桌面端默认使用中继域名的 UDP 3478，可用环境变量 `EASYDESK_STUN` 指定独立地址。
- 如需 TURN，将 `turnserver.conf.example` 复制为 `turnserver.conf`，修改 realm 并填写 external-ip 和独立随机生成的 static-auth-secret（至少 32 字节）。限制配置文件读取权限，允许容器读取。填写 `.env` 中的 `EASYDESK_TURN_URL`。将 `-f compose.turn.yaml` 加入上述 Compose 命令的文件列表，并放通 UDP 3479 和 49600–49663。
- Docker 构建会安装固定版本的 websockets。离线构建可提前在本目录备好适配 Linux、Python 3.12 和目标架构的 websockets 15.0.1 wheel，并预载基础镜像。
