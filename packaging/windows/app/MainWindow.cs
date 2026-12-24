// The window: a short startup message, then the dashboard in WebView2. It shows the pages of its own dashboard only.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class MainWindow : Form
{
    const string RuntimePage = "https://developer.microsoft.com/microsoft-edge/webview2/consumer/";
    static readonly Color Paper = Color.FromArgb(0xdc, 0xe0, 0xc5), Olive = Color.FromArgb(0x2f, 0x43, 0x2a);
    const int WaitSeconds = 90;

    readonly string[] args;
    readonly Notice notice = new Notice(Paper, Olive);
    readonly Panel strip = new Panel();
    readonly Timer patience = new Timer { Interval = WaitSeconds * 1000 };
    Backend backend;
    WebView2 view;
    string dashboard = "";  // http://127.0.0.1:8000/, once the backend has said so

    public MainWindow(string[] args)
    {
        this.args = args;
        Text = "LocalHostage";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Paper;
        AutoScaleMode = AutoScaleMode.Dpi;
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(480, 400);
        Rectangle screen = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(Math.Min(LogicalToDeviceUnits(1280), screen.Width * 94 / 100), Math.Min(LogicalToDeviceUnits(860), screen.Height * 94 / 100));

        // the report file and the screenshots have no navigation of their own
        Button back = new Button { Text = "Back", Font = new Font("Segoe UI Semibold", 10.5f), ForeColor = Olive, FlatStyle = FlatStyle.Flat, Cursor = Cursors.Hand, Dock = DockStyle.Left, Width = LogicalToDeviceUnits(84) };
        back.FlatAppearance.BorderSize = 0;
        back.Click += delegate { if (view == null) return; if (view.CanGoBack) view.GoBack(); else view.CoreWebView2.Navigate(dashboard); };
        strip.Dock = DockStyle.Top;
        strip.Height = LogicalToDeviceUnits(38);
        strip.Visible = false;
        strip.Controls.Add(back);
        notice.Dock = DockStyle.Fill;
        Controls.Add(notice);
        Controls.Add(strip);
        patience.Tick += delegate { Fail("It did not answer within " + WaitSeconds + " seconds. Security software may be checking its files."); };
        Shown += delegate { Begin(true); };
    }

    // Starts everything, also after "Try again". Without WebView2 the dashboard can still open in the user's browser.
    async void Begin(bool inWindow)
    {
        CleanUp();
        notice.Say("Starting LocalHostage", "The first start can take a little longer.");
        Refresh();  // what follows can keep the window busy for seconds, and it would stay blank until then
        try
        {
            if (!Bundle.Complete) { Fail("Some of its files are missing. Install LocalHostage again. Your runs and saved flows stay."); return; }
            if (inWindow && !HasRuntime()) { SayNoRuntime(); return; }
            patience.Start();
            backend = new Backend();
            Backend started = backend;
            Task<bool> shown = inWindow ? OpenView() : Task.FromResult(true);
            started.Failed += delegate(string message) { Later(started, delegate { Fail(message); }); };
            started.BrowserProblem += delegate(string message) { Later(started, delegate { Fail(message, "Comparisons cannot run"); }); };
            started.Ready += delegate(string url) { Later(started, async delegate { if (await shown && started == backend) Show(url, inWindow); }); };
            started.Start(args, inWindow);
            await shown;
        }
        catch (Exception e) { Fail(e.Message); }
    }

    void Later(Backend from, Action what)
    {
        if (IsHandleCreated && !IsDisposed) BeginInvoke(new Action(delegate { if (from == backend) what(); }));
    }

    void Show(string url, bool inWindow)
    {
        patience.Stop();
        dashboard = url;
        if (inWindow) { view.CoreWebView2.Navigate(url); return; }
        OpenOutside(url);
        notice.Say("LocalHostage is open in your browser", "Keep this window open while you use it. Close it to stop LocalHostage.", new Choice("Open it again", delegate { OpenOutside(url); }), new Choice("Save a flow", delegate { SaveFlow(); }));
    }

    static bool HasRuntime()
    {
        try { return !string.IsNullOrEmpty(CoreWebView2Environment.GetAvailableBrowserVersionString()); }
        catch (WebView2RuntimeNotFoundException) { return false; }
    }

    void SayNoRuntime()
    {
        notice.Say("One Windows component is missing", "LocalHostage shows its window with Microsoft Edge WebView2, which is not on this PC. Get it from Microsoft, install it, then try again. Or use LocalHostage in your browser.",
            new Choice("Get WebView2 from Microsoft", delegate { OpenOutside(RuntimePage); }), new Choice("Try again", delegate { Begin(true); }), new Choice("Use my browser", delegate { Begin(false); }));
    }

    void Fail(string message, string title = null)
    {
        title = title ?? (dashboard == "" ? "LocalHostage could not start" : "LocalHostage stopped");
        CleanUp();
        notice.Say(title, message, new Choice("Try again", delegate { Begin(true); }), new Choice("Close", delegate { Close(); }));
    }

    async Task<bool> OpenView()
    {
        try
        {
            view = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = Paper, Visible = false };
            Controls.Add(view);
            view.BringToFront();
            string cache = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"LocalHostage\WebView2");
            await view.EnsureCoreWebView2Async(await CoreWebView2Environment.CreateAsync(null, cache));
        }
        catch (Exception e)
        {
            if (!IsDisposed && view != null) Fail("Microsoft Edge WebView2, which shows this window, did not start: " + e.Message);
            return false;
        }
        CoreWebView2 core = view.CoreWebView2;
        core.Settings.IsScriptEnabled = false;  // the dashboard has no scripts, and nothing else belongs here
        core.Settings.AreHostObjectsAllowed = core.Settings.IsWebMessageEnabled = core.Settings.AreDevToolsEnabled = false;
        core.Settings.IsStatusBarEnabled = core.Settings.IsPasswordAutosaveEnabled = core.Settings.IsGeneralAutofillEnabled = false;
        core.NavigationStarting += delegate(object sender, CoreWebView2NavigationStartingEventArgs e)
        {
            if (e.Uri == dashboard + "save-a-flow") { e.Cancel = true; if (e.IsUserInitiated) SaveFlow(); return; }
            if (IsOwn(e.Uri)) return;
            e.Cancel = true;
            if (e.IsUserInitiated) OpenOutside(e.Uri);
        };
        core.NewWindowRequested += delegate(object sender, CoreWebView2NewWindowRequestedEventArgs e)
        {
            e.Handled = true;
            if (IsOwn(e.Uri)) core.Navigate(e.Uri); else if (e.IsUserInitiated) OpenOutside(e.Uri);
        };
        core.DownloadStarting += delegate(object sender, CoreWebView2DownloadStartingEventArgs e) { e.Cancel = !IsOwn(e.DownloadOperation.Uri); };
        core.PermissionRequested += delegate(object sender, CoreWebView2PermissionRequestedEventArgs e) { e.State = CoreWebView2PermissionState.Deny; };
        core.SourceChanged += delegate { strip.Visible = core.Source.EndsWith(".html") || core.Source.EndsWith(".png"); };
        core.NavigationCompleted += delegate { if (view != null && !view.Visible && IsOwn(core.Source)) { view.Visible = true; notice.Visible = false; view.Focus(); } };
        core.ProcessFailed += delegate(object sender, CoreWebView2ProcessFailedEventArgs e)
        {
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) BeginInvoke(new Action(delegate { Fail("The window's view stopped working."); }));
            else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) core.Reload();
        };
        return true;
    }

    bool IsOwn(string address) { return dashboard != "" && address.StartsWith(dashboard, StringComparison.Ordinal); }

    // A console window with its questions. When it closes, New check shows the flow it saved.
    void SaveFlow()
    {
        Process tool = new Process { StartInfo = new ProcessStartInfo(Path.Combine(Bundle.Home, "LocalHostage-save-flow.exe")) { UseShellExecute = false }, EnableRaisingEvents = true };
        Backend from = backend;
        tool.Exited += delegate { tool.Dispose(); Later(from, delegate { if (view != null && view.CoreWebView2 != null && view.CoreWebView2.Source == dashboard) view.CoreWebView2.Reload(); }); };
        try { tool.Start(); }
        catch (Win32Exception e) { tool.Dispose(); MessageBox.Show("Save a flow could not be opened: " + e.Message + "\nInstall LocalHostage again. Your runs and saved flows stay.", "LocalHostage"); }
    }

    static void OpenOutside(string address)
    {
        Uri uri;
        if (!Uri.TryCreate(address, UriKind.Absolute, out uri) || (uri.Scheme != "https" && uri.Scheme != "http")) return;
        try { Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true }); }
        catch (Win32Exception) { MessageBox.Show("No browser could be opened for\n" + uri.AbsoluteUri, "LocalHostage"); }
    }

    public void ComeForward()
    {
        if (!IsHandleCreated) return;
        BeginInvoke(new Action(delegate
        {
            if (WindowState == FormWindowState.Minimized) ShowWindow(Handle, 9);  // SW_RESTORE, back to maximized if it was
            Activate();
            SetForegroundWindow(Handle);
        }));
    }

    void CleanUp()
    {
        patience.Stop();
        dashboard = "";
        Backend old = backend;
        backend = null;
        if (old != null) old.Dispose();
        WebView2 gone = view;
        view = null;
        if (gone != null) { Controls.Remove(gone); gone.Dispose(); }
        strip.Visible = false;
        notice.Visible = true;
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        Hide();
        CleanUp();
        base.OnFormClosed(e);
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        int paper = ColorTranslator.ToWin32(Paper), olive = ColorTranslator.ToWin32(Olive);
        DwmSetWindowAttribute(Handle, 35, ref paper, 4);  // title bar and its text, Windows 11 only; older ones ignore it
        DwmSetWindowAttribute(Handle, 36, ref olive, 4);
    }

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window, int command);
}
