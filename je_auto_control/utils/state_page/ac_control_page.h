/* ac_control_page.h - read the commands whoever started this program writes for it (C99 or C++, one file).
 *
 *     static ac_control_page control;
 *     static char text[AC_CONTROL_TEXT];
 *     static uint64_t applied;
 *     ac_control_command command;
 *     int64_t speed;
 *     ac_control_open(&control);
 *     ...and wherever the program looks at its input:
 *     if (ac_control_read(&control, &command, text, sizeof text) && command.revision != applied) {
 *         if (ac_control_int(text, "speed", 0, 10, &speed))
 *             set_speed(speed);
 *         applied = command.revision;
 *     }
 *
 * Without the page's path and token in the environment (the program was started some other way) nothing is
 * ever read and every call returns 0. The host writes to this page only: what the program does with a command
 * is its own decision, and ac_control_int, ac_control_bool and ac_control_text return 0 for a field that is
 * missing, of another type or outside the bounds given, so a program only sees values it agreed to. To answer,
 * publish command.revision with ac_state_page.h: the host then knows which command was applied. Read from one
 * thread at a time. subscriber.py describes the page, publisher.py its format.
 */
#ifndef AC_CONTROL_PAGE_H
#define AC_CONTROL_PAGE_H

#include <errno.h>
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
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#endif

#define AC_CONTROL_HEADER 128u
#define AC_CONTROL_TEXT 65536u  /* room for the longest command a background desktop's page holds */
#define AC_CONTROL_WAIT_MS 100  /* how long a command being written is looked at again */

typedef struct ac_control_page {
    int open;                   /* 0: there is no page */
    size_t capacity;            /* bytes of fields it holds */
    unsigned char token[32];
#ifdef _WIN32
    const unsigned char *view;
#else
    int file;
#endif
} ac_control_page;

typedef struct ac_control_command {
    uint64_t revision;          /* grows by one with every write, whether or not the fields changed */
    uint32_t version;
    uint32_t host;              /* the process that wrote it */
    char schema[65];
} ac_control_command;

static inline uint32_t ac_control_crc(uint32_t crc, const unsigned char *data, size_t size)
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

static inline uint64_t ac_control_number(const unsigned char *at, int bytes)
{
    uint64_t value = 0;
    while (bytes--)
        value = (value << 8) | at[bytes];
    return value;
}

static inline int ac_control_token(const char *text, unsigned char *token)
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
static inline int ac_control_attach(ac_control_page *page, char *token)
{
    wchar_t path[2048];
    HANDLE file, mapping;
    LARGE_INTEGER bytes = {0};
    DWORD length = GetEnvironmentVariableA("AUTOCONTROL_CONTROL_TOKEN", token, 65);
    if (length != 64)
        return 0;
    length = GetEnvironmentVariableW(L"AUTOCONTROL_CONTROL_PAGE", path, 2048);
    if (!length || length >= 2048)
        return 0;
    file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                       OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return 0;
    mapping = GetFileSizeEx(file, &bytes) && bytes.QuadPart > (LONGLONG)AC_CONTROL_HEADER
                  ? CreateFileMappingW(file, NULL, PAGE_READONLY, 0, 0, NULL) : NULL;
    if (mapping) {
        page->view = (const unsigned char *)MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, 0);
        CloseHandle(mapping);
    }
    CloseHandle(file);
    page->capacity = (size_t)bytes.QuadPart - AC_CONTROL_HEADER;
    return page->view != NULL;
}

static inline void ac_control_detach(ac_control_page *page) { UnmapViewOfFile(page->view); }

/* A full barrier before and after keeps the header, the fields and the header again in that order. */
static inline int ac_control_copy(const ac_control_page *page, size_t start, void *to, size_t size)
{
    MemoryBarrier();
    memcpy(to, page->view + start, size);
    MemoryBarrier();
    return 1;
}

static inline void ac_control_wait(void) { Sleep(1); }

