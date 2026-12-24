// LocalHostage.exe of the installed app: one window with the dashboard in it. Compiled by build_installer.py.
using System;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("LocalHostage")]
[assembly: AssemblyProduct("LocalHostage")]
[assembly: AssemblyCopyright("Shivansh Dubey, MIT license")]
[assembly: AssemblyVersion("@VERSION@.0")]
[assembly: AssemblyFileVersion("@VERSION@.0")]
// csc does not add this. Without it .NET ignores DpiAwareness in the .config, and the window is blurry on a scaled display.
[assembly: TargetFramework(".NETFramework,Version=v4.7.2")]

static class Program
{
    const string Name = "LocalHostage.App";  // LocalHostage.iss waits for this mutex too

    [STAThread]
    static int Main(string[] args)
    {
        AppDomain.CurrentDomain.UnhandledException += delegate(object sender, UnhandledExceptionEventArgs e)
        {
            MessageBox.Show("LocalHostage stopped because of an error of its own. Open it again. If that does not help, install it again. Your runs and saved flows stay.\n\n" + ((Exception)e.ExceptionObject).Message, "LocalHostage");
            Environment.Exit(1);
        };
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool first;
        using (Mutex running = new Mutex(true, Name, out first))
        using (EventWaitHandle show = new EventWaitHandle(false, EventResetMode.AutoReset, Name + ".Show"))
        {
            if (!first)
            {
                AllowSetForegroundWindow(-1);  // only the program the user just started may hand over the foreground
                show.Set();
                if (args.Length > 0) MessageBox.Show("LocalHostage is already open. Close it, then open this folder again.", "LocalHostage");
                return 0;
            }
            using (MainWindow window = new MainWindow(args))
            {
                RegisteredWaitHandle waiting = ThreadPool.RegisterWaitForSingleObject(show, delegate { window.ComeForward(); }, null, -1, false);
                Application.Run(window);
                waiting.Unregister(null);
            }
            running.ReleaseMutex();
            return 0;
        }
    }

    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int process);
}
