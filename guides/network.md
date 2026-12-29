# The network filter

After this guide you can see what the filter blocked, fix a host that stops answering and open a
port of your machine to a session.

The network filter limits the *egress*, which means the outgoing traffic, of a session. The
[README](../README.md#network) says what it is for. [SECURITY.md](../SECURITY.md) says what it does
not stop.

## How the filter works

The filter reads `allowlist.txt` when a session starts. It resolves each domain to addresses and
keeps them. It takes literal IPv4 addresses and CIDR blocks as they are. A change of the file needs
no new build: start a new session. `DEVENV_ALLOWLIST_FILE` names another file. You can
[edit that one on the owner panel](owner-panel.md#edit-the-allowlist) and
[give it to open sessions](owner-panel.md#give-the-list-to-open-sessions).

Outgoing traffic is allowed to:

- `localhost` of the container;
- port 53 (UDP and TCP) of the resolvers of the container, for DNS: the IPv4 addresses after
  `nameserver` in its `/etc/resolv.conf` at the start. The start prints them as `devenv: DNS:`;
- answers to connections that the session opened;
- the addresses of the allowlist;
- the ports of your machine that you opened with `--host-port`.

Everything else is rejected. Outgoing IPv6 is closed completely, because the list is resolved to
IPv4 addresses only. IPv6 `::1` keeps working. A connection that comes in over IPv6 from outside
gets no answer, because the filter rejects the replies too. To reach an outside host over IPv6 you
have to edit `init-firewall.sh`. On a kernel without IPv6 this step is skipped. If `ip6tables`
cannot clear the IPv6 rules, it depends on the container. With a way out over IPv6, the session
does not start. Without one, it starts with a warning, and IPv6 is not filtered. If the rules are
cleared but a new one cannot be added, the session does not start.

## When a host does not resolve

A domain that gives no IPv4 address at the start is left out. The name can be wrong, DNS can fail,
or the host can have IPv6 only. The start says so:

```text
devenv: could not resolve: example.invalid
```

An entry of digits, dots and `/` that the filter cannot add is left out too: an IPv4 address or a
CIDR block that is not valid, and `0.0.0.0/0`. The start names all of them in one line:

```text
devenv: could not add address or range: 300.1.1.1 10.0.0.0/40
```

When no entry of the list can be used, the session does not start:

```text
devenv: allowlist resolved to nothing; refusing to apply an empty filter.
devenv: egress filter failed to apply; refusing to start.
```

Check the spelling and the DNS of your machine. `devenv --open` starts a session without the
filter; the allowlist file must still be there.

## Seeing what the filter rejected

A rejected connection fails in the container with "connection refused". To see which rule it met,
read the counters of the filter from the host. Each session has its own filter. List the sessions of
the project directory with their names:

```bash
docker ps --filter "label=devenv=$(pwd -P)"
```

`devenv sessions` lists them too. Then run this with the name of your session. The name below is an
example.

```bash
docker exec -u root devenv-shop-1a2b3c4d-claude-1 iptables -L OUTPUT -v -n --line-numbers
```

The column `pkts` counts the packets that each rule matched. Repeat the failing request and see
which line moves:

- the `REJECT` at the end: nothing let it through;
- the `match-set devenv-allow` line: the allowlist let it through;
- a line for one port: `--host-port` opened it.

Use `ip6tables` in place of `iptables` for IPv6. `ipset list devenv-allow` shows the addresses that
the list resolved to, at the start or when the panel last gave the session a list. Compare them
with `getent ahostsv4 github.com` in the session, with your own host name.

## The kernel log

The filter also writes a log line for some rejected packets: about 10 a minute for IPv4 and 10 for
IPv6, after a short first burst. The prefix is `devenv-deny:` (`devenv-deny6:` for IPv6). On the
host, `dmesg` and `journalctl -k` show nothing by default, because the kernel drops the log of a
container. To see it, switch this on for all containers of the machine:

```bash
sudo sysctl -w net.netfilter.nf_log_all_netns=1
sudo journalctl -kf | grep devenv-deny
```

Set it back to `0` when you are done. It does not survive a reboot unless you write it to
`/etc/sysctl.d`.

## A host that stops answering

The list is resolved once, at the start. Large content networks change their addresses, so a host
that worked can be refused later in a long session. This happens with `github.com` too. To resolve
the list again, start a new session. With a list of your own you can also press
**Apply to open sessions** [on the owner panel](owner-panel.md#give-the-list-to-open-sessions).

For a service that publishes its address ranges, add the ranges to `allowlist.txt` as CIDR blocks.
GitHub publishes its ranges at `https://api.github.com/meta`. Take the `web`, `api` and `git`
entries. Add only ranges that the service owns: a block of a cloud provider holds other tenants too.

## Opening a port of your machine

A dev server, a database or an API on your machine is blocked like any other address.
`--host-port` opens one TCP port of your machine for one session:

```bash
devenv --host-port 3000 claude
devenv --host-port 3000 --host-port 27017 claude
```

In the session the machine is `host.docker.internal`, for example
`http://host.docker.internal:3000`. At the start the launcher prints the open ports.

- A port is a number from 1 to 65535, without a leading zero.
- The filter opens TCP to that port on the gateway address of the container, and nothing else. It
  opens no UDP port. Port 53 of the resolvers stays open for DNS.
- There is no setting in `.env.local`: you choose this for each session.
- With `--open` there is no filter to open, and the launcher says so. `host.docker.internal` is
  still added.
- Do not add the address of your machine to `allowlist.txt`. The list matches addresses, not ports,
  so it would open every service on your machine.

With the filter on, the session does not start when it cannot find a safe address for your
machine: no entry for `host.docker.internal`, two different addresses, or an address that is not
private. The address comes from the `/etc/hosts` file of the container, never from DNS.

## The service has to listen where the container can reach it

Traffic from the container arrives on the docker bridge, not on the loopback of your machine. **A
service that listens only on `127.0.0.1` cannot be reached**, with the port open or not.

- A process that you run yourself: make it listen on `0.0.0.0` (for example `--host 0.0.0.0`). This
  also opens it to your local network.
- A service in docker on your machine: keep the loopback port and add one on the bridge address. It
  is then not open to your whole local network, but every container and every machine with a route
  to that address can reach it:

  ```bash
  docker run -p 127.0.0.1:27017:27017 -p 172.17.0.1:27017:27017 mongo
  ```

  ```yaml
  # compose
  ports:
    - "127.0.0.1:27017:27017"
    - "172.17.0.1:27017:27017"
  ```

  `172.17.0.1` is the address of the default bridge. If yours differs, the `host access:` line at
  the start of the session shows the one in use. Give the service a password. It does not stop
  with the session: stop it yourself.

If the port is open and the service listens on the right address, and the connection still times
out, check the firewall of your machine (firewalld, ufw). Traffic from the bridge to your machine
goes through it.
