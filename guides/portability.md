# Portability

After this guide you know what to change to run devenv on your system, and what nobody has tested.

devenv runs on Linux, and on Windows through WSL2 with Docker CE inside the distribution. macOS and
Podman are not tested; the launcher has branches or there are notes below for them.

## Requirements of the launcher

The launcher needs **bash 4.4 or newer**. An older bash is expected to stop at the last command of
the launcher, where it expands empty lists. This has not been tested on an old bash. The other
requirements are in [What you need](../README.md#what-you-need).

## Windows with WSL2

Use Docker CE **inside** the distribution, not Docker Desktop. Then `wsl --shutdown` leaves nothing
running in the background.

## macOS

The launcher has branches for macOS: it locks the project directory with Perl where `flock` is
missing, and it needs no GNU `readlink`. macOS ships bash 3.2, so install a newer bash and put it
first in `PATH`.

## SELinux

Docker's default setup needs nothing, also with SELinux enforcing, because docker does not label
containers. SELinux then adds no layer to the sandbox.

You need an extra setting with `"selinux-enabled": true` in `daemon.json`, and with Podman, where
labelling is on by default. Check your machine:

```bash
getenforce
docker info --format '{{json .SecurityOptions}}'
```

Then set this in `.env.local`:

```bash
DEVENV_MOUNT_SUFFIX=:z
```

`:z` labels a mount as shared, `:Z` as private to one container. The value must start with a colon.
It goes on the mounts of the project, the allowlist and the three folders of the owner panel. Empty
changes nothing. Nobody has tested this with labelling on. If it does not work, report it as a bug.

## Podman

Untested. The launcher calls `docker` by name, in more than ten places. So the simplest way is the
`podman-docker` package or a `docker` link to podman.

The launcher passes these flags to `docker run`: `--rm`, `-i`, `-t` (only in a terminal), `--init`,
`--name`, `--label`, `--hostname`, `-v`, `-e`, `--cap-add`, `--security-opt`, `--add-host`,
`--shm-size`, `--cpus`, `--memory`, `--memory-swap` and `--pids-limit`. Nobody has checked them with
Podman.

These things are likely to need attention:

- **User IDs with rootless Podman.** Rootless Podman maps your user to root in the container, and
  uid 1000 of the container to another uid. So your files look root-owned inside, and the agent
  cannot write `/app`. `--userns=keep-id:uid=1000,gid=1000` fixes this, and the launcher does not
  pass it.
- **The network filter.** It needs `--cap-add=NET_ADMIN` to work in the network of the container.
  With rootless Podman this depends on the network backend. Rootful Podman is the safer choice.
- **SELinux labels** are on by default with Podman: see [SELinux](#selinux).

## Kernel modules for the network filter

The filter needs the modules `ip_set` and `xt_set` in the kernel of your machine. A container has
no kernel of its own. The stock WSL2 kernel has them: `ip_set`, `xt_set` and `ip_set_hash_net` are
loaded there. Common desktop distributions have them too. To check, and to load them where they are
built as modules:

```bash
lsmod | grep ip_set
sudo modprobe -a ip_set xt_set
```

Without them the session does not start, and prints
`devenv: egress filter failed to apply; refusing to start.` `devenv --open` starts without the
filter.

## A session runs as uid 1000

A session runs as the user `node` of the image, uid 1000. Run devenv from an account with uid 1000,
the first account on most Linux systems and the default on WSL2.

With another uid, the files that the session creates in `/app` belong to uid 1000, and your own
files are often not writable for the agent. The variable `DEVENV_UID` does not help: the launcher
does not pass it.
