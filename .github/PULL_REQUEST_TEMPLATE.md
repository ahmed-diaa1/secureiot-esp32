## What this changes

<!-- One paragraph. What the node, the broker or the OTA flow did before, and what it does now. -->

## Why

<!-- The attack this closes, the issue it fixes, or the gap in docs/STRIDE.md it fills. -->

Closes #

## Checks

- [ ] `python tests/run_tests.py` passes
- [ ] `python tests/test_ota_server.py` passes, if the OTA flow changed
- [ ] `arduino-cli compile --fqbn "esp32:esp32:esp32:PartitionScheme=min_spiffs" esp32-node01` succeeds, if the firmware changed
- [ ] No private key, real certificate or device secret is in the diff; only `scripts/gen-certs.sh` output belongs in a test run
- [ ] The README, `docs/STRIDE.md` or `docs/ATTACK-LAB.md` updated if the behaviour a reader relies on changed

## Security effect

<!-- What an attacker could do before this change that they cannot do after it, and what they can still do. -->
