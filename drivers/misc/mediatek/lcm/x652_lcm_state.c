#include <linux/compiler.h>
#include <linux/export.h>
#include "x652_lcm_state.h"

unsigned int x652_lcm_inversion;
unsigned int x652_lcm_display_on_pending;
int x652_ft8006p_gesture_enabled;

EXPORT_SYMBOL_GPL(x652_lcm_inversion);
EXPORT_SYMBOL_GPL(x652_lcm_display_on_pending);
EXPORT_SYMBOL_GPL(x652_ft8006p_gesture_enabled);
