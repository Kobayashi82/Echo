' Starts Echo's core with no window (no app needed): from its own folder, with the project's Python.
' Ajustes > General > "El nucleo arranca con Windows" puts this in the user's sign-in (HKCU Run).
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
pyw = dir & "\.venv\Scripts\pythonw.exe"
If fso.FileExists(pyw) Then
  sh.Run """" & pyw & """ -m echo.server", 0, False
Else
  sh.Run "uv run pythonw -m echo.server", 0, False
End If
