/*
** Lua's stock os library is mostly filesystem, process and locale access,
** none of which the sandbox supports. Keep only the four clock/date functions
** and compile the stock implementation so their date-table and strftime
** behaviour stays identical to Lua 5.3.6.
*/
#define LUA_TMPNAMBUFSIZE 1
#define lua_tmpnam(b, err) ((err) = 1)
#define luaopen_os unused_os
#include "loslib.c"
#undef luaopen_os

int luaopen_os(lua_State *L) {
    static const luaL_Reg allowed[] = {
        {"date", os_date},
        {"time", os_time},
        {"clock", os_clock},
        {"difftime", os_difftime},
        {NULL, NULL}
    };
    luaL_newlib(L, allowed);
    return 1;
}
