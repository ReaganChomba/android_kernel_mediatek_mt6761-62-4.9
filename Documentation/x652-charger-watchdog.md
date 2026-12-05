# X652 MT6357 watchdog programming correction (2026-12-05)

Recovery running the Dec 01 13:04:25 kernel reproduced a charger-watchdog IRQ
storm after USB removal/reconnection. The saved ring contains 26,758
`mt6357 CHRWDT IRQ` records from 148.537774 to 192.535487 seconds. Recovery had
no loaded modules. Its battery interface reported 9%, USB online, Charging,
and current_now=-191100 uA. The charging status string alone is insufficient
to establish net charging. This fault is independent of loading the newly
installed reference connectivity modules. Android's reboot cause is unproven.

The actual stock image (SHA256
8b6ad1bdb8c574db9f285afb3d6db68e696df2ff9350630a3b8b9efc42bcf6c5)
establishes this specific mismatch:

| Boundary | Stock X652 | Previous native integration | Correction under X652_COMPAT |
|---|---|---|---|
| Probe watchdog setup, 0xffffff80085d0ee0..0xffffff80085d0f00 | TD=4, EN=1, WR=1 | TD=3, EN=1, WR=1 | TD=4, EN=1, WR=1 |
| mt6357_kick_wdt, 0xffffff80085d154c | TD=4 then WR=1 | WR=1 only | TD=4 then WR=1 |
| watchdog_int_handler, 0xffffff80085d1b90 | printk only | printk only | unchanged |

These are linked addresses in Image-elf, normalized from the saved kallsyms
slide by the established ELF evidence helper. Stock flag IDs 1303/1304/1305
map to CHRWDT_TD/EN/WR. Their flag-table entries and the selected MT6765 header
agree on register 0xb9a, masks 0xf/1/1, shifts 2/6/7. The encoding value 4
comes from stock instructions; no unsupported timeout-in-seconds claim is made.
Initialization inlined the stock setup: there is no separate named
mt6357_charger_init_setting symbol in this image.

Only the two watchdog programming sites in the existing MT6357 driver change.
Other boards retain the donor TD=3 initialization and WR-only kick. IRQ
acknowledgement, interrupt enable, charger current/voltage/thermal limits,
manager scheduling and the reconstructed LinearCharging state machine do not
change. In the new log the manager still runs during the storm; a completely
missing charger worker is therefore not its explanation.

The IDA MCP server was unavailable during this follow-up. Existing stock symbol
mapping, raw AArch64 disassembly and Unicorn execution provide the evidence;
no fresh IDA decompilation or IDB annotation is claimed. Workspace evidence:
boot_instability_20261205/stock-charger-watchdog.asm,
stock-charger-probe-pmic-writes.asm and validate_charger_watchdog.py.

The test compiles the actual native kick and initialization bodies with the
actual platform header, intercepts PMIC writes from original AArch64 and checks
ordered calls/return behavior. All 10 X652 cases failed before correction;
10 donor-retention cases passed. After correction all 20 pass, including mocked
write errors and debug levels. Probe setup is checked separately from kick.
Existing validation still passes: 191 historical power, 423 native PMIC,
454 charging helper, 2160 state and 648 dual safety comparisons; 4287 flag
rows, 8 IRQ banks, 160 IRQ line records and 11 SSPM wire words match stock.
Probe ownership checks also pass. These checks mock hardware and do not
establish watchdog timing, charging recovery or boot stability on the device.

Next controlled acceptance must compare pre/post USB disconnect/reconnect,
idle and suspend, battery current/voltage, thermal behavior and IRQ162 counts.
Keep a persistent early log through several minutes and preserve pstore after
any reboot. Validate Android separately with a justified kernel/module pair.
Do not install the NOT-FOR-DEPLOYMENT reference modules just because CRCs pass.
Do not use a low-battery, net-discharging recovery session for flashing.
