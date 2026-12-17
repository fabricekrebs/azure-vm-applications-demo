"""Generate ephemeral backend configuration from trusted workflow configuration variables."""
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
mapping = {
    "resource_group_name": "TF_STATE_RESOURCE_GROUP", "storage_account_name": "TF_STATE_STORAGE_ACCOUNT",
    "container_name": "TF_STATE_CONTAINER", "key": "TF_STATE_KEY",
}
values = {}
for key, variable in mapping.items():
    if not os.environ.get(variable):
        raise SystemExit(f"Remote backend is mandatory in Actions: missing {variable}")
    values[key] = os.environ[variable]
values.update(use_azuread_auth=True, use_oidc=True)
(root / "infrastructure/backend.auto.tf.json").write_text(
    json.dumps({"terraform": {"backend": {"azurerm": values}}}, indent=2) + "\n")
