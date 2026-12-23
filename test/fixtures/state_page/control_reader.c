/* Reads commands and answers each on its state page: the revision it applied and what it made of the fields.
   "number" and "twin" of one command always agree, and "filler" follows from them: 4 is returned when they do
   not. It ends once a command says "last", and without a control page it returns 3. */
#include <stdio.h>
#include "ac_control_page.h"
#include "ac_state_page.h"

static ac_control_page control;
static ac_state_page state;
static char text[AC_CONTROL_TEXT];

static int whole(int64_t number)
{
    char filler[600];
    int64_t twin = -1;
    size_t index;
    if (!ac_control_int(text, "twin", 0, INT64_MAX, &twin) || twin != number
            || !ac_control_text(text, "filler", filler, sizeof filler) || strlen(filler) != (size_t)(number % 500))
        return 0;
    for (index = 0; filler[index]; index++)
        if (filler[index] != (char)('a' + number % 26))
            return 0;
    return 1;
}

static int answer(const ac_control_command *command)
{
    char label[64], hex[2 * sizeof label + 1] = "", said[1024];
    int64_t speed = -1;
    int paused = -1, last = 0;
    size_t index;
    ac_control_int(text, "speed", 0, 10, &speed);
    ac_control_bool(text, "paused", &paused);
    ac_control_bool(text, "last", &last);
    if (ac_control_text(text, "label", label, sizeof label))
        for (index = 0; label[index]; index++)
            snprintf(hex + 2 * index, 3, "%02x", (unsigned)(unsigned char)label[index]);
    snprintf(said, sizeof said,
             "{\"applied\":%llu,\"schema\":\"%s\",\"version\":%lu,\"host\":%lu,\"speed\":%lld,\"paused\":%d,"
             "\"label\":\"%s\"}", (unsigned long long)command->revision, command->schema,
             (unsigned long)command->version, (unsigned long)command->host, (long long)speed, paused, hex);
    return ac_state_publish(&state, said) ? last : -1;
}

int main(void)
{
    ac_control_command command;
    uint64_t applied = 0;
    int done = 0;
    if (!ac_control_open(&control))
        return 3;
    ac_state_open(&state, "control-reader", 1);
    while (!done) {
        int64_t number;
        if (!ac_control_read(&control, &command, text, sizeof text) || command.revision == applied) {
            ac_control_wait();
            continue;
        }
        if (command.revision < applied)
            return 4;
        if (ac_control_int(text, "number", 0, INT64_MAX, &number) && !whole(number))
            return 4;
        applied = command.revision;
        done = answer(&command);
        if (done < 0)
            return 5;
    }
    ac_control_close(&control);
    ac_state_close(&state);
    return 0;
}
