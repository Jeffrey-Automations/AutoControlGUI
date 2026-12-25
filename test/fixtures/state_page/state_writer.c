/* Publishes states without pause until the file named by its argument is there: both numbers and the text of one
   state always agree. Without an argument it publishes one. */
#include <stdio.h>
#include "ac_state_page.h"

static int there(const char *path)
{
    FILE *file = fopen(path, "r");
    if (file == NULL)
        return 0;
    fclose(file);
    return 1;
}

int main(int argc, char **argv)
{
    static ac_state_page page;
    char text[1024], filler[600];
    long number;
    int last = 0;
    if (!ac_state_open(&page, "writer", 3))
        return 3;
    for (number = 1; !last; number++) {
        size_t length = (size_t)(number % 500);
        last = argc < 2 || (number % 4096 == 0 && there(argv[1]));
        memset(filler, 'a' + (int)(number % 26), length);
        filler[length] = 0;
        snprintf(text, sizeof text, "{\"number\":%ld,\"twin\":%ld,\"filler\":\"%s\",\"last\":%s}", number, number, filler,
                 last ? "true" : "false");
        if (!ac_state_publish(&page, text))
            return 4;
    }
    ac_state_close(&page);
    return 0;
}
