Set WshShell = CreateObject("WScript.Shell")
falDir = "C:\Users\Faari\Documents\SYSTEM JF\FAL"
pythonw = "C:\Users\Faari\AppData\Local\Programs\Python\Python312\pythonw.exe"

WshShell.CurrentDirectory = falDir
WshShell.Run """" & pythonw & """ """ & falDir & "\main.py""", 0, False
