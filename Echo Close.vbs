' Closes Echo like the tray's Quit: the core puts other programs' volume back first
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run """" & here & "\app\node_modules\electron\dist\electron.exe"" """ & here & "\app"" --quit", 0, False
