# Microsoft Store submission

The free way to a Windows app without a certificate of my own: the Store signs the package. Requirements checked against learn.microsoft.com on 24 December 2026.

Status on 25 December 2026: 0.2.0 is submitted as package version 1.2.0.0 and in certification, according to Partner Center. The public Store does not list it. Sections 1 to 3 are what the submission was made from, sections 4 and 5 are what comes next.

## 1. Account and name

Done on 24 December 2026: the individual developer account is verified and the name LocalHostage is reserved as an MSIX app.

## 2. The package

| Partner Center, Product management, Product identity | Value | Option of `build_msix.py` |
|---|---|---|
| Package/Identity/Name | `ShivanshDubey.LocalHostage` | `--name` |
| Package/Identity/Publisher | `CN=915978D7-A473-496B-A5EE-2F5FE4A3DAC4` | `--publisher` |
| Package/Properties/PublisherDisplayName | `Shivansh Dubey` | `--publisher-name` |

```
venv\Scripts\python packaging\windows\build_msix.py --name ShivanshDubey.LocalHostage --publisher CN=915978D7-A473-496B-A5EE-2F5FE4A3DAC4 --publisher-name "Shivansh Dubey"
```

The three values are not secret, every installed copy shows them. The result is `dist\LocalHostage-<version>-windows-x64-store.msix`. It is not signed, the Store does that. The Store refuses a version that starts with 0, so 0.2.0 is 1.2.0.0 there and 1.0.0 will be 2.0.0.0.

The Store accepts one app per package ([Applications element](https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/uapmanifestschema/element-applications)), so the package has one Start menu entry. "Save a flow" opens from New check in the window.

Checked on 24 December 2026, sha256 `37da693db7486f9af9ab691840c4d1959285e506a98cb0a8861476f53d057616`:

- The file itself, not signed: the three values, one app, x64, version, block map, no names or paths of my PC in any file. Windows App Certification Kit 10.0.28000.3231: overall "warning", 22 of 24 tests pass. "High-DPI support" warns because the window sets its DPI awareness in `LocalHostage.exe.config`, where the kit does not look. "Blocked executables" is optional and names every program that can start another one, which this app has to do.
- A copy of it, signed with a throwaway certificate, in a freshly installed Windows 11 (build 26100, x64) in a virtual machine, as a user without administrator rights: install, open from Start, a failing comparison, the passing retest, "Save a flow" and its run, a restart of Windows, "Use my browser" without WebView2, uninstall. Runs and flows were still there afterwards.
- Source: the programs and the Python files are those of commit `c07573f`. I compared them on 25 December: the Python files are the same, and the three programs compiled again differ only in the build time and the build ID. The package also holds five old files that nothing loads (`run_lanes.py`, `run_trace.py` and three templates), left over in `build/lib` from earlier builds. Delete `build/lib` before the next build.
- Not tried: a second physical PC, Windows 10, and the package as the Store signs it.

Build it shortly before the upload: the Store wants a bundled Chromium that is at most two major versions behind.

## 3. The submission, page by page

Partner Center, Apps and games, LocalHostage, Start submission.

**Pricing and availability**

- Markets: all. Base price: **Free**. No trial, no sale.
- Audience: **Private audience** the first time, with a group that holds only my own Microsoft account. Then the app as the Store signs it can be installed and tried on a real PC before anybody else sees it. After a submission with Public audience the private one can no longer be chosen. When the private install works, submit again with Public audience.

**Properties**

- Category: Developer tools.
- Does the app access, collect or transmit personal information: Yes, because a check records what the pages show, on this PC only. Privacy policy: https://localhostage.onrender.com/privacy.html
- Website: https://localhostage.onrender.com/. Support contact: https://github.com/ShivanshDubeyONG/LocalHostage/issues

**Age ratings**

Only I can answer the questionnaire, it is a declaration in my name. What is true of the app: a developer tool with no accounts, chat, ads, purchases, location or content of its own. It opens the web addresses that the user enters.

**Packages**

Upload the `-store.msix`. Device family: Windows 10/11 Desktop only.

**Store listings, English (United States)**

Product name: LocalHostage

Description (the Store wants a dependency named at the start, and what an uninstall leaves behind)

