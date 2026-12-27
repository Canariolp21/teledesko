"""Llamadas a Windows que necesita el servicio, con ctypes para no depender de otra biblioteca."""
import ctypes
import subprocess
from contextlib import contextmanager
from ctypes import POINTER, Structure, Union, byref, sizeof, wintypes as w

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
userenv = ctypes.WinDLL("userenv", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")

NO_SESSION = 0xFFFFFFFF
INVALID_HANDLE = ctypes.c_void_p(-1).value
ERROR_NO_TOKEN = 1008
ERROR_CANCELLED, ERROR_SERVICE_DOES_NOT_EXIST, ERROR_SERVICE_MARKED_FOR_DELETE = 1223, 1060, 1072


class SecurityAttributes(Structure):
    _fields_ = [("length", w.DWORD), ("descriptor", ctypes.c_void_p), ("inherit", w.BOOL)]


class ServiceStatus(Structure):
    _fields_ = [(n, w.DWORD) for n in ("type", "state", "accepts", "exit", "own_exit", "checkpoint", "wait")]


class StartupInfo(Structure):
    _fields_ = [("size", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                *((n, w.DWORD) for n in ("x", "y", "dx", "dy", "cx", "cy", "fill", "flags")),
                ("show", w.WORD), ("reserved2", w.WORD), ("reserved3", ctypes.c_void_p),
                ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]


class ProcessInformation(Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class ExecuteInfo(Structure):
    _fields_ = [("size", w.DWORD), ("mask", w.ULONG), ("window", w.HWND), ("verb", w.LPCWSTR), ("file", w.LPCWSTR),
                ("parameters", w.LPCWSTR), ("folder", w.LPCWSTR), ("show", ctypes.c_int), ("instance", w.HINSTANCE),
                ("list", ctypes.c_void_p), ("cls", w.LPCWSTR), ("key", w.HKEY), ("hotkey", w.DWORD),
                ("icon", w.HANDLE), ("process", w.HANDLE)]


class _BasicLimits(Structure):
    _fields_ = [("process_time", w.LARGE_INTEGER), ("job_time", w.LARGE_INTEGER), ("flags", w.DWORD),
                ("min_set", ctypes.c_size_t), ("max_set", ctypes.c_size_t), ("processes", w.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]


class JobLimits(Structure):
    _fields_ = [("basic", _BasicLimits), ("io", ctypes.c_ulonglong * 6), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


class ServiceDescription(Structure):
    _fields_ = [("text", w.LPWSTR)]


class Action(Structure):
    _fields_ = [("type", ctypes.c_int), ("delay", w.DWORD)]


class FailureActions(Structure):
    _fields_ = [("reset", w.DWORD), ("reboot", w.LPWSTR), ("command", w.LPWSTR), ("count", w.DWORD),
                ("actions", POINTER(Action))]


class KeyInput(Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("extra", ctypes.c_size_t)]


class _InputUnion(Union):
    _fields_ = [("key", KeyInput), ("size", ctypes.c_byte * 32)]  # tan grande como el mayor, el del ratón


class Input(Structure):
    _fields_ = [("type", w.DWORD), ("data", _InputUnion)]


ServiceMain = ctypes.WINFUNCTYPE(None, w.DWORD, POINTER(w.LPWSTR))
Handler = ctypes.WINFUNCTYPE(w.DWORD, w.DWORD, w.DWORD, ctypes.c_void_p, ctypes.c_void_p)


class SessionInfo(Structure):
    _fields_ = [("number", w.DWORD), ("name", w.LPWSTR), ("state", ctypes.c_int)]


class TableEntry(Structure):
    _fields_ = [("name", w.LPWSTR), ("main", ServiceMain)]


def _declare(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments


_H, _D, _B, _S, _P = w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR, ctypes.c_void_p
for _library, _name, _result, *_arguments in (
        (kernel32, "CloseHandle", _B, _H),
        (kernel32, "GetCurrentProcess", _H),
        (kernel32, "GetCurrentThreadId", _D),
        (kernel32, "LocalFree", _P, _P),
        (kernel32, "ProcessIdToSessionId", _B, _D, POINTER(_D)),
        (kernel32, "WTSGetActiveConsoleSessionId", _D),
        (kernel32, "WaitForSingleObject", _D, _H, _D),
        (kernel32, "GetExitCodeProcess", _B, _H, POINTER(_D)),
        (kernel32, "ResumeThread", _D, _H),
        (kernel32, "TerminateProcess", _B, _H, w.UINT),
        (kernel32, "CreateJobObjectW", _H, _P, _S),
        (kernel32, "SetInformationJobObject", _B, _H, ctypes.c_int, _P, _D),
        (kernel32, "AssignProcessToJobObject", _B, _H, _H),
        (kernel32, "MoveFileExW", _B, _S, _S, _D),
        (kernel32, "CreateDirectoryW", _B, _S, _P),
        (kernel32, "GetSystemDirectoryW", w.UINT, w.LPWSTR, w.UINT),
        (kernel32, "CreateNamedPipeW", _H, _S, _D, _D, _D, _D, _D, _D, _P),
        (kernel32, "GetNamedPipeClientSessionId", _B, _H, POINTER(_D)),
        (kernel32, "GetNamedPipeServerProcessId", _B, _H, POINTER(_D)),
        (kernel32, "OpenProcess", _H, _D, _B, _D),
        (kernel32, "QueryFullProcessImageNameW", _B, _H, _D, w.LPWSTR, POINTER(_D)),
        (advapi32, "OpenProcessToken", _B, _H, _D, POINTER(_H)),
        (advapi32, "DuplicateTokenEx", _B, _H, _D, _P, ctypes.c_int, ctypes.c_int, POINTER(_H)),
        (advapi32, "SetTokenInformation", _B, _H, ctypes.c_int, _P, _D),
        (advapi32, "CreateProcessAsUserW", _B, _H, _S, w.LPWSTR, _P, _P, _B, _D, _P, _S,
         POINTER(StartupInfo), POINTER(ProcessInformation)),
        (advapi32, "ImpersonateLoggedOnUser", _B, _H),
        (advapi32, "RevertToSelf", _B),
        (advapi32, "ConvertStringSecurityDescriptorToSecurityDescriptorW", _B, _S, _D, POINTER(_P), _P),
        (advapi32, "GetSecurityInfo", _D, _H, ctypes.c_int, _D, POINTER(_P), _P, _P, _P, POINTER(_P)),
        (advapi32, "IsWellKnownSid", _B, _P, ctypes.c_int),
        (advapi32, "OpenSCManagerW", _H, _S, _S, _D),
        (advapi32, "OpenServiceW", _H, _H, _S, _D),
        (advapi32, "CreateServiceW", _H, _H, _S, _S, _D, _D, _D, _D, _S, _S, _P, _S, _S, _S),
        (advapi32, "ChangeServiceConfig2W", _B, _H, _D, _P),
        (advapi32, "StartServiceW", _B, _H, _D, _P),
        (advapi32, "ControlService", _B, _H, _D, POINTER(ServiceStatus)),
        (advapi32, "QueryServiceStatus", _B, _H, POINTER(ServiceStatus)),
        (advapi32, "DeleteService", _B, _H),
        (advapi32, "CloseServiceHandle", _B, _H),
        (advapi32, "StartServiceCtrlDispatcherW", _B, POINTER(TableEntry)),
        (advapi32, "RegisterServiceCtrlHandlerExW", _H, _S, Handler, _P),
        (advapi32, "SetServiceStatus", _B, _H, POINTER(ServiceStatus)),
        (user32, "OpenWindowStationW", _H, _S, _B, _D),
        (user32, "SetProcessWindowStation", _B, _H),
        (user32, "OpenInputDesktop", _H, _D, _B, _D),
        (user32, "SetThreadDesktop", _B, _H),
        (user32, "CloseDesktop", _B, _H),
        (user32, "GetUserObjectInformationW", _B, _H, ctypes.c_int, _P, _D, POINTER(_D)),
        (user32, "SendInput", w.UINT, w.UINT, POINTER(Input), ctypes.c_int),
        (user32, "GetForegroundWindow", w.HWND),
        (user32, "GetWindowThreadProcessId", _D, w.HWND, _P),
        (user32, "GetKeyboardLayout", _H, _D),
        (user32, "VkKeyScanExW", ctypes.c_short, w.WCHAR, _H),
        (user32, "MapVirtualKeyExW", w.UINT, w.UINT, w.UINT, _H),
        (shell32, "ShellExecuteExW", _B, POINTER(ExecuteInfo)),
        (shell32, "SHGetKnownFolderPath", ctypes.c_long, _P, _D, _H, POINTER(_P)),
        (ole32, "CoTaskMemFree", None, _P),
        (wtsapi32, "WTSQueryUserToken", _B, _D, POINTER(_H)),
        (wtsapi32, "WTSEnumerateSessionsW", _B, _H, _D, _D, POINTER(POINTER(SessionInfo)), POINTER(_D)),
        (kernel32, "CancelIoEx", _B, _H, _P),
        (wtsapi32, "WTSFreeMemory", None, _P),
        (userenv, "CreateEnvironmentBlock", _B, POINTER(_P), _H, _B),
        (userenv, "DestroyEnvironmentBlock", _B, _P),
        (userenv, "GetUserProfileDirectoryW", _B, _H, w.LPWSTR, POINTER(_D))):
    _declare(_library, _name, _result, *_arguments)


def check(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


# --- carpetas y permisos ---

def program_files():
    """La pregunta a Windows: las variables de entorno las puede cambiar cualquier programa del usuario."""
    guid = (ctypes.c_byte * 16).from_buffer_copy(
        bytes.fromhex("b6635e90bfc14e49b29c65b732d3d21a"))  # FOLDERID_ProgramFiles
    path = ctypes.c_void_p()
    if shell32.SHGetKnownFolderPath(guid, 0, None, byref(path)):
        raise OSError("no se encuentra la carpeta de programas")
    try:
        return ctypes.wstring_at(path)
    finally:
        ole32.CoTaskMemFree(path)


def system_program(name):
    buffer = ctypes.create_unicode_buffer(260)
    check(kernel32.GetSystemDirectoryW(buffer, 260))
    return f"{buffer.value}\\{name}"


@contextmanager
def permissions(sddl):
    descriptor = ctypes.c_void_p()
    check(advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, byref(descriptor), None))
    try:
        yield byref(SecurityAttributes(sizeof(SecurityAttributes), descriptor, False))
    finally:
        kernel32.LocalFree(descriptor)


def make_private_folder(path):
    """Crea una carpeta que solo pueden abrir el sistema y los administradores. Falla si ya existe."""
    with permissions("O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)") as attributes:
        check(kernel32.CreateDirectoryW(str(path), attributes))


def owned_by_system(handle):
    """True si lo ha creado el sistema o un administrador: otro programa no puede fingirlo."""
    owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    kernel_object, owner_information, local_system, administrators = 6, 1, 22, 26
    if advapi32.GetSecurityInfo(handle, kernel_object, owner_information, byref(owner), None, None, None,
                                byref(descriptor)):
        return False
    try:
        return any(advapi32.IsWellKnownSid(owner, kind) for kind in (local_system, administrators))
    finally:
        kernel32.LocalFree(descriptor)


def delete_on_reboot(path):
    kernel32.MoveFileExW(str(path), None, 4)


# --- sesiones y procesos ---

def current_session():
    import os
    session = w.DWORD()
    check(kernel32.ProcessIdToSessionId(os.getpid(), byref(session)))
    return session.value


def visible_session():
    """La sesión que hay que enseñar: la de la pantalla del equipo o, si ahí no ha entrado nadie, la de quien
    lo use por el escritorio remoto de Windows. La ventana de Hyper-V también es una de esas."""
    console, active = kernel32.WTSGetActiveConsoleSessionId(), 0
    if console != NO_SESSION and _occupied(console):
        return console
    sessions, count = POINTER(SessionInfo)(), w.DWORD()
    if wtsapi32.WTSEnumerateSessionsW(None, 0, 1, byref(sessions), byref(count)):
        try:
            for item in sessions[:count.value]:
                if item.state == active and item.number != console and _occupied(item.number):
                    return item.number
        finally:
            wtsapi32.WTSFreeMemory(sessions)
    return console


def _occupied(session):
    try:
        token = user_token(session)
    except OSError:
        return False
    if token:
        kernel32.CloseHandle(token)
    return bool(token)


def user_token(session):
    """Permiso de quien ha iniciado esa sesión, o None si no hay nadie. Solo lo consigue el sistema."""
    token = w.HANDLE()
    if wtsapi32.WTSQueryUserToken(session, byref(token)):
        return token.value
    if ctypes.get_last_error() == ERROR_NO_TOKEN:
        return None
    raise ctypes.WinError(ctypes.get_last_error())


def profile_folder(token):
    size = w.DWORD(1024)
    buffer = ctypes.create_unicode_buffer(size.value)
    check(userenv.GetUserProfileDirectoryW(token, buffer, byref(size)))
    return buffer.value


def _start(token, command, desktop, environment, flags):
    startup = StartupInfo(size=sizeof(StartupInfo), desktop=desktop)
    info = ProcessInformation()
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
    unicode_environment, no_window = 0x400, 0x08000000
    check(advapi32.CreateProcessAsUserW(token, command[0], line, None, None, False,
                                        flags | no_window | unicode_environment, environment, None,
                                        byref(startup), byref(info)))
    return info


def start_as_system(command, session, job):
    """Abre un programa del sistema dentro de la sesión que se ve en la pantalla."""
    own, token, number = w.HANDLE(), w.HANDLE(), w.DWORD(session)
    all_access, impersonation, primary, session_id = 0xF01FF, 2, 1, 12
    check(advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), all_access, byref(own)))
    try:
        check(advapi32.DuplicateTokenEx(own, all_access, None, impersonation, primary, byref(token)))
        check(advapi32.SetTokenInformation(token, session_id, byref(number), sizeof(number)))
        suspended = 0x4
        info = _start(token, command, "winsta0\\default", None, suspended)
    finally:
        kernel32.CloseHandle(own)
        if token:
            kernel32.CloseHandle(token)
    # Se une al grupo antes de empezar: si el servicio termina, termina con él.
    joined = kernel32.AssignProcessToJobObject(job, info.process)
    error = ctypes.get_last_error()
    if joined:
        kernel32.ResumeThread(info.thread)
    else:
        kernel32.TerminateProcess(info.process, 1)
    kernel32.CloseHandle(info.thread)
    if not joined:
        kernel32.CloseHandle(info.process)
        raise ctypes.WinError(error)
    return info.process


def start_as_user(command, token):
    """Abre un programa como la persona que ha iniciado sesión, con sus permisos y sus variables."""
    environment, breakaway = ctypes.c_void_p(), 0x01000000
    check(userenv.CreateEnvironmentBlock(byref(environment), token, False))
    try:
        info = _start(token, command, "winsta0\\default", environment, breakaway)
    finally:
        userenv.DestroyEnvironmentBlock(environment)
    kernel32.CloseHandle(info.thread)
    kernel32.CloseHandle(info.process)


def make_job():
    """Grupo de procesos que se cierran con el servicio."""
    job = check(kernel32.CreateJobObjectW(None, None))
    limits = JobLimits()
    kill_on_close, breakaway_ok, extended = 0x2000, 0x800, 9
    limits.basic.flags = kill_on_close | breakaway_ok
    check(kernel32.SetInformationJobObject(job, extended, byref(limits), sizeof(limits)))
    return job


def exit_code(process, wait_ms=0):
    """Código de salida, o None si sigue en marcha."""
    if kernel32.WaitForSingleObject(process, wait_ms):
        return None
    code = w.DWORD()
    check(kernel32.GetExitCodeProcess(process, byref(code)))
    return code.value


def pipe_server(pipe):
    """El proceso que ha creado la tubería, abierto para saber cuál es y esperar a que termine."""
    pid, query_limited, synchronize = w.DWORD(), 0x1000, 0x100000
    check(kernel32.GetNamedPipeServerProcessId(pipe, byref(pid)))
    return check(kernel32.OpenProcess(query_limited | synchronize, False, pid.value))


def process_path(process):
    size = w.DWORD(32768)
    buffer = ctypes.create_unicode_buffer(size.value)
    check(kernel32.QueryFullProcessImageNameW(process, 0, buffer, byref(size)))
    return buffer.value


def start_as_administrator(program, arguments, show=1):
    """Abre un programa con permiso de administrador. None si la persona no lo da."""
    no_close, no_ui = 0x40, 0x400
    info = ExecuteInfo(size=sizeof(ExecuteInfo), mask=no_close | no_ui, verb="runas", file=program,
                       parameters=subprocess.list2cmdline(arguments), show=show)
    if not shell32.ShellExecuteExW(byref(info)):
        error = ctypes.get_last_error()
        if error == ERROR_CANCELLED:
            return None
        raise ctypes.WinError(error)
    return info.process


def run_as_administrator(program, arguments):
    """Como start_as_administrator(), pero sin ventana y esperando a que termine: devuelve su código de salida."""
    process = start_as_administrator(program, arguments, show=0)
    if process is None:
        return None
    try:
        kernel32.WaitForSingleObject(process, 0xFFFFFFFF)
        return exit_code(process)
    finally:
        kernel32.CloseHandle(process)


# --- servicios ---

@contextmanager
def open_service(name, access, manager_access=0x1):
    """El servicio abierto, o None si no existe."""
    manager = check(advapi32.OpenSCManagerW(None, None, manager_access))
    service = None
    try:
        service = advapi32.OpenServiceW(manager, name, access)
        if not service and ctypes.get_last_error() != ERROR_SERVICE_DOES_NOT_EXIST:
            raise ctypes.WinError(ctypes.get_last_error())
        yield service
    finally:
        if service:
            advapi32.CloseServiceHandle(service)
        advapi32.CloseServiceHandle(manager)


def service_state(service):
    status = ServiceStatus()
    check(advapi32.QueryServiceStatus(service, byref(status)))
    return status.state


def create_service(name, title, text, command):
    """Crea un servicio que arranca con Windows y vuelve a arrancar si falla."""
    manager = check(advapi32.OpenSCManagerW(None, None, 0x2))
    try:
        all_access, own_process, automatic, normal = 0xF01FF, 0x10, 2, 1
        service = check(advapi32.CreateServiceW(
            manager, name, title, all_access, own_process, automatic, normal,
            subprocess.list2cmdline(command), None, None, None, None, None))
        try:
            description, failure = 1, 2
            advapi32.ChangeServiceConfig2W(service, description, byref(ServiceDescription(text)))
            restart = (Action * 1)(Action(1, 5000))
            advapi32.ChangeServiceConfig2W(service, failure, byref(FailureActions(86400, None, None, 1, restart)))
        finally:
            advapi32.CloseServiceHandle(service)
    finally:
        advapi32.CloseServiceHandle(manager)


# --- escritorio que se ve: el normal, el de inicio de sesión o el de los avisos de administrador ---

def use_visible_station():
    """Lleva este proceso a la zona de Windows que tiene pantalla, ratón y teclado."""
    maximum_allowed = 0x2000000
    check(user32.SetProcessWindowStation(check(user32.OpenWindowStationW("winsta0", False, maximum_allowed))))


def desktop_name(desktop):
    buffer, needed = ctypes.create_unicode_buffer(128), w.DWORD()
    name = 2
    return buffer.value if user32.GetUserObjectInformationW(
        desktop, name, buffer, sizeof(buffer), byref(needed)) else ""


def open_input_desktop():
    use, write = 0x1CF, 0x40000000  # todo lo que se puede hacer en un escritorio, salvo grabarlo
    return check(user32.OpenInputDesktop(0, False, use | write))
