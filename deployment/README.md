# Deployment notes (agent-07)

The system is a single Python process that serves both the API and the static web
app from one origin. There is no database server (projects are files on disk) and
no external service.

## Requirements
- Python 3.11+, `gcc` once (to build the inert GL stub), and the packages in
  `implementations/agent-07/requirements.txt`.
- Linux x86-64 (tested on Debian/glibc 2.36). macOS should work the same way — the
  stub LD_PRELOAD mechanism differs there, so `bin/jewelforge` only sets
  `LD_LIBRARY_PATH` on Linux.
- No GPU, no display server, no browser required on the server.

## Local / development
```bash
cd implementations/agent-07
pip install -r requirements.txt
./bin/jewelforge serve            # 0.0.0.0:8000
```

The launcher:
1. creates `.runtime/glstub/libGL.so.1` from the undefined GL symbols of the OCCT
   toolkits (only on Linux, only once),
2. sets `LD_LIBRARY_PATH` and `PYTHONPATH`,
3. execs `python3 -m jewelforge ...`.

`LD_LIBRARY_PATH` is read by the dynamic loader at process start, so it cannot be
set from inside Python — that is why a launcher script exists.

## Production checklist (do not skip)
- [ ] Data directory on a backed-up volume: `JEWELFORGE_PROJECTS=/var/lib/jewelforge/projects`
- [ ] Run behind a reverse proxy with TLS; the app has **no authentication** and
      uploads customer photographs.
- [ ] Set a request size limit for image uploads at the proxy.
- [ ] Keep `JEWELFORGE_PROJECTS` out of the repository and out of public backups
      that are not access-controlled: it contains customer images and designs.
- [ ] Single worker. Project writes are file-based and not safe across multiple
      processes; scale vertically or shard by project prefix.
- [ ] Health probe: `GET /api/health` (checks the kernel self-test).
- [ ] Backups: copy `projects/` plus `jewelforge/materials/library.json` version.

## systemd unit (example)
```ini
[Unit]
Description=JEWELFORGE INDUSTRIAL
After=network.target

[Service]
Type=simple
User=jewelforge
WorkingDirectory=/opt/jewelforge/implementations/agent-07
Environment=JEWELFORGE_PROJECTS=/var/lib/jewelforge/projects
ExecStart=/opt/jewelforge/implementations/agent-07/bin/jewelforge serve
Restart=on-failure
# the GL stub is only needed at process start
Environment=LD_LIBRARY_PATH=/opt/jewelforge/implementations/agent-07/.runtime/glstub

[Install]
WantedBy=multi-user.target
```

## Known operational limits
- One process, no auth, no rate limiting: this is a workshop tool, not a
  multi-tenant SaaS.
- OCCT booleans on pavé rings take ~9 s of CPU per build; a 2-core box serves one
  concurrent build comfortably.
- The bundled viewer is an engineering view, not a marketing renderer: transmission
  is an approximation and there is no path tracing.
