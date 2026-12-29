# Writing an add-on

After this guide you can add your own tools to the image, for the sessions that ask for them.

An *add-on* is a folder `addons/<name>/` with its own `Dockerfile`. It builds an image on top of
the base image. A session gets it only when you name it with `--with`. See
[Add-ons](../README.md#add-ons) in the README for how to use them.

## A first add-on

This add-on installs the `tree` command. Create `addons/tree/Dockerfile` in the folder of devenv:

```dockerfile
ARG BASE_IMAGE=devenv:local
FROM ${BASE_IMAGE}
RUN apt-get update \
    && apt-get install -y --no-install-recommends tree \
    && rm -rf /var/lib/apt/lists/* \
    && echo "tree:   $(tree --version)" >> /opt/devenv/versions.txt
```

Then build it and start a shell on it:

```bash
devenv --build --with tree
devenv --with tree bash
```

## Rules for the Dockerfile

- **Start with `ARG BASE_IMAGE=devenv:local` and `FROM ${BASE_IMAGE}`.** The launcher always passes
  the image to build on. The default only gives a plain `docker build` of the folder a valid
  `FROM`.
- **The build context is the folder of the add-on.** `COPY` sees its files and nothing else: no
  files of the repository and no `.env.local`.
- **The build runs as root; the session does not.** The base image ends as root, and the start
  script needs root to apply the network filter. Do not set `USER` and do not change `ENTRYPOINT`.
- **Install everything at build time.** A session runs behind the network filter, so a download at
  run time fails, or needs its hosts in the allowlist of everyone.
- **Set `HOME=/root` for steps that write to `$HOME`.** The base sets `HOME=/home/node` for later
  stages. A tool that runs as root, such as npm, would leave root-owned files in the home of the
  session.
- **Put commands into `/opt/devenv/bin`**, root-owned and read-only. That folder is first in the
  `PATH` of the image. A program in the session can put another folder before it for its commands.
  The writable Python environment of the session comes before `/usr/local/bin`, so a command that
  wraps another must call it by its full path.
- **If you change `PATH`, write `/etc/profile.d/devenv-path.sh` again.** A login shell takes its
  `PATH` from that file.
- **Append to `/opt/devenv/versions.txt`**, so that `devenv --versions --with tree` shows what your
  add-on installed.

## Names and tags

A name is made of lowercase letters, digits and `-`, and starts with a letter or digit. It has no
`/` and no `.`. You can repeat `--with`. The names are sorted and repeated names dropped, so the
same set of add-ons is the same image. The tag is the tag of the base image with each name after
`_`:

```text
devenv:local                  base
devenv:local_playwright       --with playwright
devenv:local_a_b              --with a --with b
devenv:local_a-b              --with a-b
```

## What the build does

`--build --with tree` builds the base image like a plain `--build`, then each add-on on top of the
one before. `--update --with tree` installs the latest agents in the base image and builds the
add-ons again on it.

When the base image changes and an add-on does not, the session still starts and prints a warning.
See [Add-ons](../README.md#add-ons).

## `run.conf`

An add-on that needs something from `docker run` says so in `addons/<name>/run.conf`:

```ini
# comments and blank lines are ignored; spaces around key and value are trimmed
shm_size=1g
add_host=db.local:host-gateway
```

| Key | docker flag | Value |
| --- | --- | --- |
| `shm_size` | `--shm-size` | A whole number with an optional unit, such as `1g` or `512m` |
| `add_host` | `--add-host` | A host name, then `:host-gateway` |

- `shm_size` can stand once in a file. When several add-ons set it, the largest wins, and the
  launcher says which add-on set it.
- `add_host` can stand many times. It names the host of your machine and opens no port: for that use
  `--host-port`. You cannot give an address in place of `host-gateway`.
- `run.conf` is not a list of docker flags. Only these two keys exist.

The launcher reads the file as data and never runs it. An unknown key, a bad value, a line without
`=` or a second `shm_size` is an error. The message names the add-on, the line number and the line,
and everything stops before docker is called, also `--build` and `--update`.

At the start of a session, the launcher says what the add-ons add:

```text
devenv: add-ons this session: playwright (image devenv:local_playwright)
devenv: add-on 'playwright' adds: --shm-size=1g
```
