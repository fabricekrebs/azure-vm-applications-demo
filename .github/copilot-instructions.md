# Catalog invariants

- GitHub governs definitions and approval; Azure Compute Gallery stores deployable artifacts.
- Never provision, publish, deploy to VMs or destroy without explicit operator authorization.
- Published versions are immutable. Changes to release inputs require increasing gallery versions.
- Never fabricate installer versions, hashes, signatures, command-line options or Azure API fields.
- Fail closed on placeholders, digest mismatch, unknown source, unknown Azure state or incomplete replication.
- SSMS 22 requires an approved complete offline layout. Never package only its online bootstrapper.
- Keep shared workflow logic generic. Add sources through the reviewed source policy.
- Keep application binaries, credentials, Terraform state and generated packages out of Git.
- Use Windows PowerShell 5.1-compatible guest scripts and verify installer completion.
- Run `python -m pytest -q`, PowerShell parser checks, `terraform fmt -check` and `terraform validate`.
- Do not claim a mocked test or static validation proves a live Azure or guest installation succeeded.
