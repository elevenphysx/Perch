Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
root = fs.GetParentFolderName(WScript.ScriptFullName)
appPath = fs.BuildPath(root, "Perch.exe")
If Not fs.FileExists(appPath) Then
  WScript.Echo "Perch.exe must be next to this shortcut tool. Extract the full app package first."
  WScript.Quit 1
End If
linkPath = fs.BuildPath(shell.SpecialFolders("Desktop"), "Perch.lnk")
If fs.FileExists(linkPath) Then
  WScript.Echo "A Perch desktop shortcut already exists. It has been left unchanged."
  WScript.Quit 0
End If
Set shortcut = shell.CreateShortcut(linkPath)
shortcut.TargetPath = appPath
shortcut.WorkingDirectory = root
shortcut.IconLocation = appPath & ",0"
shortcut.Description = "Download videos from X and Twitter"
shortcut.Save
WScript.Echo "Perch is ready on your desktop."
