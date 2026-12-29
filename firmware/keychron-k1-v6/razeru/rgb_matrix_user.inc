// SPDX-License-Identifier: GPL-2.0-or-later
RGB_MATRIX_EFFECT(RAZERU)
#ifdef RGB_MATRIX_CUSTOM_EFFECT_IMPLS
static bool RAZERU(effect_params_t *params) {
    extern void rz_render(uint8_t first, uint8_t end);
    RGB_MATRIX_USE_LIMITS(first, end);
    rz_render(first, end);
    return rgb_matrix_check_finished_leds(end);
}
#endif
