' Corre "radar.py ciclo" con pythonw del proyecto, sin mostrar ninguna consola.
' Espera a que termine (True) para que la tarea programada no superponga ciclos.
' El ciclo lanza aparte la ventana cuando hay ofertas.
Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
raiz = fs.GetParentFolderName(fs.GetParentFolderName(WScript.ScriptFullName))
py = raiz & "\.venv\Scripts\pythonw.exe"
If Not fs.FileExists(py) Then WScript.Quit 1
sh.CurrentDirectory = raiz
sh.Run """" & py & """ """ & raiz & "\radar.py"" ciclo", 0, True
