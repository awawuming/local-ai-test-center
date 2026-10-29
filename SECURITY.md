# Security Policy

## Local-only design

Local AI Test Center is designed to run on a single local machine:

- The web console binds only to `127.0.0.1`.
- There is no authentication or multi-user isolation.
- It is not intended to be exposed through a reverse proxy, tunnel, or public
  network interface.

Do not change the bind address or expose the port without adding authentication,
request-origin validation, and HTTPS. If you expose the console, you are
responsible for the resulting access and data exposure.

## Secrets and data

The project does not require API keys. Do not commit `.env` files, credentials,
private prompts, or model output containing sensitive data. Reports and logs are
generated locally and should be reviewed before sharing.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting or Security Advisory
feature for the repository. Do not open a public issue containing credentials,
private prompts, or an active exploit against a deployed instance.

Include:

- affected version or commit;
- reproduction steps;
- expected and actual behavior;
- any relevant logs with secrets removed.

This is a learning and portfolio project, so response times are best-effort.
