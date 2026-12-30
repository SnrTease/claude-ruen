; ruen hotkey for AutoHotkey v2: translate the current selection in place.
; `ruen hotkey setup` copies this file to %APPDATA%\ruen\ and fills in the
; first two settings. The API key is read by ruen from the environment and
; never belongs in this file.

#Requires AutoHotkey v2.0
#SingleInstance Force

; ---- Settings ---------------------------------------------------------------
HOTKEY_KEYS := "^!r"        ; Ctrl+Alt+R  (^ Ctrl, ! Alt, + Shift, # Win)
RUEN_COMMAND := "ruen"      ; command that starts ruen
COPY_KEYS := "^c"
PASTE_KEYS := "^v"          ; apps that paste with Ctrl+Shift+V: use "^+v"
RESTORE_CLIPBOARD := true   ; put the previous clipboard back after pasting
RESTORE_DELAY_MS := 500     ; raise this if an app pastes the old clipboard
TIMEOUT_SEC := 75
NOTIFY_ON_SUCCESS := true
; -----------------------------------------------------------------------------

EnvSet("PYTHONUTF8", "1")
SetupTray()
try {
    Hotkey(HOTKEY_KEYS, TranslateSelection)
} catch Error as e {
    MsgBox("Cannot register hotkey '" HOTKEY_KEYS "': " e.Message, "ruen", "Iconx")
    ExitApp(1)
}
Persistent()

SetupTray() {
    A_IconTip := "ruen (" HOTKEY_KEYS ")"
    A_TrayMenu.Delete()
    A_TrayMenu.Add("Pause", TogglePause)
    A_TrayMenu.Add("Reload", (*) => Reload())
    A_TrayMenu.Add("Open Config Folder", (*) => Run('explorer.exe "' A_ScriptDir '"'))
    A_TrayMenu.Add("Exit", (*) => ExitApp())
}

TogglePause(itemName, itemPos, trayMenu) {
    Suspend(-1)
    trayMenu.Rename(itemName, A_IsSuspended ? "Resume" : "Pause")
}

TranslateSelection(*) {
    ; Physically held modifiers would leak into the copy keystroke.
    for key in ["Ctrl", "Alt", "Shift", "LWin", "RWin"]
        KeyWait(key, "T2")

    base := A_Temp "\ruen-" ProcessExist() "-" A_TickCount
    inFile := base "-in.txt"
    outFile := base "-out.txt"
    errFile := base "-err.txt"
    try {
        target := WinExist("A")
        text := CopySelection()
        if IsBlank(text) {
            Notify("Select text first")
            return
        }
        FileAppend(text, inFile, "UTF-8-RAW")
        exitCode := RunHidden(RUEN_COMMAND ' --in-file "' inFile '" --out-file "' outFile '" 2>"' errFile '"')
        if (exitCode != 0)
            throw Error(LastLine(errFile, "ruen exited with code " exitCode))
        result := FileExist(outFile) ? FileRead(outFile, "UTF-8") : ""
        if IsBlank(result)
            throw Error("ruen returned an empty result")
        PasteResult(result, target)
    } catch Error as e {
        Notify(e.Message, "Iconx")
    } finally {
        for path in [inFile, outFile, errFile]
            try FileDelete(path)
    }
}

; Copies the selection and puts the previous clipboard back right away, so it
; is already intact if anything fails later.
CopySelection() {
    saved := ClipboardAll()
    try {
        A_Clipboard := ""
        Send(COPY_KEYS)
        return ClipWait(1) ? A_Clipboard : ""
    } finally {
        A_Clipboard := saved
    }
}

PasteResult(result, target) {
    saved := ClipboardAll()
    A_Clipboard := RegExReplace(result, "\R", "`r`n")
    if (WinExist("A") != target) {
        Notify("Window changed: the result is on the clipboard")
        return
    }
    Send(PASTE_KEYS)
    if RESTORE_CLIPBOARD {
        Sleep(RESTORE_DELAY_MS)
        A_Clipboard := saved
    }
    if NOTIFY_ON_SUCCESS
        Notify("Prompt ready")
}

; Runs a command without a console window and returns its exit code.
RunHidden(command) {
    Run(A_ComSpec ' /d /s /c "' command '"', A_ScriptDir, "Hide", &pid)
    ; An open handle keeps the exit code readable after the process ends.
    static PROCESS_QUERY_LIMITED_INFORMATION := 0x1000
    process := DllCall("OpenProcess", "UInt", PROCESS_QUERY_LIMITED_INFORMATION, "Int", false, "UInt", pid, "Ptr")
    try {
        if ProcessWaitClose(pid, TIMEOUT_SEC) {
            RunWait("taskkill.exe /F /T /PID " pid, , "Hide")
            throw Error("ruen timed out after " TIMEOUT_SEC " s")
        }
        exitCode := 0
        if !DllCall("GetExitCodeProcess", "Ptr", process, "UInt*", &exitCode)
            throw Error("Cannot read the ruen exit code")
        return exitCode
    } finally {
        DllCall("CloseHandle", "Ptr", process)
    }
}

LastLine(path, fallback) {
    text := FileExist(path) ? FileRead(path, "UTF-8") : ""
    if InStr(text, Chr(0xFFFD)) ; not UTF-8, so it came from cmd.exe itself
        text := FileRead(path, "CP" DllCall("GetOEMCP", "UInt"))
    text := Trim(text, " `t`r`n")
    lines := StrSplit(text, "`n", "`r")
    return text = "" ? fallback : SubStr(RegExReplace(lines[lines.Length], "^ruen: "), 1, 200)
}

IsBlank(text) => Trim(text, " `t`r`n") = ""

Notify(message, icon := "Iconi") {
    TrayTip(message, "ruen", icon " Mute")
    SetTimer(() => TrayTip(), -4000)
}
