LocalHostage is a Windows app with its own window now. This is an unsigned preview.

1. Download `LocalHostage-0.2.0-windows-x64-setup-unsigned.exe` below and run it. It installs for your user only and asks for no administrator password.
2. Open LocalHostage from the Start menu.
3. Start your app, then enter its local address, the live address and a route on New check.

New since 0.1.0:

- **Its own window.** The dashboard opens in LocalHostage instead of a browser tab, and there is no console window to keep open. Closing the window stops it.
- **Start menu.** There is no ZIP to extract. Uninstall it under Installed apps. Your runs and saved flows stay in `%USERPROFILE%\LocalHostage`, the folder 0.1.0 used.
- **Save a flow** is in the Start menu and on New check, for bugs that need typing or a click.

The checks and reports are those of 0.1.0.

The setup is not code-signed. On a clean Windows 11, Edge held the download back because it "isn't commonly downloaded". If you trust it, choose Keep in the … menu beside it, then Show more and Keep anyway. Downloaded with Chrome, SmartScreen showed "Windows protected your PC" with an unknown publisher when it was opened: More info, then Run anyway. The setup window can then take half a minute to appear, while Windows scans the file. A PC with Smart App Control on may block it.

Needs 64-bit Windows 10 or 11 and the Microsoft Edge WebView2 Runtime, which is part of Windows 11. If it is missing, LocalHostage says so and offers your browser instead.

This exact file was tested on 25 December 2026, on a freshly installed Windows 11 (build 26100) in a virtual machine as a standard user, and on my own Windows 11 PC with an empty user folder: install, open from Start, a failing comparison and its evidence, the passing retest, a saved flow, and uninstall. The runs and the flow were still there afterwards. Not tested: Windows 10 and a second physical PC.

Built from commit `3cc727c`. SHA-256 of the setup, 146,684,858 bytes:

```
80a954dbd7b9535a193423ee2ba4e28e55682d78def426b7aeec478ab66fa07d
```

The [portable 0.1.0 ZIP](https://github.com/ShivanshDubeyONG/LocalHostage/releases/tag/v0.1.0) stays available. It opens the dashboard in your browser and is not signed either.

Not in this version: code signing, logins, a recorder, and packages for other systems. "Known limits" in the README has the rest.
