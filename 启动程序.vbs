' Mermaid Studio Silent Background Launcher
Set ws = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

currentDir = fso.GetParentFolderName(WScript.ScriptFullName)
ws.CurrentDirectory = currentDir
exePath = fso.BuildPath(currentDir, "MermaidStudio.exe")
distExePath = fso.BuildPath(currentDir, "dist\MermaidStudio-Windows-x64\MermaidStudio.exe")
pyPath = fso.BuildPath(currentDir, "md_server.py")

args = ""
For i = 0 To WScript.Arguments.Count - 1
    args = args & " """ & WScript.Arguments(i) & """"
Next

If fso.FileExists(exePath) Then
    cmd = """" & exePath & """" & args
    ws.Run cmd, 0, False
ElseIf fso.FileExists(pyPath) Then
    ' 优先采用 pythonw 避免控制台分配与 I/O 阻塞；优先项目 .venv，未注册则回退 PATH 上的 python
    On Error Resume Next
    venvPythonw = fso.BuildPath(currentDir, ".venv\Scripts\pythonw.exe")
    If fso.FileExists(venvPythonw) Then
        cmd = """" & venvPythonw & """ """ & pyPath & """" & args
    Else
        cmd = "pythonw """ & pyPath & """" & args
    End If
    ret = ws.Run(cmd, 0, False)
    If Err.Number <> 0 Then
        Err.Clear
        cmd = "python """ & pyPath & """" & args
        ws.Run cmd, 0, False
    End If
    On Error GoTo 0
ElseIf fso.FileExists(distExePath) Then
    ws.CurrentDirectory = fso.GetParentFolderName(distExePath)
    cmd = """" & distExePath & """" & args
    ws.Run cmd, 0, False
Else
    msg = ChrW(&H672A) & ChrW(&H627E) & ChrW(&H5230) & " MermaidStudio.exe" & ChrW(&HFF0C) & ChrW(&H8BF7) & ChrW(&H786E) & ChrW(&H8BA4) & ChrW(&H5B89) & ChrW(&H88C5) & ChrW(&H6587) & ChrW(&H4EF6) & ChrW(&H5B8C) & ChrW(&H6574) & ChrW(&H6027) & ChrW(&H3002)
    MsgBox msg, vbCritical, "Mermaid Studio"
End If
