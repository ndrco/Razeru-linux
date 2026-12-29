VIA_ENABLE = yes
RGB_MATRIX_CUSTOM_USER = yes
SRC += profile.c
# Observe actual LKBT51 LED reports, including zero, before Keychron's sleep resets.
EXTRALDFLAGS += -Wl,--wrap=wireless_event_enqueue
