"""Run each feature that needs ``cryptography`` once, for real, on this platform.

The unit tests cover these features on the machines that run the suite. What
they cannot say is whether the installed binary wheel works on a platform the
suite does not run on -- Windows arm64 had no wheel at all until cryptography
51.0.0 -- so the platform smoke matrix runs this on every square.

Exits non-zero naming the first feature that failed.
"""
import pathlib
import sys
import tempfile
from typing import Callable, List, Tuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

_ACTIONS = '[["AC_screen_size"]]'
_SECRET = "smoke-vault-entry"


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _vault(root: pathlib.Path) -> None:
    from je_auto_control.utils.secrets.secret_store import SecretManager
    path = root / "vault.json"
    manager = SecretManager(path)
    manager.initialize("smoke-passphrase")
    manager.unlock("smoke-passphrase")
    manager.set("name", _SECRET)
    reopened = SecretManager(path)
    reopened.unlock("smoke-passphrase")
    _expect(reopened.get("name") == _SECRET, "the vault did not give the value back")
    _expect(_SECRET.encode("ascii") not in path.read_bytes(), "the vault file holds plain text")


def _action_encryption(root: pathlib.Path) -> None:
    from cryptography.fernet import Fernet
    from je_auto_control.utils.action_signing import cipher
    script = root / "encrypted.json"
    script.write_text(_ACTIONS, encoding="utf-8")
    key = Fernet.generate_key()
    encrypted = cipher.encrypt_action_file(script, key)
    _expect(b"AC_screen_size" not in pathlib.Path(encrypted).read_bytes(), "the encrypted file is plain text")
    restored = root / "restored.json"
    cipher.decrypt_action_file(encrypted, key, restored)
    _expect(restored.read_text(encoding="utf-8") == _ACTIONS, "decryption changed the action file")


def _key_pair_signing(root: pathlib.Path) -> None:
    from je_auto_control.utils.action_signing import asymmetric
    private, public, data = root / "key.pem", root / "key.pub", _ACTIONS.encode("utf-8")
    asymmetric.create_signing_keypair(private, public)
    sidecar = asymmetric.sign_envelope(data, private)
    key = asymmetric.verification_key(public, None)
    _expect(asymmetric.envelope_failure(sidecar, data, key) is None, "a good signature was refused")
    _expect(asymmetric.envelope_failure(sidecar, data + b" ", key) is not None, "a changed file was accepted")


def _acme_and_tls(root: pathlib.Path) -> None:
    from je_auto_control.utils.acme_v2 import client  # noqa: F401  # reason: the import is the check
    from je_auto_control.utils.remote_desktop import jpeg_recorder_encrypted  # noqa: F401  # reason: same
    from je_auto_control.utils.tls_acme import keys
    private = keys.generate_certificate_key(save_to=str(root / "cert.key"))
    _expect(bool(keys.generate_csr(private.private_key, common_name="smoke.invalid")), "no CSR was produced")


CHECKS: List[Tuple[str, Callable[[pathlib.Path], None]]] = [
    ("secret vault", _vault),
    ("action-file encryption", _action_encryption),
    ("Ed25519 key pair", _key_pair_signing),
    ("ACME, TLS keys and encrypted recording", _acme_and_tls),
]


def main() -> int:
    """Run every check in a scratch folder; return the number that failed."""
    import cryptography
    print("cryptography", cryptography.__version__, "on", sys.platform)
    failed = 0
    with tempfile.TemporaryDirectory(prefix="autocontrol-crypto-") as folder:
        for name, run in CHECKS:
            try:
                run(pathlib.Path(folder))
            except Exception as error:  # noqa: BLE001  # reason: report every feature, then fail
                failed += 1
                print(f"FAIL  {name}: {error!r}")
            else:
                print(f"ok    {name}")
    return failed


if __name__ == "__main__":
    sys.exit(main())
