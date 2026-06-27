' Double-click this to launch the NotesTaker desktop app with no console window.
Option Explicit
Dim fso, sh, baseDir, pyw, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = baseDir & "\.venv\Scripts\pythonw.exe"

If fso.FileExists(pyw) Then
    sh.CurrentDirectory = baseDir
    cmd = """" & pyw & """ -m notes_taker desktop"
    sh.Run cmd, 0, False
Else
    MsgBox "NotesTaker is not installed yet." & vbCrLf & vbCrLf & _
           "Run the installer first:" & vbCrLf & _
           "  powershell -ExecutionPolicy Bypass -File install.ps1", _
           vbExclamation, "NotesTaker"
End If