static inline uint64_t ac_control_clock(void) { return (uint64_t)GetTickCount64(); }
#else
static inline int ac_control_attach(ac_control_page *page, char *token)
{
    const char *path = getenv("AUTOCONTROL_CONTROL_PAGE"), *given = getenv("AUTOCONTROL_CONTROL_TOKEN");
    struct stat status;
    if (!path || !given || strlen(given) != 64)
        return 0;
    memcpy(token, given, 65);
    page->file = open(path, O_RDONLY | O_CLOEXEC);
    if (page->file < 0)
        return 0;
    if (fstat(page->file, &status) != 0 || status.st_size <= (off_t)AC_CONTROL_HEADER) {
        close(page->file);
        return 0;
    }
    page->capacity = (size_t)status.st_size - AC_CONTROL_HEADER;
    return 1;
}

static inline void ac_control_detach(ac_control_page *page) { close(page->file); }

/* Read as a file, not through a mapping: a page cut short underneath the program must not end it. */
static inline int ac_control_copy(const ac_control_page *page, size_t start, void *to, size_t size)
{
    return pread(page->file, to, size, (off_t)start) == (ssize_t)size;
}

static inline void ac_control_wait(void)
{
    struct timespec pause = {0, 1000000};
    nanosleep(&pause, NULL);
}

static inline uint64_t ac_control_clock(void)
{
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000u + (uint64_t)now.tv_nsec / 1000000u;
}
#endif

/* Open the page; 1 when a host can write commands for this program. */
static inline int ac_control_open(ac_control_page *page)
{
    char token[65] = {0};
    memset(page, 0, sizeof *page);
    if (!ac_control_attach(page, token))
        return 0;
    page->open = ac_control_token(token, page->token);
    if (!page->open)
        ac_control_detach(page);
    return page->open;
}

/* One look at the page: 1 for a whole command, 0 for none, -1 while one is being written. */
static inline int ac_control_look(const ac_control_page *page, ac_control_command *command, char *json, size_t size)
{
    unsigned char header[AC_CONTROL_HEADER], again[AC_CONTROL_HEADER];
    uint64_t sequence;
    size_t length;
    uint32_t checksum;
    if (!ac_control_copy(page, 0, header, sizeof header))
        return 0;
    sequence = ac_control_number(header + 112, 8);
    length = (size_t)ac_control_number(header + 120, 4);
    if (!sequence)
        return 0;
    if (sequence % 2 || length > page->capacity)
        return -1;
    if (length >= size)
        return 0;
    if (!ac_control_copy(page, AC_CONTROL_HEADER, json, length) || !ac_control_copy(page, 0, again, sizeof again))
        return 0;
    checksum = ac_control_crc(ac_control_crc(0, header, 124), (const unsigned char *)json, length);
    if (memcmp(header, again, sizeof header) || checksum != (uint32_t)ac_control_number(header + 124, 4))
        return -1;
    if (memcmp(header, "ACCTRL01", 8) || memcmp(header + 8, page->token, sizeof page->token))
        return 0;
    json[length] = 0;
    memcpy(command->schema, header + 40, 64);
    command->schema[64] = 0;
    command->version = (uint32_t)ac_control_number(header + 104, 4);
    command->host = (uint32_t)ac_control_number(header + 108, 4);
    command->revision = sequence / 2;
    return 1;
}

/* The command written last, its fields as one JSON object in json; 0 when there is none or json is too small
   for it (AC_CONTROL_TEXT bytes always do). One that is being written is waited for, about a tenth of a second
   at most. After 0, what json and command hold means nothing. */
static inline int ac_control_read(const ac_control_page *page, ac_control_command *command, char *json, size_t size)
{
    uint64_t started = 0;
    if (!page->open || !size)
        return 0;
    for (;;) {
        int found = ac_control_look(page, command, json, size);
        if (found >= 0)
            return found;
        if (!started)
            started = ac_control_clock();
        else if (ac_control_clock() - started >= AC_CONTROL_WAIT_MS)
            return 0;
        ac_control_wait();
    }
}

/* The quote that ends the string starting at text, or NULL. */
static inline const char *ac_control_quote(const char *text)
{
    while (*text && *text != '"') {
        if (*text == '\\' && !*++text)
            return NULL;
        text++;
    }
    return *text ? text : NULL;
}

