---
description: Open the Praukron dashboard; serve it on this machine by default
usage: /pkr-dashboard [static|stop] [--lang <code>]
---

# /pkr-dashboard

Open the project dashboard for the owner. The argument is empty, `static` or
`stop`; `--lang <code>` may follow empty or `static`, and you pass it to the
command unchanged, after the other options. Run every step from the project
root.

## No argument: serve and open

Start the server in the background and record its process, so that `stop`
finds this server and no other:

```sh
mkdir -p .praukron/runtime/serve
printf '*\n' > .praukron/runtime/serve/.gitignore
nohup .praukron/praukron dashboard --serve --open --port 0 > .praukron/runtime/serve/dashboard.log 2>&1 &
echo $! > .praukron/runtime/serve/dashboard.pid
```

`praukron dashboard --serve` renders the page, serves it on 127.0.0.1 at a
free port and opens it in the browser. Wait until the log holds the line
`Serving the dashboard at http://127.0.0.1:<port>/?token=<token>`, which can
take some seconds on a slow machine; check the log again rather than starting
another server. Then tell the owner:

- the address with its token, exactly as printed;
- that the server listens on 127.0.0.1 only, so the page is reachable only
  from this machine;
- that the token lets the page write the owner's answers: do not share the
  address or the token, or paste them anywhere;
- that `/pkr-dashboard stop` stops the server.

If `.praukron/runtime/serve/dashboard.pid` already names a running dashboard
server, report the address from its log instead of starting a second one. If
the log shows an error, report it; do not retry on another port.

## `static`

```sh
.praukron/praukron dashboard --open
```

This renders `.praukron/compiled/dashboard.html` and opens it, with no server
and no token. Report the path. Answering from the page needs the served form.

## `stop`

```sh
pid=$(cat .praukron/runtime/serve/dashboard.pid 2>/dev/null)
if [ -n "$pid" ] && ps -p "$pid" -o command= | grep -q 'dashboard --serve'; then
  kill "$pid"
fi
rm -f .praukron/runtime/serve/dashboard.pid .praukron/runtime/serve/dashboard.log
```

Stop only the process recorded there, and only while it is still a dashboard
server. Never stop a process found by its name or port: it may be the owner's
own. Report whether a server was stopped.

Where no POSIX shell is available, run the server command in a terminal the
host keeps open, report the same four points, and stop it there with Ctrl-C.
