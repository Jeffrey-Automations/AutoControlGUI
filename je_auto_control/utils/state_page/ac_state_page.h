/* ac_state_page.h - publish a program's own state for whoever started it to read (C99 or C++, one file).
 *
 *     static ac_state_page page;
 *     ac_state_open(&page, "my-game", 1);
 *     ac_state_publish(&page, "{\"screen\":\"map\",\"saved\":false}");
 *
 * Without the page's path and token in the environment (the program was started some other way) both calls
 * return 0 and do nothing. The text is one JSON object in UTF-8: at most 64 fields, each a string, a whole
 * number, true, false or null, under names of letters, digits, '_', '.', ':' and '-'. A text equal to the
 * last one is not written again. Publish from one thread at a time. publisher.py describes the format.
 */
#ifndef AC_STATE_PAGE_H
#define AC_STATE_PAGE_H

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

#define AC_STATE_HEADER 128u
#define AC_STATE_SEQUENCE_AT 112u

typedef struct ac_state_page {
    unsigned char *view;       /* NULL: there is no page */
    size_t capacity;           /* bytes of fields it holds */
    unsigned char fixed[112];  /* everything before the sequence */
    uint32_t last_length;
    uint32_t last_checksum;
} ac_state_page;

static inline uint32_t ac_state_crc(uint32_t crc, const unsigned char *data, size_t size)
{
    crc = ~crc;
    while (size--) {
        int bit;
        crc ^= *data++;
        for (bit = 0; bit < 8; bit++)
            crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}

static inline void ac_state_put(unsigned char *at, uint64_t value, int bytes)
{
    int index;
    for (index = 0; index < bytes; index++)
        at[index] = (unsigned char)(value >> (8 * index));
}

static inline uint64_t ac_state_sequence(const unsigned char *view)
{
    uint64_t value = 0;
    int index;
    for (index = 7; index >= 0; index--)
        value = (value << 8) | view[AC_STATE_SEQUENCE_AT + index];
    return value;
}

/* A full barrier on both sides keeps the fields between the two sequences. */
static inline void ac_state_set_sequence(unsigned char *view, uint64_t value)
{
    unsigned char bytes[8];
    ac_state_put(bytes, value, 8);
#ifdef _WIN32
    MemoryBarrier();
    memcpy(view + AC_STATE_SEQUENCE_AT, bytes, 8);
    MemoryBarrier();
#else
    __sync_synchronize();
    memcpy(view + AC_STATE_SEQUENCE_AT, bytes, 8);
    __sync_synchronize();
#endif
}

static inline int ac_state_token(const char *text, unsigned char *token)
{
    size_t index;
    if (strlen(text) != 64)
        return 0;
    for (index = 0; index < 64; index++) {
        char digit = text[index];
        int value = digit >= '0' && digit <= '9' ? digit - '0' : digit >= 'a' && digit <= 'f' ? digit - 'a' + 10 : -1;
        if (value < 0)
            return 0;
        token[index / 2] = (unsigned char)(index % 2 ? token[index / 2] | value : value << 4);
    }
    return 1;
}

#ifdef _WIN32
static inline unsigned char *ac_state_map(size_t *size, char *token)
{
    wchar_t path[2048];
    unsigned char *view = NULL;
    HANDLE file, mapping;
    LARGE_INTEGER bytes = {0};
    DWORD length = GetEnvironmentVariableA("AUTOCONTROL_STATE_TOKEN", token, 65);
    if (length != 64)
        return NULL;
    length = GetEnvironmentVariableW(L"AUTOCONTROL_STATE_PAGE", path, 2048);
    if (!length || length >= 2048)
        return NULL;
    file = CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                       NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return NULL;
    mapping = GetFileSizeEx(file, &bytes) ? CreateFileMappingW(file, NULL, PAGE_READWRITE, 0, 0, NULL) : NULL;
    if (mapping) {
        view = (unsigned char *)MapViewOfFile(mapping, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, 0);
        CloseHandle(mapping);
    }
    CloseHandle(file);
    *size = (size_t)bytes.QuadPart;
    return view;
}

static inline void ac_state_unmap(unsigned char *view, size_t size)
{
    (void)size;
    UnmapViewOfFile(view);
}

static inline uint32_t ac_state_process(void) { return (uint32_t)GetCurrentProcessId(); }
#else
static inline unsigned char *ac_state_map(size_t *size, char *token)
{
    const char *path = getenv("AUTOCONTROL_STATE_PAGE"), *given = getenv("AUTOCONTROL_STATE_TOKEN");
    struct stat status;
    void *view;
    int file;
    if (!path || !given || strlen(given) != 64)
        return NULL;
    memcpy(token, given, 65);
    file = open(path, O_RDWR);
    if (file < 0)
        return NULL;
    if (fstat(file, &status) != 0 || status.st_size <= (off_t)AC_STATE_HEADER) {
        close(file);
        return NULL;
    }
    *size = (size_t)status.st_size;
    view = mmap(NULL, *size, PROT_READ | PROT_WRITE, MAP_SHARED, file, 0);
    close(file);
    return view == MAP_FAILED ? NULL : (unsigned char *)view;
}

static inline void ac_state_unmap(unsigned char *view, size_t size) { munmap(view, size); }

static inline uint32_t ac_state_process(void) { return (uint32_t)getpid(); }
#endif

/* Open the page for a schema (1-64 letters, digits, '_', '.', ':' or '-'); 1 when there is one to write to. */
static inline int ac_state_open(ac_state_page *page, const char *schema, uint32_t version)
{
    char token[65] = {0};
    size_t size = 0;
    memset(page, 0, sizeof *page);
    if (!schema[0] || strlen(schema) > 64)
        return 0;
    page->view = ac_state_map(&size, token);
    if (!page->view)
        return 0;
    if (size <= AC_STATE_HEADER || !ac_state_token(token, page->fixed + 8)) {
        ac_state_unmap(page->view, size);
        page->view = NULL;
        return 0;
    }
    page->capacity = size - AC_STATE_HEADER;
    memcpy(page->fixed, "ACSTATE1", 8);
    memcpy(page->fixed + 40, schema, strlen(schema));
    ac_state_put(page->fixed + 104, version, 4);
    ac_state_put(page->fixed + 108, ac_state_process(), 4);
    return 1;
}

/* Replace the published state; 0 when there is no page or the text does not fit it. */
static inline int ac_state_publish(ac_state_page *page, const char *json)
{
    unsigned char tail[16];
    size_t length = strlen(json);
    uint32_t checksum, own;
    uint64_t writing;
    if (!page->view || !length || length > page->capacity)
        return 0;
    own = ac_state_crc(0, (const unsigned char *)json, length);
    if (page->last_length == length && page->last_checksum == own
            && !memcmp(page->view + AC_STATE_HEADER, json, length))
        return 1;
    writing = ac_state_sequence(page->view) | 1u;
    ac_state_put(tail, writing + 1, 8);
    ac_state_put(tail + 8, length, 4);
    checksum = ac_state_crc(0, page->fixed, sizeof page->fixed);
    checksum = ac_state_crc(checksum, tail, 12);
    checksum = ac_state_crc(checksum, (const unsigned char *)json, length);
    ac_state_put(tail + 12, checksum, 4);
    ac_state_set_sequence(page->view, writing);
    memcpy(page->view + AC_STATE_HEADER, json, length);
    memcpy(page->view, page->fixed, sizeof page->fixed);
    memcpy(page->view + AC_STATE_SEQUENCE_AT + 8, tail + 8, 8);
    ac_state_set_sequence(page->view, writing + 1);
    page->last_length = (uint32_t)length;
    page->last_checksum = own;
    return 1;
}

/* Let go of the page; the last state stays readable. */
static inline void ac_state_close(ac_state_page *page)
{
    if (page->view)
        ac_state_unmap(page->view, page->capacity + AC_STATE_HEADER);
    page->view = NULL;
}

#endif
