# Docker / 容器部署

两种用法：

1. **只跑 AI Rage Monitor 核心 + Web 面板**：用本目录的 `Dockerfile` / `compose.yml`。
2. **Magpie 装在 Docker 里**：让 Magpie 容器内的插件通过 `RAGE_API_URL` + `RAGE_API_TOKEN` 访问同一网络里的 `rage` sidecar（推荐），或访问宿主 daemon。

所有形态共用同一个 Python 核心和 SQLite；Docker 只是部署包装，不是新实现。

## 快速开始（核心 + Web）

```bash
cd deploy/docker
cp .env.example .env
# 编辑 .env，至少把 RAGE_TOKEN 换成一串足够长的随机值
docker compose up --build -d
curl http://127.0.0.1:8787/health
```

从仓库根执行时带上 compose 文件和 env 文件：

```bash
docker compose -f deploy/docker/compose.yml --env-file deploy/docker/.env up --build -d
```

打开页面时需要 token：

```text
http://127.0.0.1:8787/?token=<RAGE_TOKEN>
http://127.0.0.1:8787/report?token=<RAGE_TOKEN>
http://127.0.0.1:8787/report?style=simple&token=<RAGE_TOKEN>
```

`compose.yml` 会：

- 构建并运行 Python 核心，非 root 用户，健康检查 `/health`；
- 只把端口发布到宿主机 `127.0.0.1:8787`，不暴露到局域网；
- 把 SQLite 放在 `rage-data` volume 的 `/data/rage.sqlite`；
- 以只读方式挂载 `~/.claude/projects` 和 `~/.codex`，启动时先跑一次 `rage scan`；
- 用 `.env` 里的 `RAGE_TOKEN` 作为固定 API token（`rage serve` 也支持同名环境变量）。

如果日志目录不在默认位置，在 `.env` 里设置 `CLAUDE_PROJECTS` / `CODEX_HOME`，或在 `compose.yml` 里改 bind source。目录必须已存在；Docker 不会替你创建有意义的日志目录。

手动重扫：

```bash
docker compose exec rage rage scan --claude-root /logs/claude --codex-home /logs/codex
```

## Magpie 在 Docker 里

Magpie 容器里的插件和 hooks 也在容器内运行，默认的 `runtime.json` + `127.0.0.1` 只在同一网络命名空间成立。跨容器时给 Magpie 容器设置：

```yaml
environment:
  RAGE_API_URL: http://rage:8787
  RAGE_API_TOKEN: ${RAGE_TOKEN}
```

插件收到这两个变量后跳过 `runtime.json` 和本地 daemon 拉起，直接请求该 origin；`RAGE_API_TOKEN` 必须与 `rage serve` 的 `RAGE_TOKEN` 相同。

### 方案 A：sidecar（推荐）

本目录的 compose 已经把服务接到名为 `ai-rage-monitor` 的 Docker network。Magpie 容器加入同一网络即可按服务名 `rage` 访问：

```yaml
services:
  magpie:
    # 你自己的 Magpie 镜像 / compose 配置
    environment:
      RAGE_API_URL: http://rage:8787
      RAGE_API_TOKEN: ${RAGE_TOKEN}
    networks:
      - ai-rage-monitor

networks:
  ai-rage-monitor:
    external: true
```

同时把 `magpie-plugin/` 装进 Magpie 镜像（或挂载到 Magpie 的插件目录）。插件页面仍然只读 `page/data.js`，不联网。

### 方案 B：同一容器

把 Python 核心装进 Magpie 镜像，并在容器内同时运行 `rage serve`：

```dockerfile
ENV RAGE_DB=/data/rage.sqlite
RUN pip install /path/to/ai-rage-monitor
CMD rage scan && rage serve --host 127.0.0.1 --port 8787
```

这样插件默认的 `127.0.0.1` + `runtime.json` 就能工作，不需要 `RAGE_API_URL`。

### 方案 C：宿主 daemon

在宿主机运行：

```bash
RAGE_TOKEN=<long-random-token> rage serve --host 0.0.0.0 --port 8787
```

Magpie 容器设置：

```text
RAGE_API_URL=http://host.docker.internal:8787
RAGE_API_TOKEN=<long-random-token>
```

Linux 上 `host.docker.internal` 不一定存在，用 `--add-host=host.docker.internal:host-gateway`，或改用 sidecar。`--host 0.0.0.0` 会把服务暴露到宿主所有网卡；必须配合 token、防火墙，且不要把 8787 发布到公网。能用 sidecar 就不要用这个方案。

## 安全与边界

- `rage serve` 默认只绑 `127.0.0.1`；只有 Docker / sidecar 场景才显式 `--host 0.0.0.0`。
- API 始终要 token；`RAGE_TOKEN` 固定 token 只是为了让多个容器共享，不是关掉鉴权。
- 宿主机端口只发布到 `127.0.0.1`；不要把 8787 映射到 `0.0.0.0` 或公网。
- 日志目录只读挂载；数据库用 volume 持久化；容器不装云端 embedding，不访问外网。
- 容器内进程以 UID 10001 运行；bind mount 的日志和 volume 权限要匹配，否则可能读不到或写不了。
- 本目录的镜像尚未发布到 registry，先用 `docker compose build` 本地构建。

## 文件

| 文件 | 作用 |
|---|---|
| `Dockerfile` | Python 3.12 slim 镜像，安装核心，非 root，健康检查，`rage serve --host 0.0.0.0 --port 8787` |
| `compose.yml` | 核心服务、只读日志挂载、SQLite volume、127.0.0.1 端口发布、`ai-rage-monitor` network |
| `.env.example` | `RAGE_TOKEN` 和可选的日志路径 |

## 故障排查

- **构建时 `useradd` 不存在**：换用包含 `passwd`/`login` 的基础镜像，或在 Dockerfile 里改用 `adduser`。
- **页面 401**：URL 没带 `token`，或 `RAGE_TOKEN` 与 Magpie 的 `RAGE_API_TOKEN` 不一致。
- **Magpie 连不上 `rage:8787`**：确认两个容器在同一个 Docker network，服务名是 `rage`，且 `RAGE_API_URL` 只写到 origin。
- **扫描不到日志**：确认 bind source 存在、只读挂载路径与 `rage scan` 参数一致；macOS Docker Desktop 需要在文件共享设置里允许该目录。
- **数据库权限错误**：让 volume 的 UID/GID 与容器用户（10001）匹配，或改用命名 volume 由 Docker 管理。
