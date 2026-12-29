// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

// Keep all existing EEPROM offsets. VIA reports a shorter macro buffer.
#define RAZERU_SLOT_SIZE 320
#define DYNAMIC_KEYMAP_EEPROM_MAX_ADDR (EXTERNAL_EEPROM_BYTE_COUNT - 2 * RAZERU_SLOT_SIZE - 1)
