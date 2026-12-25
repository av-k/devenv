# The playwright add-on

After this guide an agent of yours can drive a browser: open a page, click, fill in a form, read
the accessibility tree and take a screenshot.

The add-on adds a browser and a server that an agent controls through MCP.

## Build and start

```bash
devenv --build --with playwright
devenv --with playwright claude
```

`devenv --versions --with playwright` prints the versions from the image:

| Component | Version |
| --- | --- |
| `@playwright/mcp` | 0.0.83, set by `ARG PLAYWRIGHT_MCP_VERSION` |
| `playwright`, `playwright-core` | 1.64.0-alpha-1790635538000, the build that the server needs |
| Chromium | 155.0.8059.12 (r1247), in `/opt/ms-playwright` |

The session cannot write `/opt/ms-playwright`. The add-on asks for a larger `/dev/shm`
(`shm_size=1g`), because heavy pages crash with docker's default of 64 MiB. It makes no other
change to `docker run`.

## Connect an agent

The command is `playwright-mcp`. For Claude Code, put a `.mcp.json` into the project:

```json
{"mcpServers": {"playwright": {"command": "playwright-mcp", "args": []}}}
```

Other agents take the same command in their own MCP configuration. A session started without
`--with playwright` has no `playwright-mcp`, and the agent reports that the server failed to start.

## What the command passes to the server

`playwright-mcp` starts the server with these flags:

| Flag | Why |
| --- | --- |
| `--headless` | The container has no display |
| `--browser chromium` | Without it the server asks for Google Chrome, which is not there |
| `--isolated` | Each start is a clean browser; the profile stays in memory |
| `--no-sandbox` | The sandbox of Chromium is off; the container is the boundary |
| `--output-dir /tmp/playwright-mcp` | Keeps snapshots and logs out of your project |
| `--file-paths absolute` | A path then works from any folder of the project |

The last two are defaults. The command leaves them out when you chose a value yourself: as a flag
(`--x value` or `--x=value`), as `PLAYWRIGHT_MCP_OUTPUT_DIR` or `PLAYWRIGHT_MCP_FILE_PATHS`, or as
`outputDir` or `filePaths` in the config file of `--config` or `PLAYWRIGHT_MCP_CONFIG`. Other
arguments are passed on.

The sandbox of Chromium needs user namespaces, which docker's seccomp profile denies. So a page runs
with the rights of the agent, behind the same network filter.

To keep the files in the project, pass the folder:

```json
{ "command": "playwright-mcp", "args": ["--output-dir", ".playwright-mcp"] }
```

Then ignore it in git:

```bash
echo .playwright-mcp/ >> .gitignore
```

## What the browser can reach

The browser reaches what the session reaches: the hosts in `allowlist.txt`, `localhost` inside the
container, and ports of the host that you opened with `--host-port`, as `host.docker.internal`. See
[The network filter](network.md).

## Move to a newer server

Change `PLAYWRIGHT_MCP_VERSION` in `addons/playwright/Dockerfile` and run
`devenv --build --with playwright`. The browser follows the server. Take a release that has been
public for at least two weeks: a fresh one can carry a compromised dependency that nobody noticed
yet.
