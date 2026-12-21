# CI

`firmware.yml` is a GitHub Actions workflow that builds the firmware with
`arduino-cli` and runs the Python test suite.

It lives here instead of `.github/workflows/` on purpose: the token used to
create this repository has no `workflow` scope, so GitHub refuses pushes that
add files under `.github/workflows/`. To enable it:

1. create a token with the `workflow` scope (or use the GitHub web UI), and
2. move the file:

```bash
mkdir -p .github/workflows
git mv ci/firmware.yml .github/workflows/firmware.yml
git commit -m "ci: enable GitHub Actions"
git push
```

The workflow needs no secrets: it generates throwaway certificates with
`scripts/gen-certs.sh` before building, so the firmware's `certs.h` exists.
