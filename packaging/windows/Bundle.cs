// The Python, packages and browser that lie beside the program. Shared by the console launcher and the window.
using System;
using System.Collections;
using System.Diagnostics;
using System.IO;
using System.Text;

static class Bundle
{
    public static readonly string Home = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Python = Path.Combine(Home, @"runtime\python.exe");

    // Only the installed app has the console launcher under this name.
    static bool Installed { get { return File.Exists(Path.Combine(Home, "LocalHostage-cli.exe")); } }

    public static bool Complete
    {
        get { return File.Exists(Python) && Directory.Exists(Path.Combine(Home, "app")) && Directory.Exists(Path.Combine(Home, "browsers")); }
    }

    public static ProcessStartInfo Start(string module, string[] args)
    {
        StringBuilder line = new StringBuilder("-X utf8 -u -m ").Append(module);
        foreach (string arg in args) line.Append(' ').Append(Quote(arg));
        ProcessStartInfo start = new ProcessStartInfo(Python, line.ToString());
        start.UseShellExecute = false;
        // settings of a Python, Node or Playwright that is installed on this machine must not reach the bundled ones
        foreach (string name in new ArrayList(start.EnvironmentVariables.Keys))
            if (name.StartsWith("python", StringComparison.OrdinalIgnoreCase) || name.StartsWith("playwright", StringComparison.OrdinalIgnoreCase)
                || name.StartsWith("node_", StringComparison.OrdinalIgnoreCase))
                start.EnvironmentVariables.Remove(name);
        start.EnvironmentVariables["PLAYWRIGHT_BROWSERS_PATH"] = Path.Combine(Home, "browsers");
        start.EnvironmentVariables["LOCALHOSTAGE_PACKAGE"] = Installed ? "app" : "1";
        return start;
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
