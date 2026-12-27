param([string]$code)
$g=$env:TS4_GAME
Add-Type @"
using System.Runtime.InteropServices;
public class SimPy {
[DllImport(@"$g\Game\Bin\python37_x64.dll",CharSet=CharSet.Unicode)] public static extern void Py_SetPath(string path);
[DllImport(@"$g\Game\Bin\python37_x64.dll")] public static extern void Py_Initialize();
[DllImport(@"$g\Game\Bin\python37_x64.dll")] public static extern int PyRun_SimpleString(string s);
[DllImport(@"$g\Game\Bin\python37_x64.dll")] public static extern int Py_FinalizeEx();
}
"@
[SimPy]::Py_SetPath("$g\Data\Simulation\Gameplay\base.zip\lib")
[SimPy]::Py_Initialize()
$r=[SimPy]::PyRun_SimpleString($code)
$null=[SimPy]::Py_FinalizeEx()
exit $r
