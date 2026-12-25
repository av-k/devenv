# Resource limits

After this guide you can choose the CPU, memory and process limits of a session and check that they
work.

Nothing is limited by default. A session may use every core and all the memory of the machine. Set
limits when you run a second agent, or when your own work has to stay fast. The variables and their
docker flags are in the [README](../README.md#resource-limits). Set them in `.env.local`, for
example for a machine with eight cores:

```bash
DEVENV_CPUS=4
DEVENV_MEMORY=8g
DEVENV_PIDS=1024
```

## CPU limits and `nproc`

`--cpus` limits the share of CPU time, not the number of cores that the container sees. Measured in
this image, on a machine with 16 cores:

| `docker run` | `nproc` | Node's `os.availableParallelism()` |
| --- | --- | --- |
| `--cpus=4` | 16 | 4 |
| `--cpus=2.5` | 16 | 2 |
| `--cpuset-cpus=0-1` | 2 | 2 |

Node sizes its worker pools correctly. `nproc` still reports all cores. A build that uses it, such
as `make -j$(nproc)` or `pytest -n $(nproc)`, starts too many jobs on a limited session. Give the
number of jobs yourself in such a project. devenv has no setting for `--cpuset-cpus`.

Prefer whole numbers: Node rounds the limit down, so `2.5` gives it the same as `2`.

## Memory and swap

With `DEVENV_MEMORY` alone, devenv sets no swap: `DEVENV_MEMORY_SWAP` defaults to the same value.
Docker's own default would allow the same amount again as swap on disk.

A program that goes over the limit is killed: exit code 137 and `Killed` in the output. To slow it
down instead, allow swap. `DEVENV_MEMORY_SWAP` is the **total** of memory and swap:

```bash
DEVENV_MEMORY=8g
DEVENV_MEMORY_SWAP=12g
```

This gives 8 GiB of memory and 4 GiB of swap. `-1` gives unlimited swap. The total cannot be below
`DEVENV_MEMORY`: the launcher refuses that before it starts anything.

## Processes

`DEVENV_PIDS` limits the number of processes and threads. A runaway install or test runner can then
stop only its own session, not your machine. A session that hits the limit fails with
`sh: 0: Cannot fork`.

## Checking that a limit is real

Docker accepts `--memory` on a system without the memory controller: it prints a warning, and the
limit does nothing. Check from inside, in a project directory with no running session:

```bash
devenv -- cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.swap.max
```

A number is a limit, and `max` means none. On cgroup v1 the files are
`/sys/fs/cgroup/memory/memory.limit_in_bytes` and
`/sys/fs/cgroup/memory/memory.memsw.limit_in_bytes`.
