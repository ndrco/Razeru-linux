// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <stdbool.h>
#include <stdint.h>

// Wire format shared with keychron_profile.py. All multibyte fields are LE.
typedef struct {
    uint8_t r, g, b;
} rz_color_t;

enum { RZ_STATIC, RZ_GRADIENT, RZ_BREATH, RZ_SWEEP, RZ_SPECTRUM, RZ_WAVE };
enum { RZ_OFF, RZ_REACTIVE, RZ_RIPPLE };

typedef struct {
    uint16_t speed; // thousandths of a cycle per second
    uint8_t effect, reverse;
    rz_color_t primary, secondary;
} rz_scene_t;

typedef struct {
    rz_scene_t scenes[2];
    uint16_t duration_ms;
    uint8_t press, replace, radius_half_steps;
    rz_color_t highlight;
    uint8_t fixed_mask[11];
    rz_color_t fixed[87]; // K1 V6 ANSI LED indices in matrix order
} rz_profile_t;

_Static_assert(sizeof(rz_profile_t) == 300, "Unexpected profile padding");

void rz_load(void);
const rz_profile_t *rz_active(void);
void rz_command(uint8_t *data, uint8_t length);
