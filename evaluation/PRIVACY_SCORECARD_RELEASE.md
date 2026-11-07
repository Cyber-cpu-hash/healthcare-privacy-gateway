# Tested release and replay

The application snapshot is commit `8192762d4d7f5b8164dc1c17e5f6947b620204d0`.

The `privacy-scorecard-2026-11-06` tag includes the evaluation and results. The release review matched 72 files after normalizing line endings: all 49 live application/static files, the ten SQL migration files, requirements, six installed service/timer/socket units, four gateway service drop-ins, and two Nginx configurations. All 49 application files also matched the isolated evaluation copy. The runtime was Python 3.12.3 with pypdf 6.18.0. The model digest is in the results file.

## Repeat the evaluation

1. Check out the tag. Use the existing EC2 deployment procedures for the application, database and protected document socket. Restore operator-managed secrets through the protected server configuration. The tag contains application and deployment files. Actual secrets, database contents, hardware, OS state and model weights require separate recovery arrangements. This rehearsal verified the deployed snapshot and exercised its interfaces. A fresh-instance restore remains untested.
2. On a separate evaluation copy, include `app/`, `tests/` and `evaluation/`. Use the same virtual environment and gateway service account. Run under a transient systemd service with `IPAddressDeny=any`, `IPAddressAllow=localhost`, `ProtectSystem=strict`, `ProtectHome=true`, `NoNewPrivileges=true`, and `LimitCORE=0`. Enable access to the existing document socket. Provide a writable, temporary results directory and a copy of the gateway public-suffix cache under `XDG_CACHE_HOME`. Load only the non-secret model configuration. The harness creates its own tester key in memory.
3. From the evaluation root run the three commands below, substituting the evaluation virtual environment for `python`. Only the first two cohorts belong in the primary totals. The third records diagnostic replays separately. The scorer persists case metadata and exposure labels, and keeps captured payloads in memory.

    ```sh
    python -m evaluation.privacy_scorecard /run/gateway-scorecard/release.json release
    python -m evaluation.privacy_scorecard /run/gateway-scorecard/corpus.json corpus
    python -m evaluation.privacy_scorecard /run/gateway-scorecard/followup.json followup
    ```

4. Compare expected routing, actual mock dispatches, leaked identifier types, and retained clinical phrases. An error or missing result requires investigation and does not count as a successful block. Hold the model digest and policy fixed when comparing later changes. Use fresh held-out examples for the next iteration.
