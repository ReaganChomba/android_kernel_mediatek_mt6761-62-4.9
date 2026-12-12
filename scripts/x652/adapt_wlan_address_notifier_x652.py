#!/usr/bin/env python3
"""Own the reference IPv4 notifier once across WLAN probe/remove retries."""
import argparse
from pathlib import Path

REL = 'wlan/core/gen4m/os/linux/platform.c'
MARKER = '/* X652 address notifier ownership */'


def adapt(root):
    path = root / REL
    source = path.read_text()
    if MARKER in source:
        return
    before = source.index('void wlanRegisterInetAddrNotifier(void)')
    after = source.index('\n#if CFG_ENABLE_EARLY_SUSPEND', before)
    original = source[before:after]
    assert original.count('register_inetaddr_notifier(&inetaddr_notifier);') == 2
    assert 'unregister_inetaddr_notifier(&inet6addr_notifier);' in original
    replacement = '''/* X652 address notifier ownership */
#if CFG_ENABLE_NET_DEV_NOTIFY
static DEFINE_MUTEX(x652_address_notifier_mutex);
static bool x652_address_notifier_registered;
#endif

void wlanRegisterInetAddrNotifier(void)
{
#if CFG_ENABLE_NET_DEV_NOTIFY
\tint ret;

\tmutex_lock(&x652_address_notifier_mutex);
\tif (!x652_address_notifier_registered) {
\t\tret = register_inetaddr_notifier(&inetaddr_notifier);
\t\tif (!ret)
\t\t\tx652_address_notifier_registered = true;
\t\telse
\t\t\tDBGLOG(INIT, WARN, "IPv4 notifier registration failed:%d\\n", ret);
\t}
\tmutex_unlock(&x652_address_notifier_mutex);
#endif
}

void wlanUnregisterInetAddrNotifier(void)
{
#if CFG_ENABLE_NET_DEV_NOTIFY
\tint ret;

\tmutex_lock(&x652_address_notifier_mutex);
\tif (x652_address_notifier_registered) {
\t\tret = unregister_inetaddr_notifier(&inetaddr_notifier);
\t\tif (!ret)
\t\t\tx652_address_notifier_registered = false;
\t\telse
\t\t\tDBGLOG(INIT, WARN, "IPv4 notifier unregister failed:%d\\n", ret);
\t}
\tmutex_unlock(&x652_address_notifier_mutex);
#endif
}
'''
    # Both IPv6 declaration and registration are #if 0 in this pinned source;
    # do not enable a new, unvalidated IPv6/DAD behavior while fixing IPv4.
    path.write_text(source[:before] + replacement + source[after:])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    adapt(parser.parse_args().source)
