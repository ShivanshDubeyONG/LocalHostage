LocalHostage @VERSION@ for Windows (x64)
Compares your app on localhost with its deployed copy and shows where they differ.

START
  Double-click LocalHostage. The dashboard opens in your browser when it is ready, which can take half a
  minute the first time. The window that opens with it has to stay open. Close it to stop LocalHostage.

  Extract the whole ZIP first. LocalHostage does not work from inside it.
  The program is not code-signed. If Windows shows "Windows protected your PC", choose "More info" and
  "Run anyway". On PCs with Smart App Control turned on, Windows can block it without that choice.

CHECK YOUR APP
  1. Start your app, for example on http://localhost:5173
  2. On New check fill in Local URL, Live URL and Route, for example
       http://localhost:5173    https://your-app.example.com    /search
  3. Run comparison.
  A Quick Check opens one route on both sides. It does not type or click.

SAVE A FLOW
  When the bug needs typing or a click, double-click "Save a flow" and answer its questions. The flow is then
  on New check under Saved flows. It is a small text file you can edit.
  If your project already has a localhostage.yaml, drag the project folder onto LocalHostage. Its saved
  flows are listed instead.

WHERE THINGS ARE
  Runs:         %USERPROFILE%\LocalHostage\runs
  Saved flows:  %USERPROFILE%\LocalHostage
  Both stay on this PC. A run holds full URLs, screenshots and page text, so share only the shareable summary.
  To remove LocalHostage, delete the extracted folder, and the folder above if you do not need your runs.

COMMAND LINE
  LocalHostage.exe also takes the commands of the command line tool, for example
    LocalHostage.exe check --local http://localhost:5173 --live https://your-app.example.com --path /search

LICENSES
  LocalHostage is MIT licensed, see LICENSE.txt. It comes with Python (runtime\LICENSE.txt), Python packages
  (app\*.dist-info), Playwright and Node.js (app\playwright\driver) and Chrome Headless Shell
  (browsers\*\*\LICENSE.headless_shell), each under its own license.
