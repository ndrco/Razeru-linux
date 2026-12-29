// SPDX-License-Identifier: GPL-2.0-or-later
// Target: Keychron 2025q3, keychron/k1_version_6/ansi/rgb.
#include "../keychron/keymap.c"
#include <lib/lib8tion/lib8tion.h>
#include "transport.h"
#include "wireless.h"
#include "profile.h"

_Static_assert(MATRIX_ROWS == 6 && MATRIX_COLS == 17 && RGB_MATRIX_LED_COUNT == 87, "K1 V6 ANSI RGB only");
#ifdef WILRESS_RAW_ENABLE
#    error "This keymap requires USB-only VIA"
#endif

static bool bt_alternate;
static uint8_t bt_host;

// Sleep and disconnect clear Keychron's led_state to zero. A synthetic zero
// must not select US. Hold the last real report in RAM until the host resyncs.
extern bool __real_wireless_event_enqueue(wireless_event_t event);
bool __wrap_wireless_event_enqueue(wireless_event_t event) {
    if (event.evt_type == EVT_CONNECTED && event.params.hostIndex != bt_host) {
        bt_host = event.params.hostIndex;
        bt_alternate = false;
    }
    if (event.evt_type == EVT_HID_INDICATOR) bt_alternate = (event.params.led & 4) != 0;
    return __real_wireless_event_enqueue(event);
}

static bool use_usb(void) {
    return get_transport() == TRANSPORT_USB;
}

void via_custom_value_command_kb(uint8_t *data, uint8_t length) {
    if (use_usb()) rz_command(data, length);
    else if (length) data[0] = 0xff;
}

static uint8_t rows[RGB_MATRIX_LED_COUNT], cols[RGB_MATRIX_LED_COUNT];
static uint8_t distance8[MATRIX_ROWS][MATRIX_COLS];

void keyboard_post_init_user(void) {
    rz_load();
    for (uint8_t row = 0; row < MATRIX_ROWS; ++row) {
        for (uint8_t col = 0; col < MATRIX_COLS; ++col) {
            uint8_t led = g_led_config.matrix_co[row][col];
            if (led != NO_LED) {
                rows[led] = row;
                cols[led] = col;
            }
            distance8[row][col] = sqrt16((row * row + col * col) * 64);
        }
    }
}

void housekeeping_task_user(void) {
    // Check the real mode after every driver reinit, even with no LED change.
    // QMK still gates rendering on RGB enable, suspend and the BT idle timer.
    if (use_usb()) rgb_matrix_disable_timeout_set(RGB_MATRIX_TIMEOUT_INFINITE);
    if (rgb_matrix_is_enabled() && rgb_matrix_get_mode() != RGB_MATRIX_CUSTOM_RAZERU) {
        rgb_matrix_mode_noeeprom(RGB_MATRIX_CUSTOM_RAZERU);
    }
}

#define HIT_COUNT 16
typedef struct {
    uint32_t time;
    uint8_t led;
} hit_t;
static hit_t hits[HIT_COUNT];
static uint8_t head, count;

void lpm_post_wakeup(void) {
    count = 0;
    housekeeping_task_user();
}

bool process_record_user(uint16_t keycode, keyrecord_t *record) {
    const rz_profile_t *p = rz_active();
    keypos_t pos = record->event.key;
    if (p && p->press && record->event.pressed && pos.row < MATRIX_ROWS && pos.col < MATRIX_COLS) {
        uint8_t led = g_led_config.matrix_co[pos.row][pos.col];
        if (led != NO_LED) {
            hits[head] = (hit_t){timer_read32(), led};
            head = (head + 1) % HIT_COUNT;
            if (count < HIT_COUNT) ++count;
        }
    }
    return true;
}

static rz_color_t mix(rz_color_t a, rz_color_t b, uint8_t t) {
    uint8_t u = 255 - t;
    return (rz_color_t){(a.r * u + b.r * t) / 255, (a.g * u + b.g * t) / 255, (a.b * u + b.b * t) / 255};
}

static rz_color_t dim(rz_color_t c, uint8_t val) {
    return mix((rz_color_t){0}, c, val);
}

static rz_color_t background(const rz_scene_t *s, uint8_t col, uint8_t phase) {
    uint8_t x = col * 16 + (s->reverse ? -phase : phase);
    switch (s->effect) {
        case RZ_GRADIENT: return mix(s->primary, s->secondary, x);
        case RZ_BREATH: return dim(s->primary, 51 + sin8(phase) * 4 / 5);
        case RZ_SWEEP: return mix(s->secondary, s->primary, sin8(x));
        case RZ_SPECTRUM:
        case RZ_WAVE: {
            RGB rgb = hsv_to_rgb((HSV){.h = s->effect == RZ_WAVE ? x : phase, .s = 255, .v = 255});
            return (rz_color_t){rgb.r, rgb.g, rgb.b};
        }
        default: return s->primary;
    }
}

static rz_color_t overlay(const rz_profile_t *p, uint8_t led, rz_color_t base, uint32_t now) {
    for (uint8_t n = count; n; --n) {
        hit_t h = hits[(head + HIT_COUNT - n) % HIT_COUNT];
        uint32_t age = now - h.time;
        if (age >= p->duration_ms || (p->press == RZ_REACTIVE && led != h.led)) continue;
        uint8_t strength = 255 - age * 255 / p->duration_ms;
        if (p->press == RZ_RIPPLE) {
            uint8_t dr = abs(rows[led] - rows[h.led]), dc = abs(cols[led] - cols[h.led]);
            int progress = age * p->radius_half_steps * 4 / p->duration_ms;
            int delta = abs(distance8[dr][dc] - progress);
            if (delta >= 7) continue; // Ring thickness ~0.85 key widths.
            strength = strength * (7 - delta) / 7;
        }
        rz_color_t glow = dim(p->highlight, strength);
        if (p->replace) base = glow;
        else {
            if (glow.r > base.r) base.r = glow.r;
            if (glow.g > base.g) base.g = glow.g;
            if (glow.b > base.b) base.b = glow.b;
        }
    }
    return base;
}

void rz_render(uint8_t first, uint8_t end) {
    static uint32_t now;
    static rz_color_t strip[MATRIX_COLS];
    const rz_profile_t *p = rz_active();
    uint8_t brightness = rgb_matrix_get_val();
    if (!first) {
        now = timer_read32();
        bool alternate = use_usb() ? host_keyboard_led_state().scroll_lock : bt_alternate;
        if (p) {
            const rz_scene_t *s = &p->scenes[alternate];
            uint8_t phase = ((uint64_t)now * s->speed * 256) / 1000000;
            for (uint8_t c = 0; c < MATRIX_COLS; ++c) strip[c] = background(s, c, phase);
            while (count && now - hits[(head + HIT_COUNT - count) % HIT_COUNT].time >= p->duration_ms) --count;
        } else {
            RGB rgb = hsv_to_rgb((HSV){.h = alternate ? 200 : 170, .s = 255, .v = 255});
            for (uint8_t c = 0; c < MATRIX_COLS; ++c) strip[c] = (rz_color_t){rgb.r, rgb.g, rgb.b};
        }
    }
    for (uint8_t i = first; i < end; ++i) {
        rz_color_t color = strip[cols[i]];
        if (p && (p->fixed_mask[i / 8] & (1u << (i % 8)))) color = p->fixed[i];
        if (p && p->press && count) color = overlay(p, i, color, now);
        color = dim(color, brightness);
        rgb_matrix_set_color(i, color.r, color.g, color.b);
    }
}
