// LocalHostage.exe: starts the Python that lies beside it. Built by build.py with the C# compiler Windows ships.
// No argument, or one folder: open the dashboard. Anything else is passed on as a localhostage command.
using System;
using System.Collections;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;

[assembly: AssemblyTitle("LocalHostage")]
[assembly: AssemblyProduct("LocalHostage")]
[assembly: AssemblyCopyright("Shivansh Dubey, MIT license")]
[assembly: AssemblyVersion("@VERSION@.0")]
[assembly: AssemblyFileVersion("@VERSION@.0")]

static class Launcher
{
    static int Main(string[] args)
    {
        string home = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(home, @"runtime\python.exe");
        bool dashboard = args.Length == 0 || (args.Length == 1 && Directory.Exists(args[0]));
        if (!File.Exists(python) || !Directory.Exists(Path.Combine(home, "app")) || !Directory.Exists(Path.Combine(home, "browsers")))
            return Stop("LocalHostage could not start: its files are not beside it.\n" +
                        "Extract the whole ZIP first, then open LocalHostage from the extracted folder.", dashboard);

        StringBuilder line = new StringBuilder("-X utf8 -u -m ").Append(dashboard ? "localhostage.desktop" : "localhostage");
        foreach (string arg in args) line.Append(' ').Append(Quote(arg));
        ProcessStartInfo start = new ProcessStartInfo(python, line.ToString());
        start.UseShellExecute = false;
        // settings of a Python, Node or Playwright that is installed on this machine must not reach the bundled ones
        foreach (string name in new ArrayList(start.EnvironmentVariables.Keys))
            if (name.StartsWith("python", StringComparison.OrdinalIgnoreCase) || name.StartsWith("playwright", StringComparison.OrdinalIgnoreCase)
                || name.StartsWith("node_", StringComparison.OrdinalIgnoreCase))
                start.EnvironmentVariables.Remove(name);
        start.EnvironmentVariables["PLAYWRIGHT_BROWSERS_PATH"] = Path.Combine(home, "browsers");
        start.EnvironmentVariables["LOCALHOSTAGE_PACKAGE"] = "1";
        if (dashboard && !Console.IsOutputRedirected) Console.Title = "LocalHostage";
        Console.CancelKeyPress += delegate(object sender, ConsoleCancelEventArgs e) { e.Cancel = true; };  // Python gets it too and ends first

        try
        {
            using (Process process = Process.Start(start))
            {
                process.WaitForExit();
                return process.ExitCode == 0 ? 0 : Stop("", dashboard, process.ExitCode);
            }
        }
        catch (Exception e)
        {
            return Stop("LocalHostage could not start: " + e.Message, dashboard);
        }
    }

    // A window opened by a double-click would close before anyone could read the message.
    static int Stop(string message, bool wait, int code = 1)
    {
        if (message != "") Console.Error.WriteLine(message);
        if (wait && !Console.IsInputRedirected)
        {
            Console.Error.WriteLine("\nPress Enter to close this window.");
            Console.ReadLine();
        }
        return code;
    }

    // The quoting rules of the Microsoft C runtime: backslashes only count in front of a quote.
    static string Quote(string arg)
    {
        StringBuilder quoted = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in arg)
        {
            if (c == '\\') { slashes++; continue; }
            quoted.Append('\\', c == '"' ? slashes * 2 + 1 : slashes).Append(c);
            slashes = 0;
        }
        return quoted.Append('\\', slashes * 2).Append('"').ToString();
    }
}
