// SPDX-License-Identifier: GPL-2.0-or-later
#include "profile.h"
#include "eeprom.h"
#include <string.h>
#include <stddef.h>

#define RZ_BASE (DYNAMIC_KEYMAP_EEPROM_MAX_ADDR + 1)
#define RZ_MAGIC "RZU2"
#define RZ_CHUNK 25
#define RZ_COUNT (sizeof(rz_profile_t) / RZ_CHUNK)

typedef struct {
    uint8_t magic[4];
    uint32_t sequence;
    rz_profile_t profile;
    uint32_t crc;
} record_t;

_Static_assert(sizeof(record_t) <= RAZERU_SLOT_SIZE, "Profile slot too small");
_Static_assert(RZ_BASE + 2 * RAZERU_SLOT_SIZE == EXTERNAL_EEPROM_BYTE_COUNT, "Check EEPROM map");
_Static_assert(RZ_BASE % EXTERNAL_EEPROM_PAGE_SIZE == 0 && RAZERU_SLOT_SIZE % EXTERNAL_EEPROM_PAGE_SIZE == 0, "Unaligned slots");
_Static_assert(sizeof(rz_profile_t) % RZ_CHUNK == 0, "Expected whole packets");

static record_t active, pending;
static int8_t selected;
static uint8_t next_chunk;
static bool occupied;

static uint32_t checksum(const void *src, size_t len) {
    const uint8_t *p = src;
    uint32_t crc = UINT32_MAX;
    while (len--) {
        crc ^= *p++;
        for (uint8_t bit = 0; bit < 8; ++bit) {
            crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0);
        }
    }
    return ~crc;
}

static bool valid(const rz_profile_t *p) {
    for (uint8_t i = 0; i < 2; ++i) {
        const rz_scene_t *s = &p->scenes[i];
        if (s->speed > 8000 || s->effect > RZ_WAVE || s->reverse > 1) return false;
    }
    return p->press <= RZ_RIPPLE && p->replace <= 1 &&
           p->duration_ms && p->duration_ms <= 5000 &&
           p->radius_half_steps >= 2 && p->radius_half_steps <= 80;
}

static void *slot_addr(uint8_t slot, size_t offset) {
    return (void *)(uintptr_t)(RZ_BASE + slot * RAZERU_SLOT_SIZE + offset);
}

// Keep individual I2C transfers small. Never put a profile on the MCU stack.
static void read_slot(uint8_t slot) {
    memset(&pending, 0, sizeof(pending));
    for (size_t i = 0; i < sizeof(pending); i += EXTERNAL_EEPROM_PAGE_SIZE) {
        size_t n = sizeof(pending) - i;
        if (n > EXTERNAL_EEPROM_PAGE_SIZE) n = EXTERNAL_EEPROM_PAGE_SIZE;
        eeprom_read_block((uint8_t *)&pending + i, slot_addr(slot, i), n);
    }
}

static bool verified(void) {
    return !memcmp(pending.magic, RZ_MAGIC, 4) &&
           pending.crc == checksum(&pending, offsetof(record_t, crc)) && valid(&pending.profile);
}

void rz_load(void) {
    selected = -1;
    occupied = false;
    next_chunk = 0;
    for (uint8_t slot = 0; slot < 2; ++slot) {
        read_slot(slot);
        if (verified()) {
            if (selected < 0 || (int32_t)(pending.sequence - active.sequence) > 0) {
                active = pending;
                selected = slot;
            }
        } else if (memcmp(pending.magic, RZ_MAGIC, 4)) {
            // Refuse to overwrite nonempty legacy VIA macro storage.
            const uint8_t *bytes = (const uint8_t *)&pending;
            for (size_t i = 0; i < sizeof(pending); ++i) {
                if (bytes[i] != 0 && bytes[i] != 0xff) occupied = true;
            }
        }
    }
}

const rz_profile_t *rz_active(void) {
    return selected < 0 ? NULL : &active.profile;
}

enum { OK = 0xA5, INVALID = 1, BUSY_MACROS = 2, VERIFY_FAILED = 3 };

static uint8_t commit(uint32_t crc) {
    if (!valid(&pending.profile) || checksum(&pending.profile, sizeof(pending.profile)) != crc) return INVALID;
    if (selected >= 0 && !memcmp(&pending.profile, &active.profile, sizeof(active.profile))) return OK;
    if (selected < 0 && occupied) return BUSY_MACROS;
    uint8_t slot = selected == 0 ? 1 : 0;
    memcpy(pending.magic, RZ_MAGIC, 4);
    pending.sequence = selected < 0 ? 1 : active.sequence + 1;
    pending.crc = checksum(&pending, offsetof(record_t, crc));
    uint32_t expected = pending.crc;
    // The CRC is in the last page. A torn update leaves the other slot valid.
    eeprom_write_block(&pending, slot_addr(slot, 0), sizeof(pending));
    read_slot(slot);
    if (!verified() || pending.crc != expected) return VERIFY_FAILED;
    active = pending;
    selected = slot;
    return OK;
}

void rz_command(uint8_t *data, uint8_t length) {
    // VIA custom GET/SET channel 0x52, 12 ordered chunks plus explicit commit.
    if (length != 32 || data[1] != 0x52) {
        if (length) data[0] = 0xff;
        return;
    }
    uint8_t index = data[3];
    data[31] = INVALID;
    if (data[0] == 8 && data[2] == 0) {
        memcpy(data + 3, RZ_MAGIC, 4);
        data[7] = selected >= 0;
        data[31] = OK;
    } else if (data[2] == 1 && index < RZ_COUNT) {
        size_t offset = index * RZ_CHUNK;
        if (data[0] == 8 && selected >= 0) {
            memcpy(data + 4, (uint8_t *)&active.profile + offset, RZ_CHUNK);
            data[31] = OK;
        } else if (data[0] == 7 && (index == 0 || index == next_chunk)) {
            memcpy((uint8_t *)&pending.profile + offset, data + 4, RZ_CHUNK);
            next_chunk = index + 1;
            data[31] = OK;
        }
    } else if (data[0] == 7 && data[2] == 2 && next_chunk == RZ_COUNT) {
        uint32_t crc;
        memcpy(&crc, data + 3, sizeof(crc));
        next_chunk = 0;
        data[31] = commit(crc);
    }
}
