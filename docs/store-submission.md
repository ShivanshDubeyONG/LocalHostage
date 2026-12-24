# Microsoft Store submission

The free way to a Windows app without a certificate of my own: the Store signs the package. Requirements checked against learn.microsoft.com on 24 December 2026. Nothing has been submitted.

## 1. Account and name (only I can do this)

1. Open an individual developer account at https://storedeveloper.microsoft.com. No fee; it asks for a government ID and a selfie.
2. In Partner Center reserve the name LocalHostage as an MSIX app.
3. Copy the three values under Product management, Product identity.

## 2. The package

| Partner Center field | Option of `build_msix.py` |
|---|---|
| Package/Identity/Name | `--name` |
| Package/Identity/Publisher (starts with `CN=`) | `--publisher` |
| Package/Properties/PublisherDisplayName | `--publisher-name` |

```
venv\Scripts\python packaging\windows\build_msix.py --name <..> --publisher <CN=..> --publisher-name <..>
```

Upload `dist\LocalHostage-<version>-windows-x64-store.msix`. It is not signed, the Store does that. The Store refuses a version that starts with 0, so 0.2.0 is 1.2.0.0 there and 1.0.0 will be 2.0.0.0.

The test package (same files, made-up identity) was tried on 24 December 2026 in a freshly installed Windows 11 (build 26100, x64) in a virtual machine, as a user without administrator rights: install, open from Start, a failing comparison, the passing retest, Save a flow, a restart of Windows, history, the notice without WebView2 and "Use my browser", uninstall. Not tried: a second physical PC, Windows 10, and the package as the Store signs it.

Build it shortly before the upload: the Store wants a bundled Chromium that is at most two major versions behind.

## 3. First submission: Private audience

Under Pricing and availability choose Private audience and add only my own Microsoft account. Then the Store-signed app can be installed and tried on a real PC before anybody else sees it. A product that was public once cannot go back to private, so this comes first. Afterwards submit again with Public audience.

- Price: free. Category: Developer tools.
- Privacy policy: https://localhostage.onrender.com/privacy.html (always required for desktop apps).
- Website: https://localhostage.onrender.com/. Support: https://github.com/ShivanshDubeyONG/LocalHostage/issues
- Age rating: answer the questionnaire in Partner Center. The app has no accounts, chat, ads or purchases. It opens the web addresses that the user enters.
- Screenshots: PNG, at least 1366 x 768, one is required and four are recommended. App tile icon: 300 x 300. Four pictures of the real window with example data and the tile are in `dist\store-listing` on my PC, outside git.

**Why does the app need `runFullTrust`?**
LocalHostage is a desktop program. It starts its own local dashboard server and a bundled browser as child processes to open the user's two addresses and compare them, and it saves the results in the user's folder. This is not possible in an app container.

**Notes for certification**
No sign-in is needed. Open LocalHostage from Start, choose Demo gallery and run any demo: it compares two small example pages that the app serves on the same PC. For a check of your own, enter two web addresses under New check. The app includes Python, Node.js and Chrome Headless Shell, which it uses for its own checks only. It installs no driver, service or browser extension. The window uses the Microsoft Edge WebView2 Runtime.

**Description** (the Store wants a dependency named at the start, and what an uninstall leaves behind)
Needs the Microsoft Edge WebView2 Runtime, which is part of Windows 11 and of most Windows 10 PCs.

LocalHostage shows why an app works on your PC but breaks after you deploy it.

Enter the address of your app on localhost and the address of the deployed copy. LocalHostage opens the same page on both in a real browser and compares what happened: page status, redirects, failed requests, browser errors and screenshots. The result names the clearest difference first and links to the evidence. After a fix, one click repeats the same check.

- Quick Check opens one route on both sides. Nothing to configure.
- Saved flows repeat typing and clicking and check the result.
- Every run is kept in History, with a full report you can open offline.
- A shareable summary leaves out addresses and page text.

Runs stay on your PC. There is no account, no ads and no analytics. A finding is a likely cause, not a proof. LocalHostage does not sign in to your app and does not read your server's logs.

Uninstalling removes the app. Your runs and saved flows stay in the LocalHostage folder of your user profile until you delete it.

## 4. After the public listing is live

1. Install it from the listing on a PC without LocalHostage. Open it from Start, run a check, retest, restart, uninstall.
2. Put the address of the listing in `STORE` in `showcase/build.py`. The button on the website then leads to the Store and the ZIP becomes the second choice.
