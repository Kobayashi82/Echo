' Starts the K-Avatar desktop app without a console window
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run """" & here & "\app\node_modules\electron\dist\electron.exe"" """ & here & "\app""", 0, False
