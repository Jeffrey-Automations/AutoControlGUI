/*
 * ac_hook_portable.c - ac_hook.h with no code patched: virtual table slots and import tables only.
 *
 * A slot of a virtual table is replaced by the wrapper (every object of that class then calls it). An
 * export is wrapped where its callers find it: in the import table of every module (patched as modules
 * load), and in what GetProcAddress answers (its own imports are wrapped from the start), so a program
 * that looks a function up at run time gets the wrapper too. This backend serves ARM64, where MinHook
 * cannot patch code; a caller that kept a function's address from before the frame hook loaded is not
 * caught, which is why AutoControl loads it into the programs it launches before they run.
 *
 * The program goes on loading and freeing modules meanwhile. A module is patched from the loader's own
 * notification of it, where its imports are resolved, it has run no code and nothing can free it. Only
 * a newly wrapped export needs the modules already there, and those are looked at from another thread:
 * each is held while it is, and one the loader is still at work on (it changes the same pages'
 * protection) is left to its notification.
 */
#include "ac_hook.h"
#include <psapi.h>

#define MAX_EXPORTS 32
#define MAX_MODULES 1024

typedef FARPROC (WINAPI *GetProcFn)(HMODULE, LPCSTR);

typedef struct {
    void *target;
    void *detour;
} Wrapped;

static Wrapped g_wrapped[MAX_EXPORTS];
static volatile LONG g_wrapped_count;
static SRWLOCK g_lock = SRWLOCK_INIT;
static SRWLOCK g_write_lock = SRWLOCK_INIT;  /* one change of page protection at a time */
static GetProcFn g_get_proc;                /* kernelbase's GetProcAddress */
static void *g_get_proc_stub;               /* kernel32's, where modules import it from */
static HMODULE g_self;

static int access_fault(DWORD code)
{
    return code == EXCEPTION_ACCESS_VIOLATION || code == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER
                                                                                 : EXCEPTION_CONTINUE_SEARCH;
}

/* A page with code in it (a module that merges its tables into .text) stays executable throughout:
   other threads may be running there. */
static DWORD writable(void **slot)
{
    const DWORD executable = PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY;
    MEMORY_BASIC_INFORMATION page;
    return VirtualQuery(slot, &page, sizeof(page)) != 0 && (page.Protect & executable) != 0 ? PAGE_EXECUTE_READWRITE
                                                                                           : PAGE_READWRITE;
}

static BOOL write_pointer(void **slot, void *value)
{
    DWORD old;
    BOOL written = FALSE;
    AcquireSRWLockExclusive(&g_write_lock);
    if (VirtualProtect(slot, sizeof(void *), writable(slot), &old)) {
        __try {
            *slot = value;
            written = TRUE;
        } __except (access_fault(GetExceptionCode())) {
            written = FALSE;                    /* the loader took the page back in between */
        }
        VirtualProtect(slot, sizeof(void *), old, &old);
    }
    ReleaseSRWLockExclusive(&g_write_lock);
    return written;
}

static void *wrapper_of(void *function)
{
    LONG index, count = g_wrapped_count;
    for (index = 0; index < count; index++) {
        if (g_wrapped[index].target == function) {
            return g_wrapped[index].detour;
        }
    }
    return NULL;
}

static FARPROC WINAPI hooked_get_proc(HMODULE module, LPCSTR name)
{
    FARPROC function = g_get_proc(module, name);
    void *wrapper = function != NULL ? wrapper_of((void *)function) : NULL;
    return wrapper != NULL ? (FARPROC)wrapper : function;
}

/* Point one module's imports of wrapped functions (and of GetProcAddress) at their wrappers. */
static void patch_imports(HMODULE module)
{
    BYTE *base = (BYTE *)module;
    IMAGE_NT_HEADERS *nt;
    IMAGE_DATA_DIRECTORY directory;
    IMAGE_IMPORT_DESCRIPTOR *import;
    if (module == NULL || module == g_self || ((IMAGE_DOS_HEADER *)base)->e_magic != IMAGE_DOS_SIGNATURE) {
        return;
    }
    nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    directory = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (directory.VirtualAddress == 0) {
        return;
    }
    for (import = (IMAGE_IMPORT_DESCRIPTOR *)(base + directory.VirtualAddress); import->Name != 0; import++) {
        IMAGE_THUNK_DATA *thunk = (IMAGE_THUNK_DATA *)(base + import->FirstThunk);
        for (; thunk->u1.Function != 0; thunk++) {
            void *function = (void *)thunk->u1.Function;
            void *wrapper = function == (void *)g_get_proc || function == g_get_proc_stub
                ? (void *)hooked_get_proc : wrapper_of(function);
            if (wrapper != NULL) {
                write_pointer((void **)&thunk->u1.Function, wrapper);
            }
        }
    }
}

void ac_hooks_module_loaded(HMODULE module)
{
    HMODULE modules[MAX_MODULES], held;
    DWORD needed = 0, index;
    if (module != NULL) {
        patch_imports(module);
        return;
    }
    if (!K32EnumProcessModules(GetCurrentProcess(), modules, sizeof(modules), &needed)) {
        return;
    }
    for (index = 0; index < needed / sizeof(HMODULE) && index < MAX_MODULES; index++) {
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, (LPCWSTR)modules[index], &held)) {
            continue;                           /* freed since it was listed */
        }
        __try {
            patch_imports(held);
        } __except (access_fault(GetExceptionCode())) {
            /* still being mapped: its notification patches it */
        }
        FreeLibrary(held);
    }
}

BOOL ac_hooks_start(void)
{
    HMODULE kernelbase = GetModuleHandleW(L"kernelbase.dll"), kernel32 = GetModuleHandleW(L"kernel32.dll");
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       (LPCWSTR)ac_hooks_start, &g_self);
    g_get_proc = (GetProcFn)(void *)GetProcAddress(kernelbase != NULL ? kernelbase : kernel32, "GetProcAddress");
    g_get_proc_stub = kernel32 != NULL ? (void *)GetProcAddress(kernel32, "GetProcAddress") : NULL;
    if (g_get_proc == NULL) {
        return FALSE;
    }
    ac_hooks_module_loaded(NULL);
    return TRUE;
}

BOOL ac_hook_slot(void *object, int slot, void *detour, void **original)
{
    void **table = *(void ***)object;
    void *current = table[slot];
    if (current == detour) {
        return *original != NULL;
    }
    if (*original != NULL && *original != current) {
        return FALSE;                           /* another function under this wrapper already */
    }
    *original = current;
    MemoryBarrier();
    return write_pointer(&table[slot], detour);
}

BOOL ac_hook_export(HMODULE module, const char *name, void *detour, void **original)
{
    void *target = module != NULL && g_get_proc != NULL ? (void *)g_get_proc(module, name) : NULL;
    BOOL added = FALSE;
    if (target == NULL) {
        return FALSE;
    }
    AcquireSRWLockExclusive(&g_lock);
    if (wrapper_of(target) == NULL && g_wrapped_count < MAX_EXPORTS) {
        *original = target;
        g_wrapped[g_wrapped_count].target = target;
        g_wrapped[g_wrapped_count].detour = detour;
        MemoryBarrier();
        g_wrapped_count++;
        added = TRUE;
    }
    ReleaseSRWLockExclusive(&g_lock);
    if (added) {
        ac_hooks_module_loaded(NULL);
    }
    return added || wrapper_of(target) == detour;
}
