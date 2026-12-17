# Validation evidence and remaining acceptance checks

Verification date: **2026-12-17**. Tests use synthetic installer bytes and mocked
Azure operations unless explicitly labeled a real vendor-download check.
Unit tests do not use live Azure credentials. No VM installation was performed.

**Current local result: 86 tests passed.** Terraform formatting/validation,
Windows PowerShell 5.1 parsing, and strict manifest validation passed. The SSMS
manifest contains an operator-supplied digest; matching it against the release
runner's complete offline layout remains unverified.

## Executed locally

- Python unit tests cover valid Chrome and approved-layout SSMS manifests; missing
  fields; invalid OS/architecture/version/checksum; unknown/credentialed/encoded
  sources; redirect rejection; duplicate YAML keys/identities; script references;
  increasing version requirements for application/shared changes; multi-commit
  change detection and unchanged/docs-only ranges.
- Packaging tests cover reproducible ZIP bytes, separate run metadata, unsafe paths,
  unexpected ZIP contents, bad package hashes and wrong Git commit provenance.
- Mocked Azure tests cover same-commit publication idempotency, conflicting
  provenance, adoption refusal, altered commands despite matching tags, API
  failure, missing/failed/incomplete replication, timeout and interrupted receipt
  recovery. They do **not** prove Azure accepts the API requests.
- Cleanup tests cover dry-run default, exact-resource confirmation, refusal of
  unrelated ownership and single-version deletion without deleting the record.
- Workflow tests cover full-SHA action pins, unprivileged PRs, opt-in protected-main
  publication and dispatch-only infrastructure apply.
- Official Chrome MSI downloaded and SHA256/signature/MSI ProductVersion and
  ProductCode checked. A real Chrome ZIP was built/verified with the packaging
  functions in local engineering mode. It is not a committed release or a
  published Azure artifact; the release CLI additionally requires committed inputs.
- Official current SSMS `22.13.2` bootstrapper resolved to a pinned direct URL;
  SHA256, Microsoft signature and ProductVersion checked. Full SSMS layout
  acquisition was **not executed**.
- Windows PowerShell **5.1** syntax parser checked all PowerShell scripts.
  Packaging-host Authenticode verification uses PowerShell 7; guest syntax remains
  5.1-compatible. No claim is made about guest execution from syntax checks alone.
- Terraform initialized with AzureRM **5.16.0**, AzAPI **2.14.0** and Random
  **3.9.1**. Formatting and `terraform validate` passed without a backend.
  Provider lock hashes include Windows AMD64 and Linux AMD64.
- GitHub Actions definitions checked with actionlint **1.7.12**.
- Repository hygiene checked; no installer binaries, keys or Terraform state are
  committed by this implementation.
- GitHub main ruleset **29814079** was applied during initial setup. The current
  private repository receives HTTP 403 when reading the ruleset or checking
  effective rules on `main`; re-establish and verify enforcement before merging.
- The remote state backend and catalog foundation were deployed in Sweden
  Central. Azure confirmed the gallery, publisher federation and private staging
  container. Live GitHub OIDC and staging access as the publisher are unverified.

Run the current checks:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\check-repository.py
.\.venv\Scripts\python.exe scripts\validate-manifest.py --allow-placeholders
terraform -chdir=infrastructure fmt -check -recursive
terraform -chdir=infrastructure init -backend=false -input=false -lockfile=readonly
terraform -chdir=infrastructure validate
```

Strict `validate-manifest.py` **intentionally fails** while the SSMS layout digest
is a placeholder. The inspection-mode success is not a release approval.

## Remaining operator acceptance checklist

- [ ] Reproduce the complete SSMS offline layout and verify its approved digest.
- [ ] Confirm selected SSMS release support policy and vendor licensing.
- [ ] Configure and test publication/provisioning OIDC with the actual GitHub subject.
- [ ] Configure environment reviewers and main-only deployment branch controls.
- [ ] PR workflow execution, independent approval and protected merge.
- [ ] Chrome and SSMS release CLI builds from committed approved inputs.
- [ ] Private storage upload and gallery managed-identity ingestion in Sweden Central.
- [ ] Both Azure definitions/versions, exact commands/tags and all region replicas.
- [ ] Same-commit rerun produces no conflicting version and preserves evidence.
- [ ] Optional authorized guest install/detect/idempotency/update/reboot/removal tests.
- [ ] Authorized cleanup rehearsal and evidence export.

Until these checks are completed, describe the repository as **implemented and
locally checked**, not Azure-verified or ready for an unrehearsed live publication.
