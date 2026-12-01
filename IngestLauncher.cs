using System;
using System.Diagnostics;
using System.IO;

internal static class IngestLauncher
{
    private static int Main()
    {
        try
        {
            var root = AppDomain.CurrentDomain.BaseDirectory;
            var python = Path.Combine(root, "runtime", "python", "python.exe");
            var vendor = Path.Combine(root, "vendor");

            if (!File.Exists(python))
            {
                Console.Error.WriteLine("Die lokale Python-Runtime wurde nicht gefunden: " + python);
                return 1;
            }

            var code =
                "import sys; " +
                "sys.path.insert(0, r'" + EscapeForPython(root) + "'); " +
                "from app_core import load_config, setup_logging, DatabaseManager; " +
                "config = load_config(); " +
                "logger = setup_logging(); " +
                "db = DatabaseManager(config, logger); " +
                "print(db.refresh_all())";

            var startInfo = new ProcessStartInfo
            {
                FileName = python,
                Arguments = "-c \"" + code.Replace("\"", "\\\"") + "\"",
                WorkingDirectory = root,
                UseShellExecute = false,
                RedirectStandardOutput = false,
                RedirectStandardError = false,
                CreateNoWindow = false,
            };

            startInfo.EnvironmentVariables["PYTHONHOME"] = Path.Combine(root, "runtime", "python");
            startInfo.EnvironmentVariables["PYTHONPATH"] = vendor;

            using (var process = Process.Start(startInfo))
            {
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.ToString());
            return 1;
        }
    }

    private static string EscapeForPython(string path)
    {
        return path.Replace("\\", "\\\\").Replace("'", "\\'");
    }
}
