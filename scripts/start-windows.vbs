Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
root = fs.GetParentFolderName(fs.GetParentFolderName(WScript.ScriptFullName))
app = fs.BuildPath(root, "App\Perch.exe")
If fs.FileExists(app) Then
  shell.Run Chr(34) & app & Chr(34), 1, False
Else
  MsgBox "Build the app first using scripts\build-windows.ps1.", 48, "Perch"
End If
