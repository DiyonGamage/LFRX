// Console launcher. Preserve the user's working directory, Unicode argv and exit code.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>
#include <stdio.h>

static BOOL WINAPI handle_signal(DWORD signal) {
    // The child shares this console and handles Ctrl+C itself.
    return signal == CTRL_C_EVENT || signal == CTRL_BREAK_EVENT;
}

int wmain(void) {
    static wchar_t path[32768], cmd[32768];
    DWORD length = GetModuleFileNameW(NULL, path, 32768);
    if (!length || length >= 32768 - 32) return 2;
    wchar_t *base = wcsrchr(path, L'\\');
    if (!base) return 2;
    wcscpy(base + 1, L"runtime\\python.exe");
    const wchar_t *args = GetCommandLineW();
    int quoted = 0;
    while (*args) {
        if (*args == L'"') quoted = !quoted;
        if (!quoted && (*args == L' ' || *args == L'\t')) break;
        args++;
    }
    if (wcslen(path) + wcslen(args) + 40 >= 32768) {
        fputs("LFRX: Command line too long. Use --task-file.\n", stderr);
        return 2;
    }
    wcscpy(cmd, L"\"");
    wcscat(cmd, path);
    wcscat(cmd, L"\" -I -B -X utf8 -m lfrx");
    wcscat(cmd, args);
    STARTUPINFOW si = { .cb = sizeof(si) };
    PROCESS_INFORMATION pi = {0};
    SetConsoleCtrlHandler(handle_signal, TRUE);
    if (!CreateProcessW(path, cmd, NULL, NULL, TRUE, 0, NULL, NULL, &si, &pi)) {
        fprintf(stderr, "LFRX: Runtime unavailable (Windows error %lu). Extract the entire ZIP.\n", GetLastError());
        return 2;
    }
    CloseHandle(pi.hThread);
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 2;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    return (int)code;
}
