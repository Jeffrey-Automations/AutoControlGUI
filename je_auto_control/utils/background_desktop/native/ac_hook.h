/*
 * ac_hook.h - how the frame hook wraps a function, on whichever backend its architecture has.
 *
 *   x86, x64  ac_hook_minhook.c: inline hooks (MinHook), so every caller of the function is caught;
 *   ARM64     ac_hook_portable.c: the virtual table slot is replaced, and an export is replaced in the
 *             import table of every module and in what GetProcAddress answers (MinHook has no ARM64).
 *             x86 and x64 programs emulated on ARM64 Windows get it too: rewriting code that is
 *             running is not safe there (native/emulated/).
 *
 * A hook is live when the call returns TRUE; *original then calls what was there before.
 */
#ifndef AC_HOOK_H
#define AC_HOOK_H

#include <windows.h>

BOOL ac_hooks_start(void);

/* Wrap the function in slot `slot` of `object`'s virtual table. */
BOOL ac_hook_slot(void *object, int slot, void *detour, void **original);

/* Wrap an exported function of a loaded module. */
BOOL ac_hook_export(HMODULE module, const char *name, void *detour, void **original);

/* Catch a module's calls to wrapped exports too (portable backend): one the loader is announcing, from
   its notification, or every module there is when `module` is NULL. */
void ac_hooks_module_loaded(HMODULE module);

#endif
