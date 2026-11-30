#ifndef __X652_LCM_STATE_H__
#define __X652_LCM_STATE_H__

/* Shared by the target panel and the FT8006P driver once its probe path is
 * reconstructed.  These replace the removed CONFIG_TRAN_LCM_* switches. */
extern unsigned int x652_lcm_inversion;
extern unsigned int x652_lcm_display_on_pending;
extern int x652_ft8006p_gesture_enabled;

#endif
