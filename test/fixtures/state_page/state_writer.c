/* Publishes states without pause for the tests: both numbers and the text of one state always agree. */
#include <stdio.h>
#include "ac_state_page.h"

int main(int argc, char **argv)
{
    static ac_state_page page;
    char text[1024], filler[600];
    long count = argc > 1 ? atol(argv[1]) : 1, number;
    if (!ac_state_open(&page, "writer", 3))
        return 3;
    for (number = 1; number <= count; number++) {
        size_t length = (size_t)(number % 500);
        memset(filler, 'a' + (int)(number % 26), length);
        filler[length] = 0;
        snprintf(text, sizeof text, "{\"number\":%ld,\"twin\":%ld,\"filler\":\"%s\",\"last\":%s}", number, number, filler,
                 number == count ? "true" : "false");
        if (!ac_state_publish(&page, text))
            return 4;
    }
    ac_state_close(&page);
    return 0;
}
