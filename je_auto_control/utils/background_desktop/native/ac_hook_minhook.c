/* ac_hook_minhook.c - ac_hook.h on inline hooks (MinHook): x86 and x64. */
#include "minhook/include/MinHook.h"
#include "ac_hook.h"

BOOL ac_hooks_start(void)
{
    return MH_Initialize() == MH_OK;
}

static BOOL hook_function(void *target, void *detour, void **original)
{
    if (target == NULL || target == detour) {
        return FALSE;
    }
    return MH_CreateHook(target, detour, original) == MH_OK && MH_EnableHook(target) == MH_OK;
}

BOOL ac_hook_slot(void *object, int slot, void *detour, void **original)
{
    return hook_function((*(void ***)object)[slot], detour, original);
}

BOOL ac_hook_export(HMODULE module, const char *name, void *detour, void **original)
{
    return module != NULL && hook_function((void *)GetProcAddress(module, name), detour, original);
}

void ac_hooks_module_loaded(HMODULE module)
{
    (void)module;                               /* an inline hook catches the new module's calls already */
}
