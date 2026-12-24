// The dashboard process behind the window (localhostage.window_backend). It belongs to a job object, so Windows ends it
// and everything it started when this program ends, however that happens. Nothing else is ever stopped.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;

class Backend : IDisposable
{
    public event Action<string> Ready, Failed, BrowserProblem;

    readonly IntPtr job;
    readonly StringBuilder errors = new StringBuilder();
    Process process;
    bool closing, told;

    public Backend()
    {
        job = CreateJobObject(IntPtr.Zero, null);
        JobLimits limits = new JobLimits();
        limits.Basic.LimitFlags = 0x2000;  // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if (job == IntPtr.Zero || !SetInformationJobObject(job, 9, ref limits, Marshal.SizeOf(typeof(JobLimits)))) throw new Win32Exception();
    }

    public void Start(string[] args, bool inWindow)
    {
        ProcessStartInfo start = Bundle.Start("localhostage.window_backend", args);
        if (inWindow) start.EnvironmentVariables["LOCALHOSTAGE_PACKAGE"] = "window";  // "Save a flow" is a link then
        start.CreateNoWindow = true;
        start.RedirectStandardInput = start.RedirectStandardOutput = start.RedirectStandardError = true;
        start.StandardOutputEncoding = start.StandardErrorEncoding = Encoding.UTF8;
        process = new Process { StartInfo = start, EnableRaisingEvents = true };
        process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) Read(e.Data); };
        process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) lock (errors) errors.AppendLine(e.Data); };
        process.Exited += delegate { process.WaitForExit(); Ended(); };
        process.Start();
        if (!AssignProcessToJobObject(job, process.Handle)) throw new Win32Exception();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
    }

    void Read(string line)
    {
        Dictionary<string, string> message;
        try { message = new JavaScriptSerializer().Deserialize<Dictionary<string, string>>(line); }
        catch (Exception) { return; }  // not one of ours
        if (message == null || closing) return;
        string value;
        if (message.TryGetValue("ready", out value)) Ready(value);
        else if (message.TryGetValue("browser", out value)) BrowserProblem(value);
        else if (message.TryGetValue("failed", out value)) { told = true; Failed(value); }
    }

    void Ended()
    {
        if (closing || told) return;
        string text;
        lock (errors) text = errors.ToString().Trim();
        string last = text.Substring(text.LastIndexOf('\n') + 1);
        Failed("The part that runs the checks stopped" + (last == "" ? "." : ": " + last));
    }

    // Closing its input asks it to end. What is left after that is ended with the job.
    public void Dispose()
    {
        closing = true;
        try
        {
            if (process != null && !process.HasExited)
            {
                process.StandardInput.Close();
                process.WaitForExit(3000);
            }
        }
        catch (Exception) { }  // it ended by itself in between
        CloseHandle(job);
    }

    [StructLayout(LayoutKind.Sequential)]
    struct BasicLimits
    {
        public long PerProcessUserTimeLimit, PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct JobLimits
    {
        public BasicLimits Basic;
        public ulong ReadOperations, WriteOperations, OtherOperations, ReadBytes, WriteBytes, OtherBytes;
        public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr CreateJobObject(IntPtr attributes, string name);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetInformationJobObject(IntPtr job, int kind, ref JobLimits limits, int size);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
}
