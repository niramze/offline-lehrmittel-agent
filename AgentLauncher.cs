using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class AgentLauncher
{
    [STAThread]
    private static void Main()
    {
        try
        {
            var root = AppDomain.CurrentDomain.BaseDirectory;
            var appRoot = File.Exists(Path.Combine(root, "rwa", "desktop_app.py"))
                ? Path.Combine(root, "rwa")
                : root;
            var python = Path.Combine(appRoot, "runtime", "python", "pythonw.exe");
            var script = Path.Combine(appRoot, "desktop_app.py");
            var vendor = Path.Combine(appRoot, "vendor");

            if (!File.Exists(python))
            {
                ShowError("Die lokale Python-Runtime wurde nicht gefunden:\n" + python);
                return;
            }

            if (!File.Exists(script))
            {
                ShowError("Die Desktop-App wurde nicht gefunden:\n" + script);
                return;
            }

            var startInfo = new ProcessStartInfo
            {
                FileName = python,
                Arguments = "\"" + script + "\"",
                WorkingDirectory = appRoot,
                UseShellExecute = false,
                CreateNoWindow = true,
            };

            startInfo.EnvironmentVariables["PYTHONHOME"] = Path.Combine(appRoot, "runtime", "python");
            startInfo.EnvironmentVariables["PYTHONPATH"] = vendor;
            startInfo.EnvironmentVariables["MEIN_AGENT_RESOURCE_ROOT"] = appRoot;
            startInfo.EnvironmentVariables["MEIN_AGENT_BASE_ROOT"] = root;

            Process.Start(startInfo);
        }
        catch (Exception ex)
        {
            ShowError("Der Agent konnte nicht gestartet werden.\n\n" + ex.Message);
        }
    }

    private static void ShowError(string message)
    {
        MessageBox.Show(message, "Agent", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}
