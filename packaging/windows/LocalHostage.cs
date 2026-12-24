// The console launcher: LocalHostage.exe in the portable ZIP, LocalHostage-cli.exe beside the installed app.
// No argument, or one folder: open the dashboard in the browser. Anything else is passed on as a localhostage command.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;

[assembly: AssemblyTitle("LocalHostage")]
[assembly: AssemblyProduct("LocalHostage")]
[assembly: AssemblyCopyright("Shivansh Dubey, MIT license")]
[assembly: AssemblyVersion("@VERSION@.0")]
[assembly: AssemblyFileVersion("@VERSION@.0")]

static class Launcher
{
    static int Main(string[] args)
    {
        bool dashboard = args.Length == 0 || (args.Length == 1 && Directory.Exists(args[0]));
        if (!Bundle.Complete)
            return Stop("LocalHostage could not start: its files are not beside it.\n" +
                        "Extract the whole ZIP first, then open LocalHostage from the extracted folder.", dashboard);
        if (dashboard && !Console.IsOutputRedirected) Console.Title = "LocalHostage";
        Console.CancelKeyPress += delegate(object sender, ConsoleCancelEventArgs e) { e.Cancel = true; };  // Python gets it too and ends first
        try
        {
            using (Process process = Process.Start(Bundle.Start(dashboard ? "localhostage.desktop" : "localhostage", args)))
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
}