/* Where a field's value starts, or NULL: the object is flat and without spaces, as the host writes it. */
static inline const char *ac_control_find(const char *json, const char *name)
{
    size_t size = strlen(name);
    const char *at = json;
    if (*at != '{')
        return NULL;
    while (*at == '{' || *at == ',') {
        const char *key = at + 2, *end = at[1] == '"' ? ac_control_quote(at + 2) : NULL;
        if (!end || end[1] != ':')
            return NULL;
        at = end + 2;
        if ((size_t)(end - key) == size && !memcmp(key, name, size))
            return at;
        if (*at == '"') {
            at = ac_control_quote(at + 1);
            if (!at)
                return NULL;
            at++;
        } else {
            while (*at && *at != ',' && *at != '}')
                at++;
        }
    }
    return NULL;
}

/* A whole number from lowest to highest; 0, and value as it was, for anything else. */
static inline int ac_control_int(const char *json, const char *name, int64_t lowest, int64_t highest, int64_t *value)
{
    const char *at = ac_control_find(json, name);
    char *end;
    long long number;
    if (!at || !(*at == '-' || (*at >= '0' && *at <= '9')))
        return 0;
    errno = 0;
    number = strtoll(at, &end, 10);
    if (errno || (*end != ',' && *end != '}') || number < lowest || number > highest)
        return 0;
    *value = number;
    return 1;
}

/* true (1) or false (0) in value; 0, and value as it was, for anything else. */
static inline int ac_control_bool(const char *json, const char *name, int *value)
{
    const char *at = ac_control_find(json, name);
    if (at && !strncmp(at, "true", 4))
        *value = 1;
    else if (at && !strncmp(at, "false", 5))
        *value = 0;
    else
        return 0;
    return 1;
}

/* The character \uXXXX stands for, as UTF-8 at text; how many bytes, or 0 for what no text of a command holds. */
static inline size_t ac_control_unescape(const char *digits, char *text)
{
    unsigned long code = 0;
    int index;
    for (index = 0; index < 4; index++) {
        char digit = digits[index];
        int value = digit >= '0' && digit <= '9' ? digit - '0' : digit >= 'a' && digit <= 'f' ? digit - 'a' + 10
                    : digit >= 'A' && digit <= 'F' ? digit - 'A' + 10 : -1;
        if (value < 0)
            return 0;
        code = code << 4 | (unsigned long)value;
    }
    if (!code || (code >= 0xD800 && code <= 0xDFFF))    /* the host writes other characters as they are */
        return 0;
    if (code < 0x80) {
        text[0] = (char)code;
        return 1;
    }
    if (code < 0x800) {
        text[0] = (char)(0xC0 | code >> 6);
        text[1] = (char)(0x80 | (code & 0x3F));
        return 2;
    }
    text[0] = (char)(0xE0 | code >> 12);
    text[1] = (char)(0x80 | (code >> 6 & 0x3F));
    text[2] = (char)(0x80 | (code & 0x3F));
    return 3;
}

/* Text of fewer than size bytes of UTF-8, ended by a NUL; 0 for anything else, longer or holding a NUL itself. */
static inline int ac_control_text(const char *json, const char *name, char *text, size_t size)
{
    const char *at = ac_control_find(json, name);
    size_t used = 0;
    if (!at || *at++ != '"' || !ac_control_quote(at))
        return 0;
    while (*at != '"') {
        char bytes[3];
        size_t count = 1;
        bytes[0] = *at++;
        if (bytes[0] == '\\') {
            static const char named[] = "\"\\/bfnrt", meant[] = "\"\\/\b\f\n\r\t";
            char letter = *at++;
            const char *found = strchr(named, letter);
            if (letter == 'u') {
                count = ac_control_unescape(at, bytes);
                at += 4;
            } else if (found && letter) {
                bytes[0] = meant[found - named];
            } else {
                count = 0;
            }
            if (!count)
                return 0;
        }
        if (used + count >= size)
            return 0;
        memcpy(text + used, bytes, count);
        used += count;
    }
    if (used >= size)
        return 0;
    text[used] = 0;
    return 1;
}

/* Let go of the page; the host still owns and deletes it. */
static inline void ac_control_close(ac_control_page *page)
{
    if (page->open)
        ac_control_detach(page);
    page->open = 0;
}

#endif
