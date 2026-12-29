// SPDX-License-Identifier: GPL-2.0-or-later
// Native test adapter for the K1 keymap. Only hardware/QMK calls are stubbed.
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <assert.h>

#include "config.h"
#include "profile.h"
#define MATRIX_ROWS 6
#define MATRIX_COLS 17
#define RGB_MATRIX_LED_COUNT 87
#define NO_LED 255
#define RGB_MATRIX_CUSTOM_RAZERU 27
#define RGB_MATRIX_TIMEOUT_INFINITE UINT32_MAX
#define TRANSPORT_USB 1

typedef rz_color_t RGB;
typedef struct { uint8_t h, s, v; } HSV;
typedef struct { uint8_t row, col; } keypos_t;
typedef struct { struct { keypos_t key; bool pressed; } event; } keyrecord_t;
typedef struct { int evt_type; union { uint8_t led, hostIndex; } params; } wireless_event_t;
typedef struct { bool scroll_lock; } led_t;
enum { EVT_CONNECTED, EVT_HID_INDICATOR };

static struct { uint8_t matrix_co[6][17]; } g_led_config;
static RGB frame[87];
static uint8_t storage[EXTERNAL_EEPROM_BYTE_COUNT];
static uint32_t clock_ms;
static int limit, writes, mode, usb, timeout_calls;
static bool enabled, scroll;

void eeprom_read_block(void *dst, const void *addr, size_t size) {
    assert((uintptr_t)addr >= 2432 && (uintptr_t)addr + size <= sizeof(storage));
    memcpy(dst, storage + (uintptr_t)addr, size);
}

void eeprom_write_block(const void *src, void *addr, size_t size) {
    assert((uintptr_t)addr >= 2432 && (uintptr_t)addr + size <= sizeof(storage));
    memcpy(storage + (uintptr_t)addr, src, size > (size_t)limit ? (size_t)limit : size);
    ++writes;
}

static uint32_t timer_read32(void) { return clock_ms; }
static int get_transport(void) { return usb; }
static led_t host_keyboard_led_state(void) { return (led_t){scroll}; }
static int rgb_matrix_get_mode(void) { return mode; }
static void rgb_matrix_mode_noeeprom(int m) { mode = m; }
static bool rgb_matrix_is_enabled(void) { return enabled; }
static void rgb_matrix_disable_timeout_set(uint32_t t) { assert(t == UINT32_MAX); ++timeout_calls; }
static int rgb_matrix_get_val(void) { return 255; }
static void rgb_matrix_set_color(int i, int r, int g, int b) { frame[i] = (RGB){r, g, b}; }
static uint8_t sin8(uint8_t x) { return (uint8_t)(127.5 + 127.5 * sin(x * 6.283185307 / 256)); }
static uint8_t sqrt16(uint16_t x) { return sqrt(x); }
static RGB hsv_to_rgb(HSV hsv) { return (RGB){hsv.h, hsv.s, hsv.v}; }
bool __real_wireless_event_enqueue(wireless_event_t e) { return true; }

#include "keymap.c"

void reset_sim(void) {
    memset(storage, 0, sizeof(storage));
    clock_ms = writes = count = timeout_calls = 0;
    limit = sizeof(storage);
    enabled = true;
    usb = 1;
    scroll = bt_alternate = false;
    keyboard_post_init_user();
}

void set_led(int r, int c, int led) { g_led_config.matrix_co[r][c] = led; }
void set_limit(int bytes) { limit = bytes; }
void corrupt(int address) { storage[address] ^= 0x55; }
int write_count(void) { return writes; }
int timeout_count(void) { return timeout_calls; }
void transport(int cable) { usb = cable; }
void indicator(int bit) {
    scroll = bit;
    if (!usb) __wrap_wireless_event_enqueue((wireless_event_t){EVT_HID_INDICATOR, {.led = bit ? 4 : 0}});
}
int wake(int on) {
    scroll = false;
    mode = 2;
    enabled = on;
    lpm_post_wakeup();
    return mode == RGB_MATRIX_CUSTOM_RAZERU;
}
void hit(int row, int col) {
    keyrecord_t record = {.event = {.key = {row, col}, .pressed = true}};
    assert(process_record_user(0, &record));
}
void render(uint32_t t, void *dst) {
    clock_ms = t;
    for (int i = 0; i < 87; i += 18) rz_render(i, i + 18 < 87 ? i + 18 : 87);
    memcpy(dst, frame, sizeof(frame));
}
