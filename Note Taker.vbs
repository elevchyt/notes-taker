' Double-click this to launch the Note Taker desktop app with no console window.
Option Explicit
Dim fso, sh, baseDir, pyw, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = baseDir & "\.venv\Scripts\pythonw.exe"

If fso.FileExists(pyw) Then
    sh.CurrentDirectory = baseDir
    cmd = """" & pyw & """ -m note_taker desktop"
    sh.Run cmd, 0, False
Else
    MsgBox "Note Taker is not installed yet." & vbCrLf & vbCrLf & _
           "Run the installer first:" & vbCrLf & _
           "  powershell -ExecutionPolicy Bypass -File install.ps1", _
           vbExclamation, "Note Taker"
End If