```
Needs the Microsoft Edge WebView2 Runtime, which is part of Windows 11 and of most Windows 10 PCs.

LocalHostage shows why an app works on your PC but breaks after you deploy it.

Enter the address of your app on localhost and the address of the deployed copy. LocalHostage opens the same page on both in a real browser and compares what happened: page status, redirects, failed requests, browser errors and screenshots. The result names the clearest difference first and links to the evidence. After a fix, one click repeats the same check.

- Quick Check opens one route on both sides. Nothing to configure.
- Saved flows repeat typing and clicking and check the result.
- Every run is kept in History, with a full report you can open offline.
- A shareable summary leaves out addresses and page text.

Runs stay on your PC. There is no account, no ads and no analytics. A finding is a likely cause, not a proof. LocalHostage does not sign in to your app and does not read your server's logs.

Uninstalling removes the app. Your runs and saved flows stay in the LocalHostage folder of your user profile until you delete it.
```

Short description

```
Your app works on localhost and breaks after you deploy it. LocalHostage opens the same page on both sides in a real browser, shows what differs, and repeats the check after your fix.
```

Product features, one per field

```
Compares one route on localhost with the deployed copy
Shows page status, redirects, failed requests, browser errors and screenshots side by side
Names the clearest difference first and links to the evidence
Repeats the same check after a fix
Saves flows that type, click and check the result
Keeps every run on your PC, with a full report that opens offline
```

Screenshots, from `dist\store-listing` on my PC, outside git. They show the real window with example data. The captions:

1. `1-new-check.png`: Enter the local and the live address and one route
2. `2-result.png`: The clearest difference first, and what to look at next
3. `3-evidence.png`: The evidence of both sides
4. `4-retest.png`: The same check again after the fix

App tile icon, 300 x 300: `tile-300.png`. What's new stays empty for a first submission.

**Submission options**

Why does the app need `runFullTrust`?

```
LocalHostage is a desktop program. It starts its own local dashboard server and a bundled browser as child processes to open the user's two addresses and compare them, and it saves the results in the user's folder. This is not possible in an app container.
```

Notes for certification

```
No sign-in is needed. Open LocalHostage from Start, choose Demo gallery and run any demo: it compares two small example pages that the app serves on the same PC. For a check of your own, enter two web addresses under New check. "Save a flow" on that page opens a console window that asks for the steps to repeat. The app includes Python, Node.js and Chrome Headless Shell, which it uses for its own checks only. It installs no driver, service or browser extension. The window uses the Microsoft Edge WebView2 Runtime.
```

## 4. When it is approved for the private audience

The website, the README and GitHub stay as they are. The test, on Windows 11:

1. Close LocalHostage 0.1.0 if it is running, by closing its console window.
2. Sign in to the Microsoft Store app with the personal Microsoft account that is in the private group.
3. In Partner Center open Product management, Product identity, and use the link "URL if your app is only visible to certain people (requires authentication)". The normal link does not work for a private listing. Choose Get or Install.
4. In PowerShell, `Get-AppxPackage ShivanshDubey.LocalHostage | Format-List Version, SignatureKind, Status` should say 1.2.0.0, Store and Ok.
5. Open LocalHostage from the Start menu. It should open in its own window, with no browser tab, no console window and no "Windows protected your PC".
6. Choose Try a demo and run any of them. The result should open in the same window. Open its evidence.
7. On New check, look under Saved flows and choose Save a flow, or Save another if a flow is listed there. A console window should ask for a name. Close it.
8. Close LocalHostage and open it from Start again. The run should be listed under Demo runs in the Demo gallery.

If all of it works, make a new submission that only changes the audience to Public. It can go through certification again.

## 5. When the public listing is live

1. Install it from `https://apps.microsoft.com/detail/<Store ID>` with an account that is not in the private group. Repeat steps 4 to 8, run a check of a real app and retest it.
2. Put that address in `STORE` in `showcase/build.py`. The main button then leads to the Store. "Try the demo" stays beside it and the 0.1.0 ZIP is offered under "Your first check". Change the tests that expect the ZIP first in `tests/test_showcase.py` and `tests/test_showcase_browser.py`, and "Windows download" and "0.2.0" in the README.
3. Compare the file that was uploaded with the sha256 in section 2. If it is that file, the tag belongs on `c07573f`. If not, find its commit first.
4. Put the address in place of `STORE_LINK` in `docs/release-notes-0.2.0.md`, then publish the notes without files. The 0.1.0 release and its ZIP stay.

```
git tag v0.2.0 c07573f
git push origin v0.2.0
gh release create v0.2.0 --verify-tag --title "LocalHostage 0.2.0 for Windows" --notes-file docs/release-notes-0.2.0.md
```
