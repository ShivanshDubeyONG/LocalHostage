// "Save a flow" of the installed app: a console window that asks for one interaction and saves it where the dashboard looks.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;

[assembly: AssemblyTitle("Save a flow (LocalHostage)")]
[assembly: AssemblyProduct("LocalHostage")]
[assembly: AssemblyCopyright("Shivansh Dubey, MIT license")]
[assembly: AssemblyVersion("@VERSION@.0")]
[assembly: AssemblyFileVersion("@VERSION@.0")]

static class SaveFlow
{
    static int Main(string[] args)
    {
        int code = 1;
        if (!Console.IsOutputRedirected) Console.Title = "LocalHostage - Save a flow";
        try
        {
            string data = Path.Combine(Environment.GetEnvironmentVariable("USERPROFILE"), "LocalHostage");
            Directory.CreateDirectory(data);
            string[] command = new string[args.Length + 1];
            command[0] = "save-flow";
            args.CopyTo(command, 1);
            ProcessStartInfo start = Bundle.Start("localhostage", command);
            start.WorkingDirectory = data;
            using (Process process = Process.Start(start))
            {
                process.WaitForExit();
                code = process.ExitCode;
            }
        }
        catch (Exception e)
        {
            Console.Error.WriteLine("The flow could not be saved: " + e.Message + "\nInstall LocalHostage again. Your runs and saved flows stay.");
        }
        if (!Console.IsInputRedirected)
        {
            Console.WriteLine("\nPress Enter to close this window.");
            Console.ReadLine();
        }
        return code;
    }
}
