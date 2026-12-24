"""Build the Windows installer: the files of the portable package, with a window of its own instead of a browser tab.

    venv\\Scripts\\python packaging\\windows\\build_installer.py [--keep-stage]

It writes dist\\LocalHostage-<version>-windows-x64-setup.exe and its .sha256. --keep-stage uses the files the last build
put together. The WebView2 SDK and Inno Setup are pinned by checksum and stay in build\\windows\\cache.

LOCALHOSTAGE_SIGN is the command that signs and timestamps one file, with $f for its path and " around paths with spaces.
It signs the three programs, the uninstaller and the setup; files of others keep their signatures. Without it the name ends in -unsigned.exe:
such a file is for testing and is not to be published.
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import build

INNO = ("https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe", "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0")
WEBVIEW = ("https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4443.33/microsoft.web.webview2.1.0.4443.33.nupkg", "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b")
WEBVIEW_FILES = ["lib/net462/Microsoft.Web.WebView2.Core.dll", "lib/net462/Microsoft.Web.WebView2.WinForms.dll", "build/native/x64/WebView2Loader.dll"]
PROGRAM = build.WORK / "program"  # what the installed app has beside the shared files
SIGN = os.environ.get("LOCALHOSTAGE_SIGN", "")


def add_program() -> None:
    shutil.rmtree(PROGRAM, ignore_errors=True)
    PROGRAM.mkdir(parents=True)
    with zipfile.ZipFile(build.fetch(*WEBVIEW)) as z:
        for name in WEBVIEW_FILES:
            (PROGRAM / name.rsplit("/", 1)[1]).write_bytes(z.read(name))
        (PROGRAM / "LICENSE-WebView2.txt").write_bytes(z.read("LICENSE.txt"))
    app = build.HERE / "app"
    references = [f"/r:{PROGRAM / name.rsplit('/', 1)[1]}" for name in WEBVIEW_FILES[:2]] + ["/r:System.Web.Extensions.dll"]
    build.compile_cs(PROGRAM / "LocalHostage.exe", [build.HERE / "Bundle.cs", *sorted(app.glob("*.cs"))], "/target:winexe", f"/win32manifest:{app / 'LocalHostage.manifest'}", f"/resource:{build.HERE / 'LocalHostage.ico'},LocalHostage.ico", *references)
    shutil.copyfile(app / "LocalHostage.exe.config", PROGRAM / "LocalHostage.exe.config")
    build.compile_cs(PROGRAM / "LocalHostage-cli.exe", [build.HERE / "Bundle.cs", build.HERE / "LocalHostage.cs"])
    build.compile_cs(PROGRAM / "LocalHostage-save-flow.exe", [build.HERE / "Bundle.cs", build.HERE / "SaveFlow.cs"])


def sign(file: Path) -> None:
    subprocess.run([part.strip('"').replace("$f", str(file)) for part in shlex.split(SIGN, posix=False)], check=True)


def signature(file: Path) -> str:
    """'Valid, CN=..., timestamped' as Windows sees it, or why not."""
    ask = "$s = Get-AuthenticodeSignature -LiteralPath $env:SIGNED_FILE; \"$($s.Status), $($s.SignerCertificate.Subject), $(if ($s.TimeStamperCertificate) {'timestamped'} else {'no timestamp'})\""
    # without PSModulePath, or Windows PowerShell started from PowerShell 7 looks for the wrong modules
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"} | {"SIGNED_FILE": str(file)}
    return subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, text=True, env=env).stdout.strip()


def inno() -> Path:
    """The compiler of Inno Setup, unpacked in the cache. Portable mode leaves nothing in the registry or the Start menu."""
    folder = build.CACHE / "inno"
    if not (folder / "ISCC.exe").is_file():
        build.run(build.fetch(*INNO), "/PORTABLE=1", "/CURRENTUSER", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NOICONS", f"/DIR={folder}")
    return folder / "ISCC.exe"


def make_setup() -> Path:
    name = f"LocalHostage-{build.version()}-windows-x64-setup{'' if SIGN else '-unsigned'}"
    values = {"Version": build.version(), "Stage": build.STAGE, "Program": PROGRAM, "Output": build.DIST, "SetupName": name}
    signing = ["/DSign", "/Srelease=" + SIGN.replace('"', "$q")] if SIGN else []
    build.run(inno(), "/Q", *(f"/D{k}={v}" for k, v in values.items()), *signing, build.HERE / "LocalHostage.iss")
    return build.DIST / f"{name}.exe"


def main(keep_stage: bool) -> None:
    if not keep_stage:
        build.stage()
    print("add_program...", flush=True)
    add_program()
    if found := build.problems(build.STAGE) + build.problems(PROGRAM):
        raise SystemExit("error: not packed:\n" + "\n".join(found[:20]))
    ours = [PROGRAM / f"{name}.exe" for name in ("LocalHostage", "LocalHostage-cli", "LocalHostage-save-flow")]
    if SIGN:
        for file in ours:
            sign(file)
    print("make_setup...", flush=True)
    setup = make_setup()
    build.write_checksum(setup)
    print(f"{setup}\n{setup.stat().st_size / 1e6:.0f} MB, sha256 {build.sha256(setup)}")
    states = {file.name: signature(file) for file in [*ours, setup]}
    print("\n".join(f"{name}: {state}" for name, state in states.items()))
    if SIGN and not all(s.startswith("Valid,") and s.endswith(", timestamped") for s in states.values()):
        for file in (setup, Path(f"{setup}.sha256")):
            file.unlink()  # its name would say that it is ready
        raise SystemExit("error: a file is not signed and timestamped with a certificate that Windows trusts. The setup was removed.")
    if not SIGN:
        print("Not signed, and the name says so. On the website it can only be shown with unsigned_preview=True (showcase/build.py).")


if __name__ == "__main__":
    main("--keep-stage" in sys.argv[1:])
