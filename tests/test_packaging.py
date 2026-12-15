"""Guards for installer problems seen in earlier SyncX versions."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISS = (ROOT / "packaging" / "windows" / "syncx.iss").read_text()
WF = (ROOT / ".github" / "workflows" / "build.yml").read_text()
README = (ROOT / "README.md").read_text()


def test_regression_real_executable_installers_not_scripts():
    assert "[Setup]" in ISS and "ISCC.exe" in WF and "hdiutil create" in (ROOT / "packaging/macos/build_dmg.sh").read_text()
    assert "console=False" in (ROOT / "packaging" / "syncx.spec").read_text()
    assert not list(ROOT.glob("packaging/**/*.ps1")) and not list(ROOT.glob("packaging/**/*.bat"))


def test_regression_installer_launches_app():
    run = ISS.split("[Run]")[1].split("[")[0]
    assert re.search(r'Filename: "\{app\}\\SyncX.exe"; Description: .*Flags: postinstall nowait', run)
    assert "skipifsilent" not in run
    assert "--install-schedule" in run
    assert "--uninstall-schedule" in ISS


def test_regression_download_links_match_release_assets():
    names = set(re.findall(r"releases/latest/download/([\w.-]+)", README))
    assert names == {"GloriaSyncManager-Setup.exe", "GloriaSyncManager-mac-AppleSilicon.dmg", "GloriaSyncManager-mac-Intel.dmg"}
    for n in names:
        assert f"out/{n}" in WF, n


def test_versions_agree():
    from syncx import __version__
    assert f'version = "{__version__}"' in (ROOT / "pyproject.toml").read_text()
    assert f'SYNCX_VERSION: "{__version__}"' in WF
    assert f'"{__version__}"' in (ROOT / "packaging" / "syncx.spec").read_text()
