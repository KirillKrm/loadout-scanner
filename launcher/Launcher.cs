// Starts the settings window with administrator rights, so that the Windows prompt shows
// this program's name and icon. Build: launcher\build.bat
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Loadout Scanner")]
[assembly: AssemblyProduct("Loadout Scanner")]
[assembly: AssemblyDescription("Loadout Scanner")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

static class Launcher
{
    [STAThread]
    static void Main()
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        // A released copy carries its own Python in "runtime"; a source checkout uses ".venv".
        string python = Path.Combine(dir, "runtime", "pythonw.exe");
        if (!File.Exists(python))
            python = Path.Combine(dir, ".venv", "Scripts", "pythonw.exe");
        if (!File.Exists(python))
        {
            MessageBox.Show("Cannot find Python in the \"runtime\" or \".venv\" folder next to this file.\n"
                            + "Keep this file in the program folder, or run install.bat first.",
                            "Loadout Scanner", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        var info = new ProcessStartInfo(python, "-m scanner.gui");
        info.WorkingDirectory = dir;
        info.UseShellExecute = false;
        Process.Start(info);
    }
}
