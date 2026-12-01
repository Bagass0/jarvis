from dataclasses import dataclass

from smbprotocol import exceptions as smb_errors

from app.api.routes.sources import _clean_folders
from app.core.crypto import decrypt, encrypt
from app.services import sync


def test_password_encryption_roundtrip() -> None:
    token = encrypt("m0t de passe é")
    assert "m0t" not in token
    assert decrypt(token) == "m0t de passe é"
    assert decrypt("pas-un-jeton") is None


def test_unc_paths() -> None:
    conn = sync.Connection("192.168.1.20", "Documents", "jarvis", "x")
    assert conn.unc() == r"\\192.168.1.20\Documents"
    assert conn.unc("2025/Salon X/") == r"\\192.168.1.20\Documents\2025\Salon X"


def test_folders_are_cleaned_and_deduplicated() -> None:
    assert _clean_folders(["2024", "2024/Salon X", "/Clients/", "..", "Clients\\A"]) == ["2024", "Clients"]
    assert _clean_folders([]) == []


def test_errors_are_explained() -> None:
    conn = sync.Connection("nas.local", "Docs", "u", "p")
    assert "Identifiant" in sync.explain(smb_errors.LogonFailure(), conn)
    assert "« Docs »" in sync.explain(smb_errors.BadNetworkName(), conn)
    wrapped = smb_errors.SMBOSError(smb_errors.NtStatus.STATUS_OBJECT_NAME_NOT_FOUND, "x")
    assert sync.explain(wrapped, conn) == "Dossier introuvable sur le NAS."
    assert "« Docs »" in sync.explain(wrapped, conn, share_root=True)
    unreachable = sync.explain(OSError("timed out"), conn)
    assert "injoignable" in unreachable and "adresse IP" in unreachable


@dataclass
class FakeStat:
    st_size: int
    st_mtime: float


class FakeEntry:
    def __init__(self, name: str, is_dir: bool, size: int = 10) -> None:
        self.name, self._dir, self._size = name, is_dir, size

    def is_dir(self) -> bool:
        return self._dir

    def stat(self) -> FakeStat:
        return FakeStat(self._size, 1_700_000_000.0)


def test_scan_skips_system_folders_and_unsupported_files(monkeypatch) -> None:  # noqa: ANN001
    tree = {
        r"\\nas\Docs": [FakeEntry("2025", True), FakeEntry("#recycle", True), FakeEntry("@eaDir", True)],
        r"\\nas\Docs\2025": [
            FakeEntry("devis.pdf", False, 1234),
            FakeEntry("~$devis.docx", False),  # fichier temporaire d'Office
            FakeEntry("photo.jpg", False),
            FakeEntry("Archives", True),
        ],
        r"\\nas\Docs\2025\Archives": [FakeEntry("hotels.xlsx", False)],
    }

    def scandir(path: str):  # noqa: ANN202
        if path not in tree:
            raise smb_errors.AccessDenied()
        return iter(tree[path])

    monkeypatch.setattr(sync.smbclient, "scandir", scandir)
    result = sync.scan(sync.Connection("nas", "Docs", "u", "p"), [])
    assert result.files == {
        "2025/devis.pdf": (1234, 1_700_000_000.0),
        "2025/Archives/hotels.xlsx": (10, 1_700_000_000.0),
    }
    assert result.unsupported == 1
    assert result.errors == []

    # Dossier choisi devenu illisible : noté en erreur (et la synchronisation ne retire alors rien)
    result = sync.scan(sync.Connection("nas", "Docs", "u", "p"), ["Inexistant"])
    assert result.files == {}
    assert len(result.errors) == 1 and "Accès refusé" in result.errors[0]
