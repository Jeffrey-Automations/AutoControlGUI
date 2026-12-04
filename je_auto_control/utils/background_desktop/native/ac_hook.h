/*
 * ac_hook.h - how the frame hook wraps a function, on whichever backend its architecture has.
 *
 *   x86, x64  ac_hook_minhook.c: inline hooks (MinHook), so every caller of the function is caught;
 *   ARM64     ac_hook_portable.c: the virtual table slot is replaced, and an export is replaced in the
 *             import table of every module and in what GetProcAddress answers (MinHook has no ARM64).
 *             The x64 frame hook can be built on this backend as well, to test it (AC_HOOK_PORTABLE).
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

/* A module the program has just loaded: catch its calls to wrapped exports too (portable backend). */
void ac_hooks_module_loaded(HMODULE module);

#endif
